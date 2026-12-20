"""scawa's navigation registry: one JSON file per session.

Each piloted navigation round (a call to `ScawaActor._fetch` with a goal) produces
**one JSON file** in the cache's `navigazioni` sub-folder
(`<cache>/navigazioni/<timestamp>-<breve>.json`). Inside: the goal, the starting
url, the outcome, and the list of **steps** taken — for each, the url, the action
chosen by the model, its rationale, and a relevance **weight** from 0 (useless) to
10 (maximum relevance), assigned by the piloting model.

It serves two purposes: inspecting *how* scawa navigated (debug, pilot quality),
and in the future reusing the good navigations (the high-weight steps are the
paths that lead to the record). Here it only **saves**; it does not re-read.

Expiry by number of files (pruning of the oldest, like the page cache): a cap of
`REGISTRO_MAX` entries. With `REGISTRO_MAX = 0` **nothing is deleted**: the whole
history of rounds accumulates (the internal RAG's "no-deletion" policy, the
service default). Small files, atomic write.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field

from xaiscawa.cache import _cartella as _cartella_cache
from xaiscawa.config import config_attiva

logger = logging.getLogger(__name__)


def _cartella() -> str:
    """The 'navigazioni' sub-folder of scawa's cache."""
    return os.path.join(_cartella_cache(), "navigazioni")


@dataclass
class Passo:
    """A navigation step: where it was, what the model decided, why, and how
    relevant that page was to the goal (0–10)."""

    url: str
    azione: str                 # vai | indietro | estrai | stop
    peso: int = 0               # 0 useless … 10 maximum relevance
    perche: str = ""
    link: int | None = None     # the number of the followed link, for 'vai'


@dataclass
class Navigazione:
    """A navigation session: goal, start, steps, outcome."""

    obiettivo: str
    partenza: str
    avviata: str                                   # ISO, local time
    passi: list[Passo] = field(default_factory=list)
    esito: str = ""                                # scheda | stop | esaurito | errore
    url_finale: str = ""
    peso_massimo: int = 0

    def aggiungi(self, passo: Passo) -> None:
        self.passi.append(passo)
        self.peso_massimo = max(self.peso_massimo, _clamp_peso(passo.peso))


def _clamp_peso(v) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return max(0, min(10, n))


_lock = threading.Lock()


def nuova(obiettivo: str, partenza: str) -> Navigazione:
    """Opens a navigation (in memory). It is populated with `aggiungi` and closed
    with `salva`."""
    return Navigazione(
        obiettivo=obiettivo, partenza=partenza,
        avviata=time.strftime("%Y-%m-%dT%H:%M:%S"))


def salva(nav: Navigazione) -> str | None:
    """Writes the navigation as a JSON file in the 'navigazioni' sub-folder and
    prunes the oldest beyond the cap. Returns the path, or None if the registry is
    off or the write fails. Does not raise."""
    if not config_attiva().registro:
        return None
    cartella = _cartella()
    nome = f"{nav.avviata.replace(':', '').replace('-', '')}-{_breve(nav.partenza)}.json"
    percorso = os.path.join(cartella, nome)
    with _lock:
        try:
            os.makedirs(cartella, exist_ok=True)
            tmp = percorso + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(_asdict(nav), f, ensure_ascii=False, indent=2)
            os.replace(tmp, percorso)
        except OSError:
            logger.debug("scawa: registry not writable in %s", cartella, exc_info=True)
            return None
        _sfoltisci(cartella)
    return percorso


def _asdict(nav: Navigazione) -> dict:
    d = asdict(nav)
    d["proto"] = "scawa-navigazione/1.0"
    return d


def _breve(url: str) -> str:
    """A readable url fragment for the file name."""
    base = "".join(c if c.isalnum() else "-" for c in url)
    return base.strip("-")[:40] or "x"


def _sfoltisci(cartella: str) -> None:
    massimo = max(0, config_attiva().registro_max)
    if not massimo:
        return
    try:
        file = [os.path.join(cartella, n)
                for n in os.listdir(cartella) if n.endswith(".json")]
    except OSError:
        return
    if len(file) <= massimo:
        return
    file.sort(key=_mtime)
    for p in file[: len(file) - massimo]:
        try:
            os.remove(p)
        except OSError:
            pass


def _mtime(percorso: str) -> float:
    try:
        return os.stat(percorso).st_mtime
    except OSError:
        return 0.0
