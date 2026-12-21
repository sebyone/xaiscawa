"""scawa's sources: entries (starting points) and blacklist.

Two JSON files, path-configurable (settings):

  * **scawa_entries.json** — the navigation starting points. Each entry has a
    `url`, a `descrizione` of its contents (which the piloting LLM reads to choose
    which url to start from, in relation to the goal), optional `tag`, an optional
    `lingua` (the source's ISO 639-1 content-language code; empty = the configured
    default), and — for protected sites — a `login` block with the credentials.
    xaiscawa is designed to navigate sources in several languages; `lingua` tags
    each source, though only the default language is navigated for now. Without
    `login` blocks
    (the common case) the file does NOT contain secrets and lives in the repo; if
    credentials are added, it should instead be kept out of version control.
  * **scawa_blacklist.json** — the **forbidden** domains: a `vai` toward a
    blacklisted domain is refused. It is the ONLY domain filter: there is no
    whitelist, you navigate on any public domain EXCEPT those in the blacklist (the
    SSRF check stays downstream, in the fetcher).

**Credentials must not go into the LLM prompt.** Only the entries' `url` and
`descrizione` are passed to the model, to choose where to start; the login with
the credentials is done by the code (the entry's `login`), outside the model's
context.

Domain comparison is by suffix: "comune.tropea.vv.it" falls under "tropea.vv.it"
and under "vv.it". No schemes, no path: only the host.
"""

from __future__ import annotations

import json
import logging
import os
import threading

from xaiscawa.config import config_attiva
from xaiscawa.tipi import host_di as _host

logger = logging.getLogger(__name__)

# Serializes the writes to scawa_entries.json (add/remove at runtime).
_lock_entries = threading.Lock()

# The two hand-curated files (scawa_entries/blacklist.json). Without a folder set
# in config, they are looked up in the app's working directory (in the old project
# they sat next to the service, with a hard-wired path; here the package is
# isolated).
_RADICE = os.path.abspath(".")


def _cartella_fonti() -> str:
    """The folder of the hand-curated files: `fonti_cartella` or, if empty, the cwd."""
    return config_attiva().fonti_cartella or _RADICE


def _percorso(impostato: str, nome: str) -> str:
    """The path of a sources file: the per-file override (`impostato`) wins;
    without it, the file lives in the sources folder."""
    return impostato or os.path.join(_cartella_fonti(), nome)


def _carica_json(percorso: str):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.info("scawa: %s not readable, ignoring it", percorso, exc_info=True)
        return None


def _in_elenco(host: str, domini: list[str]) -> bool:
    """host falls under one of the domains (by label suffix)."""
    for d in domini:
        d = d.lower().lstrip(".")
        if host == d or host.endswith("." + d):
            return True
    return False


class Entry:
    """A starting point: url, descrizione (for the LLM), tag, lingua, optional login.

    The navigation **context notes** are NOT here: they are in a separate file PER
    DOMAIN (managed by `contesti.py`), so this file — which contains cleartext
    credentials — stays hand-curated and is never rewritten by the process. The
    optional `contesto_file` field pins the name of that file for the entry
    (otherwise it is derived from the host): this way the domain→file association is
    written next to the entry.

    `lingua` is the content language of the source (an ISO 639-1 code, e.g. "it",
    "en"). It is optional: empty means "the configured default" (`lingua_di`
    resolves it). xaiscawa is designed to navigate sources in several languages, so
    sources can be tagged per language here; for now only the default language is
    actually navigated (see `ConfigScawa.lingue_supportate`)."""

    __slots__ = ("url", "descrizione", "tag", "lingua", "login", "contesto_file")

    def __init__(self, dato: dict) -> None:
        self.url = str(dato.get("url") or "").strip()
        self.descrizione = str(dato.get("descrizione") or "").strip()
        self.tag = [str(t).lower() for t in (dato.get("tag") or [])]
        # lingua: ISO 639-1 content-language code of the source; empty = the config
        # default (resolved by `lingua_di`). Designed for multi-language sources;
        # only the default language is navigated for now.
        self.lingua = str(dato.get("lingua") or "").strip().lower()
        # login: {url, campo_utente, campo_password, utente, password} — secrets,
        # they never reach the model (see module).
        self.login = dato.get("login") or None
        # contesto_file: name (or path) of the notes file for this domain; empty =
        # derived from the host (contesti.py). It is only a reference, not the
        # notes: those live in the other file.
        self.contesto_file = str(dato.get("contesto_file") or "").strip()

    def valido(self) -> bool:
        return bool(self.url)

    def lingua_di(self, config=None) -> str:
        """The source's content language, resolved against the config: the entry's
        own `lingua` if set and supported, otherwise the configured default. Pass a
        `ConfigScawa` or let it read the active one."""
        cfg = config if config is not None else config_attiva()
        return cfg.risolvi_lingua(self.lingua)


