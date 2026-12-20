"""Filesystem cache of the pages already rendered by scawa.

The virtual browser does not reopen the same URL twice within the TTL: the
extracted view (the `PaginaEstratta` model) is saved as JSON in a configurable
temporary folder (`ASCR_ACTOR_SCAWA_CACHE_CARTELLA`, default computed under
`var/scawa_cache`). Expiry by time (TTL) and an entry cap (LRU pruning, the oldest
by access). It mirrors the idea of the original's `core/cache.ts`, reduced to what
is needed here — no cache of the downloaded resources, which scawa here lists but
does not transfer.

The cache is process+disk: the key is the URL (browser profile included, because a
site may render differently per User-Agent). Thread-safe with a lock: jobs open
pages in parallel.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import asdict

from xaiscawa.profili import profilo_attivo
from xaiscawa.tipi import (
    BloccoContenuto,
    CampoModulo,
    LinkNavigabile,
    Modulo,
    PaginaEstratta,
    Risorsa,
)
from xaiscawa.config import config_attiva

logger = logging.getLogger(__name__)

# Without a folder set in config, the cache lives in 'scawa_cache' in the app's
# working directory (in the old project it was …/aiscraper/var/scawa_cache, a path
# hard-wired to the service tree; here the package is isolated, so normally the app
# sets `cache_cartella` via ConfigScawa).
_DEFAULT_CARTELLA = os.path.abspath("scawa_cache")


def _cartella() -> str:
    return config_attiva().cache_cartella or _DEFAULT_CARTELLA


class CacheScawa:
    """On-disk cache of the extracted views, with TTL and LRU pruning."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        cfg = config_attiva()
        self._cartella = _cartella()
        self._abilitata = cfg.cache_abilitata
        self._ttl = max(0, cfg.cache_ttl_min) * 60
        self._max_voci = max(0, cfg.cache_max_voci)
        if self._abilitata:
            try:
                os.makedirs(self._cartella, exist_ok=True)
            except OSError:
                logger.info("scawa: cache cannot be created in %s, disabled",
                            self._cartella, exc_info=True)
                self._abilitata = False

    def _chiave(self, url: str) -> str:
        grezza = f"{profilo_attivo()['nome']}|{url}"
        return hashlib.sha256(grezza.encode("utf-8")).hexdigest()[:40]

    def _percorso(self, url: str) -> str:
        return os.path.join(self._cartella, self._chiave(url) + ".json")

    def leggi(self, url: str) -> PaginaEstratta | None:
        if not self._abilitata:
            return None
        percorso = self._percorso(url)
        with self._lock:
            try:
                st = os.stat(percorso)
            except OSError:
                return None
            if self._ttl and time.time() - st.st_mtime > self._ttl:
                self._rimuovi(percorso)
                return None
            try:
                with open(percorso, encoding="utf-8") as f:
                    dati = json.load(f)
            except (OSError, ValueError):
                return None
            # Touch the atime for the LRU (the oldest by access is pruned).
            try:
                os.utime(percorso, None)
            except OSError:
                pass
        return _da_dict(dati)

    def scrivi(self, pagina: PaginaEstratta) -> None:
        if not self._abilitata:
            return
        percorso = self._percorso(pagina.url)
        with self._lock:
            try:
                tmp = percorso + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(asdict(pagina), f, ensure_ascii=False)
                os.replace(tmp, percorso)
            except OSError:
                logger.debug("scawa: cache write failed for %s", pagina.url,
                             exc_info=True)
                return
            self._sfoltisci()

    def _sfoltisci(self) -> None:
        """Keeps at most `max_voci` files, removing the least recent by access (LRU)."""
        if not self._max_voci:
            return
        try:
            file = [os.path.join(self._cartella, n)
                    for n in os.listdir(self._cartella) if n.endswith(".json")]
        except OSError:
            return
        if len(file) <= self._max_voci:
            return
        file.sort(key=lambda p: _atime(p))
        for p in file[: len(file) - self._max_voci]:
            self._rimuovi(p)

    @staticmethod
    def _rimuovi(percorso: str) -> None:
        try:
            os.remove(percorso)
        except OSError:
            pass


def _atime(percorso: str) -> float:
    try:
        return os.stat(percorso).st_atime
    except OSError:
        return 0.0


def _da_dict(d: dict) -> PaginaEstratta:
    """Reconstructs a PaginaEstratta from the cache JSON."""
    return PaginaEstratta(
        url=d["url"], titolo=d["titolo"], stato=d["stato"],
        lingua=d.get("lingua"), descrizione=d.get("descrizione"),
        descrizione_composta=d.get("descrizione_composta", False),
        blocchi=[BloccoContenuto(**b) for b in d.get("blocchi", [])],
        link=[LinkNavigabile(**l) for l in d.get("link", [])],
        risorse=[Risorsa(**r) for r in d.get("risorse", [])],
        moduli=[Modulo(n=m["n"], azione=m["azione"], metodo=m.get("metodo", "get"),
                       nome=m.get("nome", ""),
                       campi=[CampoModulo(**c) for c in m.get("campi", [])])
                for m in d.get("moduli", [])],
        avvisi=list(d.get("avvisi", [])))


class _CachePigra:
    """Lazy proxy: builds the `CacheScawa` on first use, not at module import. It is
    needed because the app sets the config (folder, TTL, enablement) AFTER the
    import; building right away, the cache would read the defaults. Delegates
    `leggi`/`scrivi` to the real instance, created only once."""

    def __init__(self) -> None:
        self._reale: CacheScawa | None = None
        self._lock = threading.Lock()

    def _c(self) -> CacheScawa:
        if self._reale is None:
            with self._lock:
                if self._reale is None:
                    self._reale = CacheScawa()
        return self._reale

    def leggi(self, url: str):
        return self._c().leggi(url)

    def scrivi(self, pagina) -> None:
        self._c().scrivi(pagina)


# A shared process-wide cache (built lazily, after the app's config).
cache = _CachePigra()
