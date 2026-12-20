"""The navigation context notes, ONE FILE PER DOMAIN, separate from the entries.

When the piloting model reasons (`ASCR_ACTOR_SCAWA_THINKING`), at the end of a
**successful** navigation it can summarize what it learned about a domain — where
the listings are, how to reach the record, what to avoid. These notes are
**generated**: they are saved in the `contesti` sub-folder of the **cache**
(`var/scawa_cache/contesti/<host>.json`), **not** next to the service with the
hand-curated files (entries/blacklist), and **not** in `scawa_entries.json` — that
file is hand-curated (and may contain credentials, if protected sites are added)
and must not be rewritten by the process. One file per domain keeps the notes
separate and easy to inspect or delete individually.

At the start of a navigation, if the starting domain has a notes file, they are
retrieved and added to the goal passed to the model, so it restarts better
informed. The notes keep the most recent ones up to a cap
(`ASCR_ACTOR_SCAWA_CONTESTI_MAX`); with the cap at **0 nothing is deleted** — the
whole history accumulates (the internal RAG's "no-deletion" policy, the service
default). Atomic write, under lock (jobs navigate in parallel).

The file `scawa_contesti/<host>.json`:

    {
      "dominio": "ilvibonese.it",
      "appunti": [
        {"testo": "il cartellone è sotto /eventi; le schede hanno la data in <time>",
         "aggiornato": "2026-12-14"}
      ]
    }
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time

from xaiscawa.cache import _cartella as _cartella_cache
from xaiscawa.config import config_attiva
from xaiscawa.tipi import host_di as _host

logger = logging.getLogger(__name__)

_lock = threading.Lock()


def _cartella() -> str:
    """Contexts are GENERATED: they live in the cache's 'contesti' sub-folder (not
    next to the service with the hand-curated files)."""
    return os.path.join(_cartella_cache(), "contesti")


def _pulisci_host(host: str) -> str:
    """A host made safe as a file name (no path separators)."""
    return "".join(c if (c.isalnum() or c in "-.") else "_" for c in host)


def _nome_file(host: str) -> str:
    """Safe file name for a host (no path separators)."""
    return _pulisci_host(host) + ".json"


def _tronca(voci: list, tetto: int) -> list:
    """The last `tetto` entries (the most recent). `tetto <= 0` = **no cap**:
    nothing is deleted, the whole history is kept (scawa's internal RAG
    "no-deletion" policy)."""
    return voci if tetto <= 0 else voci[-tetto:]


def _percorso(host: str, nome: str = "") -> str:
    """The path of the domain's context file. `nome` (from scawa_entries, the
    `contesto_file` field) takes precedence: if it is an absolute path it is used
    as-is, otherwise it is a file name in the contexts folder. Without it, the name
    is derived from the host. In any case a name stays a single file (no `..`)."""
    if nome:
        if os.path.isabs(nome):
            return nome
        nome = os.path.basename(nome)                  # only the name, never a path
        if not nome.endswith(".json"):
            nome += ".json"
        return os.path.join(_cartella(), nome)
    return os.path.join(_cartella(), _nome_file(host))


def _carica(host: str, nome: str = "") -> dict:
    percorso = _percorso(host, nome)
    try:
        with open(percorso, encoding="utf-8") as f:
            dati = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.info("scawa: %s not readable, ignoring it", percorso, exc_info=True)
        return {}
    return dati if isinstance(dati, dict) else {}


def leggi(url: str, nome_file: str = "") -> list[str]:
    """The context notes for `url`'s domain, from most recent. `nome_file` (from the
    entry, `contesto_file`) chooses the file; without it, it is derived from the
    host. The file may not exist yet: in that case the list is empty. Does not raise."""
    host = _host(url)
    if not host:
        return []
    dati = _carica(host, nome_file)
    appunti = [c for c in (dati.get("appunti") or [])
               if isinstance(c, dict) and str(c.get("testo") or "").strip()]
    appunti.sort(key=lambda c: c.get("aggiornato", ""), reverse=True)
    return [str(c["testo"]).strip() for c in appunti]


def aggiungi(url: str, testo: str, *, nome_file: str = "",
             max_appunti: int | None = None) -> bool:
    """Adds a context note to the file of `url`'s domain and rewrites it (atomic).
    The file (and the folder) are **created on the first write**. `nome_file` (from
    the entry) chooses the file; without it, it is derived from the host. Keeps at
    most `max_appunti` (the most recent). Returns True if it wrote. Does not raise."""
    testo = (testo or "").strip()
    host = _host(url)
    if not testo or not host:
        return False
    tetto = max_appunti if max_appunti is not None else config_attiva().contesti_max
    file = _percorso(host, nome_file)
    with _lock:
        dati = _carica(host, nome_file)
        appunti = [c for c in (dati.get("appunti") or [])
                   if isinstance(c, dict) and c.get("testo")]
        appunti.append({"testo": testo, "aggiornato": time.strftime("%Y-%m-%d")})
        nuovo = {"dominio": host, "appunti": _tronca(appunti, tetto)}
        try:
            os.makedirs(_cartella(), exist_ok=True)
            tmp = file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(nuovo, f, ensure_ascii=False, indent=2)
            os.replace(tmp, file)
        except OSError:
            logger.info("scawa: write of %s failed", file, exc_info=True)
            return False
    return True


# -- query recipe (<dominio>_reasoned_navigation.json) ------------------------
#
# The queries that led to the record (which forms to fill and with which fields,
# to search/filter on that domain) are saved apart, in a per-domain file
# `<host>_reasoned_navigation.json`: it is the reusable "reasoned navigation",
# distinct from the prose notes. At the start it is re-read to re-run the known
# query without reasoning from scratch.

def _nome_reasoned(host: str) -> str:
    return f"{_pulisci_host(host)}_reasoned_navigation.json"


def _percorso_reasoned(host: str) -> str:
    return os.path.join(_cartella(), _nome_reasoned(host))


def leggi_interrogazioni(url: str) -> list[dict]:
    """The known queries for `url`'s domain (from the most recent), or [] if the
    file is absent. Does not raise."""
    host = _host(url)
    if not host:
        return []
    percorso = _percorso_reasoned(host)
    try:
        with open(percorso, encoding="utf-8") as f:
            dati = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        logger.info("scawa: %s not readable, ignoring it", percorso, exc_info=True)
        return []
    voci = dati.get("interrogazioni") if isinstance(dati, dict) else None
    voci = voci if isinstance(voci, list) else []
    voci.sort(key=lambda v: v.get("aggiornato", ""), reverse=True)
    return voci


def salva_interrogazioni(url: str, obiettivo: str, interrogazioni: list[dict],
                         *, max_voci: int | None = None) -> bool:
    """Saves the query recipe of `url`'s domain to
    `<host>_reasoned_navigation.json` (created on the first write). Each entry
    bundles the goal and the forms/fields submitted. Dedup by (goal, fields): an
    already-known recipe only updates the date. Does not raise."""
    host = _host(url)
    if not host or not interrogazioni:
        return False
    tetto = max_voci if max_voci is not None else config_attiva().contesti_max
    file = _percorso_reasoned(host)
    voce = {"obiettivo": (obiettivo or "").strip(),
            "interrogazioni": interrogazioni,
            "aggiornato": time.strftime("%Y-%m-%d")}
    firma = _firma_interrogazioni(voce)
    with _lock:
        esistenti = []
        try:
            with open(file, encoding="utf-8") as f:
                d = json.load(f)
            esistenti = d.get("interrogazioni", []) if isinstance(d, dict) else []
        except (FileNotFoundError, OSError, ValueError):
            esistenti = []
        esistenti = [v for v in esistenti if isinstance(v, dict)
                     and _firma_interrogazioni(v) != firma]
        esistenti.append(voce)
        nuovo = {"dominio": host, "interrogazioni": _tronca(esistenti, tetto)}
        try:
            os.makedirs(_cartella(), exist_ok=True)
            tmp = file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(nuovo, f, ensure_ascii=False, indent=2)
            os.replace(tmp, file)
        except OSError:
            logger.info("scawa: write of %s failed", file, exc_info=True)
            return False
    return True


def _firma_interrogazioni(voce: dict) -> str:
    """A stable signature to deduplicate a recipe: goal + the fields submitted."""
    campi = []
    for i in voce.get("interrogazioni") or []:
        if isinstance(i, dict):
            campi.append(tuple(sorted((i.get("campi") or {}).items())))
    return repr(((voce.get("obiettivo") or "").strip().lower(), tuple(campi)))