class Fonti:
    """Loads and queries the two files (entries + blacklist). Reloaded on every
    construction: the files are small and change by hand; a fresh Fonti per process
    is enough."""

    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.blacklist: list[str] = []
        self._carica()

    def _carica(self) -> None:
        cfg = config_attiva()
        dati = _carica_json(_percorso(cfg.entries_file, "scawa_entries.json"))
        voci = (dati or {}).get("entries", dati) if dati else []
        if isinstance(voci, list):
            self.entries = [e for e in (Entry(v) for v in voci if isinstance(v, dict))
                            if e.valido()]
        bl = _carica_json(_percorso(cfg.blacklist_file, "scawa_blacklist.json"))
        self.blacklist = _domini(bl)

    # -- domain filter --------------------------------------------------------

    def ammesso(self, url: str) -> bool:
        """Is `url`'s domain navigable? The ONLY filter: the blacklist. You
        navigate on any public domain EXCEPT those in the blacklist (there is no
        whitelist). The SSRF check stays downstream, in the fetcher."""
        host = _host(url)
        if not host:
            return False
        if self.blacklist and _in_elenco(host, self.blacklist):
            return False
        return True

    # -- entries --------------------------------------------------------------

    def entries_ammesse(self) -> list[Entry]:
        """The entries whose url is navigable (not in the blacklist)."""
        return [e for e in self.entries if self.ammesso(e.url)]

    def entry_per(self, url: str) -> "Entry | None":
        """The entry whose host is `url`'s, or None. Used to read per-source
        metadata (e.g. `lingua`) for the page being navigated."""
        host = _host(url)
        if not host:
            return None
        for e in self.entries:
            if _host(e.url) == host:
                return e
        return None

    def lingua_per(self, url: str, config=None) -> str:
        """The content language to use for `url`: the covering entry's resolved
        `lingua` if there is one, otherwise the configured default. Never empty."""
        cfg = config if config is not None else config_attiva()
        e = self.entry_per(url)
        return e.lingua_di(cfg) if e is not None else cfg.lingua_predefinita

    def login_per(self, url: str):
        """The login block of the entry that covers `url`'s host, or None."""
        host = _host(url)
        for e in self.entries:
            if e.login and _host(e.url) == host:
                return e.login
        return None

    def copre(self, url: str) -> bool:
        """Is there an entry whose host is `url`'s? (context notes are saved only
        for domains that have an entry, see `contesti.py`)."""
        host = _host(url)
        return bool(host) and any(_host(e.url) == host for e in self.entries)

    # tags that qualify a starting point as "generic": a search engine or a social
    # network you start from to discover, not a page already targeted at content.
    _TAG_GENERICI = frozenset({"motore", "ricerca", "generalista", "social"})

    def e_generico(self, url: str) -> bool:
        """Is `url`'s host that of a generic entry (search engine/social)? In that
        case the agenda started from a discovery point and it is worth asking the
        model for a better start; whereas if the url is already targeted (an event
        page or a municipality portal) it is better to start from there without
        detouring."""
        host = _host(url)
        if not host:
            return False
        for e in self.entries:
            if _host(e.url) == host and (self._TAG_GENERICI & set(e.tag)):
                return True
        return False

    def entry_generica(self) -> str | None:
        """The url of the first allowed **generic** entry (a search engine/social
        to start discovering from), or None. It serves as a starting point when
        there are no targeted pages: scawa starts there and, being generic, asks the
        model where to begin among the known entries."""
        for e in self.entries_ammesse():
            if self._TAG_GENERICI & set(e.tag or []):
                return e.url
        return None

    def file_contesto_per(self, url: str) -> str:
        """The name of the context file pinned in the entry of `url`'s domain
        (`contesto_file`), or `""` if there is no entry or it is not pinned: in that
        case `contesti.py` derives the name from the host."""
        host = _host(url)
        for e in self.entries:
            if _host(e.url) == host:
                return e.contesto_file
        return ""


def _domini(dati) -> list[str]:
    """Normalizes the blacklist file: a list of domains, or {domini:[...]}."""
    if dati is None:
        return []
    voci = dati.get("domini", dati) if isinstance(dati, dict) else dati
    if not isinstance(voci, list):
        return []
    return [str(d).strip().lower().lstrip(".") for d in voci if str(d).strip()]


# -- runtime management of the entries ----------------------------------------
#
# The `scawa_entries.json` file is hand-curated and may contain credentials
# (`login`). These functions allow adding/removing starting points AT RUNTIME
# (from the console: assisted scraping) without restarting the service — `Fonti`
# re-reads the file every round. Security invariant: an entry with a `login` block
# is NEVER touched (it is not read into the exposed results, it is not removed), so
# the secrets stay only in the hand-curated file.

def _percorso_entries() -> str:
    return _percorso(config_attiva().entries_file, "scawa_entries.json")


def _leggi_entries_grezze() -> list[dict]:
    """The entries as raw dicts from the file (list), or []."""
    dati = _carica_json(_percorso_entries())
    voci = (dati or {}).get("entries", dati) if dati else []
    return [v for v in voci if isinstance(v, dict)] if isinstance(voci, list) else []


def _scrivi_entries(voci: list[dict]) -> bool:
    """Rewrites scawa_entries.json (atomic), format {entries:[...]}."""
    percorso = _percorso_entries()
    try:
        os.makedirs(os.path.dirname(percorso) or ".", exist_ok=True)
        tmp = percorso + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"entries": voci}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, percorso)
        return True
    except OSError:
        logger.info("scawa: write of %s failed", percorso, exc_info=True)
        return False


def elenca_entries() -> list[dict]:
    """The current entries, in exposable form: url, descrizione, tag, lingua,
    contesto_file and the `protetta` flag (has a login). The `login` block/secrets
    is NEVER included. `lingua` is the source's content-language code (empty = the
    configured default)."""
    out = []
    for v in _leggi_entries_grezze():
        out.append({
            "url": str(v.get("url") or "").strip(),
            "descrizione": str(v.get("descrizione") or "").strip(),
            "tag": [str(t) for t in (v.get("tag") or [])],
            "lingua": str(v.get("lingua") or "").strip().lower(),
            "contesto_file": str(v.get("contesto_file") or "").strip(),
            "protetta": bool(v.get("login")),
        })
    return [e for e in out if e["url"]]


def aggiungi_entry(url: str, descrizione: str = "", tag=None,
                   contesto_file: str = "", lingua: str = "") -> tuple[bool, str]:
    """Adds (or updates) a starting entry at runtime. If an entry with the same
    host already exists it is **updated** (descrizione/tag/lingua/contesto_file),
    BUT if that entry has a `login` it is not touched (returns (False, 'protetta')).
    `lingua` is the source's ISO 639-1 content-language code; empty keeps the
    configured default. Returns (ok, reason)."""
    url = (url or "").strip()
    if not url or not _host(url):
        return False, "url missing or invalid"
    host = _host(url)
    nuova = {"url": url}
    if descrizione:
        nuova["descrizione"] = str(descrizione).strip()
    if tag:
        nuova["tag"] = [str(t).strip().lower() for t in tag if str(t).strip()]
    if lingua:
        nuova["lingua"] = str(lingua).strip().lower()
    if contesto_file:
        nuova["contesto_file"] = str(contesto_file).strip()
    with _lock_entries:
        voci = _leggi_entries_grezze()
        for i, v in enumerate(voci):
            if _host(str(v.get("url") or "")) == host:
                if v.get("login"):
                    return False, "protetta"
                # Update in place, preserving fields not handled here.
                v.update(nuova)
                voci[i] = v
                return (_scrivi_entries(voci), "aggiornata")
        voci.append(nuova)
        return (_scrivi_entries(voci), "aggiunta")


def rimuovi_entry(url: str) -> tuple[bool, str]:
    """Removes the entry whose host matches `url`'s. An entry with a `login` is NOT
    removed (returns (False, 'protetta')). (ok, reason)."""
    host = _host((url or "").strip())
    if not host:
        return False, "url missing or invalid"
    with _lock_entries:
        voci = _leggi_entries_grezze()
        restanti = []
        trovata = False
        for v in voci:
            if _host(str(v.get("url") or "")) == host:
                if v.get("login"):
                    return False, "protetta"
                trovata = True
                continue
            restanti.append(v)
        if not trovata:
            return False, "inesistente"
        return (_scrivi_entries(restanti), "rimossa")
