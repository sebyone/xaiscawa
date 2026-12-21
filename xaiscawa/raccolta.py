"""xaiscawa's OPTIONAL incremental-harvesting layer (the "snippets" model).

This module turns the knowledge a navigation leaves behind (context notes, query
recipes, weighted steps, resolved language) into reusable Python **access
snippets**, and grows **data cards** and **data lists** incrementally across
scheduled cycles. It provides:

  * `DataCard`   — one localized record (flat fields + metadata), with a stable,
    idempotent key so re-seeing a record UPDATES its card instead of duplicating it;
  * `DataList`   — the accumulating set of cards for a source (optionally per
    language), with an incremental `fondi(...)` merge (add new, refresh changed,
    "no-deletion" by default) and a per-host JSON store;
  * `Snippet`    — the stored, compiled access path for a source: the generated code
    PLUS metadata (source, language, cadence, signature, version), with its store;
  * `Compilatore`— asks the INJECTED LLM, once per source, to PRODUCE snippet code
    from the existing knowledge, and stores it;
  * `ContestoSnippet` — the `ctx` a snippet receives: the ONLY I/O a snippet may do
    (the injected fetch, the bundled extractor, params, cursor, helpers);
  * `Esecutore` / `EsecutoreRistretto` — the pluggable snippet executor. The bundled
    `EsecutoreRistretto` runs a snippet IN-PROCESS behind layered restrictions
    (AST validation, no imports, restricted builtins, ctx-only I/O, wall-clock and
    output caps). **It is a hardening measure, NOT a security boundary** — see below;
  * `Pianificatore` — a scheduler tick (`esegui_dovuti`) that selects the snippets
    due by cadence, obtains their records (from an injected executor or a caller's
    producer) and merges them into the data lists incrementally.

⚠️ **SECURITY — read `docs/xaiscawa-sandbox.md` before enabling snippet execution.**
A snippet is model-authored code. Python has **no bulletproof in-process sandbox**:
`EsecutoreRistretto` raises the cost of an escape but a determined adversary can
defeat an in-process restriction. Treat it as safe ONLY for code you trust (your own
compiler, your own model, inputs you control), as a defence-in-depth layer. For
untrusted input or production, run snippets in an **external sandbox** (a separate
OS process with resource limits, a container such as gVisor, a microVM such as
Firecracker, or a provider's code-execution service) by injecting your own
`Esecutore`. The `Pianificatore` never runs snippet code unless you give it an
executor.

**Optional and pure, like the RAG memory.** Nothing here runs unless
`ConfigScawa.raccolta.attiva` is True and the app drives it. xaiscawa imports no
model SDK: the `Compilatore` receives a `ClientLLM` by injection (the same
`.testo(...)` adapter the `Navigatore` uses).
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field

from xaiscawa.cache import _cartella as _cartella_cache
from xaiscawa.config import ConfigScawa, config_attiva
from xaiscawa.tipi import host_di as _host

logger = logging.getLogger(__name__)

_lock = threading.Lock()

# Current version of the snippet contract. A stored snippet produced under an older
# contract is treated as stale (re-compile), so the `accedi(ctx)` shape can evolve.
CONTRATTO_SNIPPET = "1"


# -- cadence ------------------------------------------------------------------

_CADENZA_RE = re.compile(r"^\s*(\d+)\s*([smhdw])\s*$", re.I)
_UNITA_SECONDI = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def cadenza_secondi(cadenza: str, default: float = 86400.0) -> float:
    """A cadence string ("30m", "1h", "1d", "1w") in seconds. Unparseable or empty
    → `default` (one day). Never raises."""
    m = _CADENZA_RE.match(cadenza or "")
    if not m:
        return default
    n, unita = int(m.group(1)), m.group(2).lower()
    return float(n * _UNITA_SECONDI.get(unita, 86400))


# -- storage ------------------------------------------------------------------

def _cartella(config: ConfigScawa | None = None) -> str:
    """The harvesting folder: `raccolta.cartella` if set, else the cache's
    `raccolta` sub-folder. The snippets live in `<cartella>/snippets`, the data
    lists in `<cartella>/dati`."""
    cfg = config if config is not None else config_attiva()
    base = cfg.raccolta.cartella or os.path.join(_cartella_cache(), "raccolta")
    return base


def _cartella_snippets(config: ConfigScawa | None = None) -> str:
    return os.path.join(_cartella(config), "snippets")


def _cartella_dati(config: ConfigScawa | None = None) -> str:
    return os.path.join(_cartella(config), "dati")


def _pulisci_host(host: str) -> str:
    """A host made safe as a file name (no path separators)."""
    return "".join(c if (c.isalnum() or c in "-.") else "_" for c in host)


def _nome_lista(host: str, lingua: str = "") -> str:
    """File name of a data list: `<host>.json`, or `<host>.<lingua>.json` when a
    language is given (data lists may be split per language)."""
    base = _pulisci_host(host)
    return f"{base}.{lingua}.json" if lingua else f"{base}.json"


def _scrivi_json(percorso: str, dato) -> bool:
    """Atomic JSON write (temp + replace), creating the folder. Does not raise."""
    try:
        os.makedirs(os.path.dirname(percorso) or ".", exist_ok=True)
        tmp = percorso + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dato, f, ensure_ascii=False, indent=2)
        os.replace(tmp, percorso)
        return True
    except OSError:
        logger.info("scawa raccolta: write of %s failed", percorso, exc_info=True)
        return False


def _leggi_json(percorso: str):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.info("scawa raccolta: %s not readable, ignoring it", percorso,
                    exc_info=True)
        return None


def _oggi() -> str:
    return time.strftime("%Y-%m-%d")


# -- data card ----------------------------------------------------------------

@dataclass
class DataCard:
    """One localized record collected from a source. `campi` is the flat
    {field: value} content; the rest is metadata. `chiave` is a STABLE, idempotent
    key (per record): re-seeing the same record updates its card instead of making a
    new one. Empty `chiave` → derived from url+a hash of the fields."""

    fonte: str                                    # the source host
    campi: dict = field(default_factory=dict)      # the record's content (flat)
    url: str = ""                                  # the record's own url, if any
    lingua: str = ""                               # ISO 639-1 content language
    chiave: str = ""                               # stable idempotent key
    visto_il: str = ""                             # first seen (YYYY-MM-DD)
    aggiornato_il: str = ""                        # last change (YYYY-MM-DD)

    def __post_init__(self) -> None:
        self.fonte = (self.fonte or "").strip().lower()
        self.lingua = (self.lingua or "").strip().lower()
        self.url = (self.url or "").strip()
        if not isinstance(self.campi, dict):
            self.campi = {}
        if not self.chiave:
            self.chiave = self._chiave_derivata()
        oggi = _oggi()
        self.visto_il = self.visto_il or oggi
        self.aggiornato_il = self.aggiornato_il or oggi

    def _chiave_derivata(self) -> str:
        base = self.url or json.dumps(self.campi, sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]

    def firma_contenuto(self) -> str:
        """A hash of the content (fields + url): two cards with the same key but a
        different signature mean the record CHANGED (so the card is refreshed)."""
        base = json.dumps(self.campi, sort_keys=True, ensure_ascii=False) + "|" + self.url
        return hashlib.sha1(base.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {"fonte": self.fonte, "campi": self.campi, "url": self.url,
                "lingua": self.lingua, "chiave": self.chiave,
                "visto_il": self.visto_il, "aggiornato_il": self.aggiornato_il}

    @classmethod
    def from_dict(cls, d: dict) -> "DataCard":
        return cls(fonte=str(d.get("fonte") or ""), campi=dict(d.get("campi") or {}),
                   url=str(d.get("url") or ""), lingua=str(d.get("lingua") or ""),
                   chiave=str(d.get("chiave") or ""),
                   visto_il=str(d.get("visto_il") or ""),
                   aggiornato_il=str(d.get("aggiornato_il") or ""))


# -- data list ----------------------------------------------------------------

class DataList:
    """The accumulating set of data cards for one source (optionally per language).

    `fondi(cards)` is the INCREMENTAL merge: a card whose key is new is ADDED; a card
    whose key exists but whose content changed REFRESHES the stored one (keeping its
    original `visto_il`, bumping `aggiornato_il`); an unchanged card is left as is.
    Nothing is deleted unless `max_carte_per_lista` caps the size (0 = no cap, the
    "no-deletion" default). Persisted to one JSON file per host (per language)."""

    def __init__(self, fonte: str, *, lingua: str = "",
                 config: ConfigScawa | None = None) -> None:
        self.config = config if config is not None else config_attiva()
        self.fonte = (fonte or "").strip().lower()
        self.lingua = (lingua or "").strip().lower()
        self._carte: "dict[str, DataCard]" = {}
        self._carica()

    def _percorso(self) -> str:
        return os.path.join(_cartella_dati(self.config),
                            _nome_lista(self.fonte, self.lingua))

    def _carica(self) -> None:
        d = _leggi_json(self._percorso())
        voci = (d or {}).get("carte") if isinstance(d, dict) else None
        for v in voci or []:
            if isinstance(v, dict):
                c = DataCard.from_dict(v)
                if c.chiave:
                    self._carte[c.chiave] = c

    def carte(self) -> "list[DataCard]":
        """The cards, most recently updated first."""
        return sorted(self._carte.values(),
                      key=lambda c: c.aggiornato_il, reverse=True)

    def __len__(self) -> int:
        return len(self._carte)

    def fondi(self, cards) -> dict:
        """Merge `cards` (DataCard or dicts) into the list. Returns a summary
        {aggiunte, aggiornate, invariate}. Writes the file if anything changed."""
        aggiunte = aggiornate = invariate = 0
        for c in cards:
            if isinstance(c, dict):
                c = DataCard.from_dict(c)
            if not isinstance(c, DataCard) or not c.chiave:
                continue
            c.fonte = c.fonte or self.fonte
            c.lingua = c.lingua or self.lingua
            esistente = self._carte.get(c.chiave)
            if esistente is None:
                self._carte[c.chiave] = c
                aggiunte += 1
            elif esistente.firma_contenuto() != c.firma_contenuto():
                c.visto_il = esistente.visto_il          # keep original first-seen
                c.aggiornato_il = _oggi()
                self._carte[c.chiave] = c
                aggiornate += 1
            else:
                invariate += 1
        if aggiunte or aggiornate:
            self._applica_cap()
            self._salva()
        return {"aggiunte": aggiunte, "aggiornate": aggiornate,
                "invariate": invariate}

    def _applica_cap(self) -> None:
        tetto = self.config.raccolta.max_carte_per_lista
        if tetto and len(self._carte) > tetto:
            # Keep the most recently updated `tetto` cards.
            tenute = self.carte()[:tetto]
            self._carte = {c.chiave: c for c in tenute}

    def _salva(self) -> bool:
        dato = {"fonte": self.fonte, "lingua": self.lingua,
                "carte": [c.to_dict() for c in self.carte()]}
        return _scrivi_json(self._percorso(), dato)


# -- snippet ------------------------------------------------------------------

@dataclass
class Snippet:
    """A compiled, stored access path for one source. `codice` is the Python the
    LLM produced (a function with the fixed `accedi(ctx)` signature). The compiler
    STORES it; running it is a separate, sandboxed step — see docs/xaiscawa-sandbox.md.

    `firma` pins the snippet to the source structure it was compiled against (host +
    recipe + a hash of the sample «vus»); if the live structure drifts from it, the
    snippet is stale. `cadenza` is how often it should re-run; `eseguito_il` is the
    last run timestamp (epoch seconds), 0 = never."""

    fonte: str
    codice: str = ""
    lingua: str = ""
    cadenza: str = "1d"
    firma: str = ""
    contratto: str = CONTRATTO_SNIPPET
    versione: int = 1
    creato_il: str = ""
    eseguito_il: float = 0.0

    def __post_init__(self) -> None:
        self.fonte = (self.fonte or "").strip().lower()
        self.lingua = (self.lingua or "").strip().lower()
        self.creato_il = self.creato_il or _oggi()

    def valido(self) -> bool:
        """A usable snippet: it has code, defines `accedi`, and matches the current
        contract. (It is NOT executed here — this only checks shape and freshness.)"""
        return bool(self.codice) and "def accedi" in self.codice \
            and self.contratto == CONTRATTO_SNIPPET

    def dovuto(self, ora: float, default_cadenza: str = "1d") -> bool:
        """Is the snippet due to run at time `ora` (epoch seconds)? True if never run,
        or if `cadenza` has elapsed since the last run."""
        if not self.eseguito_il:
            return True
        intervallo = cadenza_secondi(self.cadenza or default_cadenza)
        return (ora - self.eseguito_il) >= intervallo

    def to_dict(self) -> dict:
        return {"fonte": self.fonte, "codice": self.codice, "lingua": self.lingua,
                "cadenza": self.cadenza, "firma": self.firma,
                "contratto": self.contratto, "versione": self.versione,
                "creato_il": self.creato_il, "eseguito_il": self.eseguito_il}

    @classmethod
    def from_dict(cls, d: dict) -> "Snippet":
        return cls(fonte=str(d.get("fonte") or ""), codice=str(d.get("codice") or ""),
                   lingua=str(d.get("lingua") or ""),
                   cadenza=str(d.get("cadenza") or "1d"),
                   firma=str(d.get("firma") or ""),
                   contratto=str(d.get("contratto") or CONTRATTO_SNIPPET),
                   versione=int(d.get("versione") or 1),
                   creato_il=str(d.get("creato_il") or ""),
                   eseguito_il=float(d.get("eseguito_il") or 0.0))


def _percorso_snippet(host: str, config: ConfigScawa | None = None) -> str:
    return os.path.join(_cartella_snippets(config), _pulisci_host(host) + ".json")


def carica_snippet(fonte: str, config: ConfigScawa | None = None) -> "Snippet | None":
    """The stored snippet for `fonte`'s host, or None. Does not raise."""
    host = _host(fonte) or (fonte or "").strip().lower()
    if not host:
        return None
    d = _leggi_json(_percorso_snippet(host, config))
    if not isinstance(d, dict):
        return None
    return Snippet.from_dict(d)


def salva_snippet(snippet: Snippet, config: ConfigScawa | None = None) -> bool:
    """Persist a snippet (one file per host, atomic). Does not raise."""
    host = _host(snippet.fonte) or snippet.fonte
    if not host:
        return False
    with _lock:
        return _scrivi_json(_percorso_snippet(host, config), snippet.to_dict())


def elenca_snippet(config: ConfigScawa | None = None) -> "list[Snippet]":
    """All stored snippets. Empty if the folder does not exist. Does not raise."""
    cart = _cartella_snippets(config)
    out: list[Snippet] = []
    try:
        nomi = os.listdir(cart)
    except OSError:
        return out
    for nome in nomi:
        if nome.endswith(".json"):
            d = _leggi_json(os.path.join(cart, nome))
            if isinstance(d, dict):
                out.append(Snippet.from_dict(d))
    return out


# -- snippet execution context (the ONLY I/O a snippet may do) ----------------

class ErroreSnippet(Exception):
    """A snippet was rejected (validation) or failed/overran at run time."""


class ContestoSnippet:
    """The `ctx` object a snippet's `accedi(ctx)` receives. It is the **only** I/O a
    snippet is given: the injected fetch (already behind the SSRF guard and the
    domain blacklist), the bundled extractor, the snippet's params and cursor, and a
    few helpers. A snippet imports nothing and reaches nothing else.

    The context enforces the per-run caps from `ConfigRaccoltaScawa`: `ctx.fetch`
    refuses hosts outside the snippet's own source (so a snippet cannot pivot to
    other domains) and counts calls against `sandbox_max_fetch`.

    This object is a *capability* boundary, not a security boundary on its own: it
    narrows what a well-behaved snippet can do, but an in-process snippet that breaks
    out of the restricted interpreter could reach past it. The real isolation is the
    executor (and, in production, an external sandbox). See docs/xaiscawa-sandbox.md."""

    def __init__(self, snippet: "Snippet", *, fetch, fonti=None,
                 config: ConfigScawa | None = None, cursore=None,
                 params: dict | None = None) -> None:
        self._snippet = snippet
        self._fetch = fetch
        self._fonti = fonti
        self.config = config if config is not None else config_attiva()
        self.fonte = snippet.fonte
        self.lingua = snippet.lingua
        self.cursore = cursore
        self.params = dict(params or {})
        self.timeout = float(self.config.timeout)
        self._host = _host(snippet.fonte) or snippet.fonte
        self._n_fetch = 0

    def fetch(self, url: str, timeout: float | None = None):
        """Fetch `url` through the injected fetcher. Refuses URLs outside the
        snippet's own source host (no pivot to other domains) and against the
        blacklist; counts against `sandbox_max_fetch`. Returns (stato, html) or None."""
        cap = self.config.raccolta.sandbox_max_fetch
        if cap and self._n_fetch >= cap:
            raise ErroreSnippet(f"snippet exceeded fetch cap ({cap})")
        h = _host(url or "")
        if not h or h != self._host:
            raise ErroreSnippet(f"snippet may only fetch its own host "
                                f"({self._host}), not {h or url!r}")
        if self._fonti is not None and not self._fonti.ammesso(url):
            raise ErroreSnippet(f"host {h} is blacklisted")
        self._n_fetch += 1
        return self._fetch(url, int(timeout if timeout is not None else self.timeout))

    def estrai(self, html: str, url: str, stato: int):
        """Extract a page model from HTML (the bundled, deterministic extractor)."""
        from xaiscawa.estrattore import estrai as _estrai
        return _estrai(html, url, int(stato))

    def carta(self, campi: dict, *, url: str = "", chiave: str = "") -> dict:
        """Build a record dict for one card (the snippet returns a list of these)."""
        return {"campi": dict(campi or {}), "url": url, "chiave": chiave,
                "fonte": self.fonte, "lingua": self.lingua}


# -- snippet executor (pluggable; the bundled one is in-process, NOT a boundary) --

# AST node types a snippet may use. Deliberately NO Import/ImportFrom, no `global`/
# `nonlocal`, no `with`/`async`, no comprehension-of-nothing tricks beyond plain
# control flow and data. This ALLOWLIST is a hardening heuristic, not a proof of
# safety: see the module header and docs/xaiscawa-sandbox.md.
_NODI_AMMESSI = (
    ast.Module, ast.FunctionDef, ast.Return, ast.Pass,
    ast.Assign, ast.AugAssign, ast.AnnAssign,
    ast.Expr, ast.Call, ast.Attribute, ast.Name, ast.Load, ast.Store, ast.Del,
    ast.Constant, ast.FormattedValue, ast.JoinedStr,
    ast.List, ast.Tuple, ast.Dict, ast.Set,
    ast.Subscript, ast.Slice, ast.Index if hasattr(ast, "Index") else ast.Slice,
    ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.And, ast.Or, ast.Not, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
    ast.Mod, ast.Pow, ast.USub, ast.UAdd,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
    ast.Is, ast.IsNot,
    ast.If, ast.For, ast.While, ast.Break, ast.Continue,
    ast.comprehension, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp,
    ast.arguments, ast.arg, ast.keyword, ast.Starred,
    ast.IfExp,
)

# Attribute access to dunder names is a classic sandbox-escape vector
# (`().__class__.__bases__...`). Forbid any attribute starting with "__".
_DUNDER_RE = re.compile(r"^__")

# A minimal, safe-ish builtins set given to a snippet. NOTE: even this is not a
# guarantee — `EsecutoreRistretto` is defence in depth, not a boundary.
_BUILTIN_SICURI = {
    "True": True, "False": False, "None": None,
    "len": len, "range": range, "enumerate": enumerate, "zip": zip,
    "min": min, "max": max, "sum": sum, "sorted": sorted, "reversed": reversed,
    "abs": abs, "round": round, "int": int, "float": float, "str": str,
    "bool": bool, "list": list, "dict": dict, "tuple": tuple, "set": set,
    "any": any, "all": all, "map": map, "filter": filter, "repr": repr,
}


def _valida_ast(codice: str) -> None:
    """Static validation of snippet source: it MUST define `accedi`, use only
    allowlisted nodes, no imports, and no dunder attribute access. Raises
    `ErroreSnippet` on any violation. This is a necessary filter, not a sufficient
    one — it narrows the attack surface before execution."""
    try:
        albero = ast.parse(codice, mode="exec")
    except SyntaxError as e:
        raise ErroreSnippet(f"snippet does not parse: {e}") from e
    func = [n for n in albero.body if isinstance(n, ast.FunctionDef)
            and n.name == "accedi"]
    if not func:
        raise ErroreSnippet("snippet must define a function `accedi`")
    for nodo in ast.walk(albero):
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            raise ErroreSnippet("snippet must not import anything")
        if isinstance(nodo, (ast.Global, ast.Nonlocal)):
            raise ErroreSnippet("snippet must not use global/nonlocal")
        if isinstance(nodo, (ast.Lambda,)):
            # lambdas are fine in principle, but keep the surface small.
            continue
        if isinstance(nodo, ast.Attribute) and _DUNDER_RE.match(nodo.attr or ""):
            raise ErroreSnippet(f"snippet must not access dunder attribute "
                                f"{nodo.attr!r}")
        if isinstance(nodo, ast.Name) and _DUNDER_RE.match(nodo.id or ""):
            raise ErroreSnippet(f"snippet must not reference dunder name {nodo.id!r}")
        if not isinstance(nodo, _NODI_AMMESSI):
            raise ErroreSnippet(f"snippet uses a disallowed construct: "
                                f"{type(nodo).__name__}")


class Esecutore:
    """The snippet-executor interface. Implement it to run snippets in whatever
    isolation you trust (a subprocess with resource limits, a container such as
    gVisor, a microVM such as Firecracker, or a provider's code-execution service),
    and inject it into `Pianificatore`. See docs/xaiscawa-sandbox.md for adapter
    sketches. The method returns the snippet's records (a list of dicts)."""

    def esegui(self, snippet: "Snippet", ctx: "ContestoSnippet") -> list:  # pragma: no cover
        raise NotImplementedError


class EsecutoreRistretto(Esecutore):
    """A reference **in-process** executor: it validates the snippet's AST, compiles
    it with no imports and a restricted builtins set, calls `accedi(ctx)` with a
    wall-clock watchdog, and caps the number/size of returned records.

    ⚠️ **This is NOT a security boundary.** Python cannot be fully sandboxed in
    process; a determined adversary can escape a restricted-exec/AST scheme. Use this
    only for code you trust (your own compiler + model, inputs you control) as a
    defence-in-depth layer. For untrusted input or production, implement `Esecutore`
    over an EXTERNAL sandbox. See docs/xaiscawa-sandbox.md.

    The wall-clock limit is enforced cooperatively (a watchdog thread that cannot
    force-stop CPU-bound native code); an external sandbox is the only robust way to
    bound CPU/memory. This executor refuses to run at all unless
    `ConfigRaccoltaScawa.esecutore_abilitato` is True."""

    def __init__(self, config: ConfigScawa | None = None) -> None:
        self.config = config if config is not None else config_attiva()

    def esegui(self, snippet: "Snippet", ctx: "ContestoSnippet") -> list:
        rac = self.config.raccolta
        if not rac.esecutore_abilitato:
            raise ErroreSnippet(
                "in-process snippet execution is disabled "
                "(set raccolta.esecutore_abilitato=True to allow it, and read "
                "docs/xaiscawa-sandbox.md first)")
        if not snippet.valido():
            raise ErroreSnippet("snippet is not valid (shape/contract)")
        _valida_ast(snippet.codice)
        func = self._compila(snippet.codice)
        record = self._chiama_con_timeout(func, ctx, rac.sandbox_timeout)
        return self._limita(record, rac)

    @staticmethod
    def _compila(codice: str):
        """Compile the snippet with a restricted global namespace and extract
        `accedi`. No imports are possible (none in the AST, and `__import__` is not
        in the builtins)."""
        globali = {"__builtins__": dict(_BUILTIN_SICURI)}
        locali: dict = {}
        try:
            exec(compile(codice, "<snippet>", "exec"), globali, locali)  # noqa: S102
        except Exception as e:  # noqa: BLE001
            raise ErroreSnippet(f"snippet failed to load: {e}") from e
        func = locali.get("accedi") or globali.get("accedi")
        if not callable(func):
            raise ErroreSnippet("snippet does not define a callable `accedi`")
        return func

    @staticmethod
    def _chiama_con_timeout(func, ctx, timeout: float):
        """Call `accedi(ctx)` with a cooperative wall-clock watchdog. NOTE: a thread
        watchdog cannot interrupt a tight CPU loop or native call — it bounds typical
        I/O-bound runs, not adversarial CPU exhaustion. Only an external sandbox
        bounds CPU/memory robustly."""
        import threading as _t
        risultato: list = []
        errore: list = []

        def _corri():
            try:
                risultato.append(func(ctx))
            except Exception as e:  # noqa: BLE001 - surfaced as ErroreSnippet below
                errore.append(e)

        th = _t.Thread(target=_corri, daemon=True)
        th.start()
        th.join(max(0.1, float(timeout)))
        if th.is_alive():
            raise ErroreSnippet(f"snippet exceeded the time limit ({timeout}s); "
                                "the run was abandoned (thread cannot be force-killed "
                                "— use an external sandbox for hard limits)")
        if errore:
            raise ErroreSnippet(f"snippet raised: {errore[0]}") from errore[0]
        return risultato[0] if risultato else []

    @staticmethod
    def _limita(record, rac) -> list:
        """Enforce the record-count and total-output caps on the snippet's result."""
        if not isinstance(record, (list, tuple)):
            raise ErroreSnippet("snippet must return a list of record dicts")
        record = list(record)
        if rac.sandbox_max_record and len(record) > rac.sandbox_max_record:
            raise ErroreSnippet(
                f"snippet returned too many records ({len(record)} > "
                f"{rac.sandbox_max_record})")
        if rac.sandbox_max_output:
            taglia = len(json.dumps(record, default=str, ensure_ascii=False))
            if taglia > rac.sandbox_max_output:
                raise ErroreSnippet(
                    f"snippet output too large ({taglia} > {rac.sandbox_max_output} "
                    "chars)")
        puliti = []
        for r in record:
            if isinstance(r, dict):
                puliti.append(r)
        return puliti


# -- subprocess executor (a real OS boundary with resource limits) ------------
#
# POSIX only: it relies on `resource.setrlimit` and fork semantics. On Windows it
# refuses to construct (there is no equivalent; use a container/VM or a provider
# service — see docs/xaiscawa-sandbox.md). It is a genuine boundary for CPU, memory,
# file size and wall-clock — the things `EsecutoreRistretto` cannot bound in-process
# — but the child still shares the host kernel: pair it with seccomp / a container
# for defence against kernel-level attacks.

# The worker runs in the CHILD. It reads one JSON job on stdin, sets rlimits, runs
# the snippet under the SAME in-process restrictions (so the AST/builtins filter is
# applied on the far side of the boundary too), and writes {"records": [...]} or
# {"error": "..."} as JSON on stdout. It imports nothing of the host app's state.
_WORKER_SORGENTE = r'''
import sys, os, json, resource, socket

def _applica_rlimit(lim):
    def _set(k, v):
        if v and v > 0:
            try:
                resource.setrlimit(k, (v, v))
            except (ValueError, OSError):
                pass
    _set(resource.RLIMIT_CPU, int(lim.get("cpu", 0)))          # seconds of CPU
    _set(resource.RLIMIT_AS, int(lim.get("mem", 0)))           # address space (bytes)
    _set(resource.RLIMIT_FSIZE, int(lim.get("fsize", 0)))      # max file write (bytes)
    _set(resource.RLIMIT_NOFILE, int(lim.get("nofile", 0)))    # open file descriptors
    try:
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))      # no new processes
    except (ValueError, OSError):
        pass

def main():
    job = json.loads(sys.stdin.read() or "{}")
    _applica_rlimit(job.get("rlimit", {}))
    # Re-run xaiscawa's own validation + restricted exec in the child, so the far
    # side of the boundary is not a bare `exec`.
    from xaiscawa.raccolta import (ContestoSnippet, EsecutoreRistretto, Snippet,
                                   ErroreSnippet, _valida_ast)
    from xaiscawa.config import ConfigScawa, ConfigRaccoltaScawa
    from xaiscawa import fetcher as _f

    rac = ConfigRaccoltaScawa(
        attiva=True, esecutore_abilitato=True,
        sandbox_timeout=float(job.get("timeout", 10.0)),
        sandbox_max_record=int(job.get("max_record", 1000)),
        sandbox_max_fetch=int(job.get("max_fetch", 50)),
        sandbox_max_output=int(job.get("max_output", 1000000)),
    )
    cfg = ConfigScawa(raccolta=rac, timeout=int(job.get("timeout", 10.0)))
    snip = Snippet(fonte=job["fonte"], lingua=job.get("lingua", ""),
                   codice=job["codice"])
    fetch = lambda url, timeout, dati=None: _f.scarica_html(url, int(timeout), dati=dati)
    ctx = ContestoSnippet(snip, fetch=fetch, config=cfg,
                          cursore=job.get("cursore"), params=job.get("params") or {})
    try:
        records = EsecutoreRistretto(cfg).esegui(snip, ctx)
        sys.stdout.write(json.dumps({"records": records}, default=str))
    except Exception as e:
        sys.stdout.write(json.dumps({"error": str(e)[:500]}))

if __name__ == "__main__":
    main()
'''


class EsecutoreSottoprocesso(Esecutore):
    """A snippet executor that runs each snippet in a **separate Python process** with
    POSIX `resource` limits (CPU, address space, file size, fds, no sub-processes) and
    a parent-side kill deadline. Unlike `EsecutoreRistretto`, this bounds CPU and
    memory for real — a tight loop or a huge allocation hits a hard limit instead of
    hanging/OOMing the host.

    **POSIX only.** On a platform without `resource` (e.g. Windows) construction
    raises `ErroreSnippet`: use a container/microVM or a provider service there.

    **Still shares the host kernel.** A process boundary with rlimits stops resource
    exhaustion and most accidental damage, but a kernel-level exploit can cross it.
    For untrusted code at scale, run this child inside a hardened sandbox (gVisor) or
    a microVM (Firecracker). See docs/xaiscawa-sandbox.md.

    The snippet is validated and run under the SAME `EsecutoreRistretto` restrictions
    inside the child, so the AST/builtins filter applies on both sides of the
    boundary. The child uses the bundled stdlib fetcher (still host-pinned and
    blacklist-checked by `ContestoSnippet`); the injected `fetch` of an in-process
    `ctx` cannot cross the process boundary and is not used here.

    `limite_memoria` (bytes) and `limite_fsize` (bytes) default to conservative caps;
    `limite_nofile` caps open descriptors. The CPU limit is derived from
    `sandbox_timeout` (ceil + 1s of headroom); the parent also kills the child at
    `sandbox_timeout + grazia` wall-clock."""

    def __init__(self, config: ConfigScawa | None = None, *,
                 python_eseguibile: str | None = None,
                 limite_memoria: int = 256 * 1024 * 1024,
                 limite_fsize: int = 16 * 1024 * 1024,
                 limite_nofile: int = 64,
                 grazia: float = 2.0) -> None:
        import sys as _sys
        try:
            import resource  # noqa: F401 - POSIX-only; presence is the gate
        except Exception as e:  # pragma: no cover - platform dependent
            raise ErroreSnippet(
                "EsecutoreSottoprocesso needs POSIX `resource` (it is Unix-only); "
                "on this platform use a container/microVM or a provider sandbox "
                "— see docs/xaiscawa-sandbox.md") from e
        self.config = config if config is not None else config_attiva()
        self.python = python_eseguibile or _sys.executable
        self.limite_memoria = int(limite_memoria)
        self.limite_fsize = int(limite_fsize)
        self.limite_nofile = int(limite_nofile)
        self.grazia = float(grazia)

    def esegui(self, snippet: "Snippet", ctx: "ContestoSnippet") -> list:
        import math
        import subprocess

        rac = self.config.raccolta
        if not rac.esecutore_abilitato:
            raise ErroreSnippet(
                "snippet execution is disabled "
                "(set raccolta.esecutore_abilitato=True; read docs/xaiscawa-sandbox.md)")
        if not snippet.valido():
            raise ErroreSnippet("snippet is not valid (shape/contract)")
        # Validate in the PARENT too, before spawning: fail fast on obvious rejects.
        _valida_ast(snippet.codice)

        timeout = float(rac.sandbox_timeout)
        job = {
            "fonte": snippet.fonte, "lingua": snippet.lingua, "codice": snippet.codice,
            "params": dict(ctx.params), "cursore": ctx.cursore,
            "timeout": timeout, "max_record": rac.sandbox_max_record,
            "max_fetch": rac.sandbox_max_fetch, "max_output": rac.sandbox_max_output,
            "rlimit": {
                "cpu": int(math.ceil(timeout)) + 1,
                "mem": self.limite_memoria,
                "fsize": self.limite_fsize,
                "nofile": self.limite_nofile,
            },
        }
        try:
            proc = subprocess.run(
                [self.python, "-I", "-c", _WORKER_SORGENTE],
                input=json.dumps(job),
                capture_output=True, text=True,
                timeout=timeout + self.grazia,
            )
        except subprocess.TimeoutExpired as e:
            raise ErroreSnippet(
                f"snippet exceeded the wall-clock limit "
                f"({timeout + self.grazia}s); the child was killed") from e

        out = (proc.stdout or "").strip()
        if not out:
            raise ErroreSnippet(
                f"snippet child produced no output "
                f"(exit {proc.returncode}; stderr: {(proc.stderr or '')[:200]})")
        try:
            risposta = json.loads(out)
        except ValueError as e:
            raise ErroreSnippet(f"snippet child returned non-JSON output") from e
        if "error" in risposta:
            raise ErroreSnippet(f"snippet failed in the sandbox: {risposta['error']}")
        record = risposta.get("records", [])
        # Re-apply the caps in the parent: the boundary isolated execution, it does
        # not vouch for the data.
        return EsecutoreRistretto._limita(record, rac)


# -- compiler (produces code; does NOT execute it) ----------------------------

# The constrained schema of the model's snippet output: the Python code plus the
# fields it extracts and a cadence suggestion. Constrained decoding keeps the output
# shape predictable.
SCHEMA_SNIPPET = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "codice": {"type": "string"},
        "campi": {"type": "array", "items": {"type": "string"}},
        "cadenza": {"type": "string"},
        "note": {"type": "string"},
    },
    "required": ["codice"],
}

# LLM prompt kept in Italian: it drives compilation for Italian sites (functional,
# not a UI string). It asks for the fixed `accedi(ctx)` contract and forbids imports
# and raw I/O — the snippet must use only `ctx` (so a future sandbox can run it
# safely). Nothing is executed in this slice; the text documents the target contract.
_SISTEMA_COMPILA = (
    "Sei un compilatore di accessi web. Ricevi ciò che si sa di un sito (appunti di "
    "navigazione, ricette di interrogazione, esempi della vista testuale «vus») e "
    "scrivi UNA funzione Python che recupera i record di quel sito.\n"
    "\n"
    "Contratto OBBLIGATORio della funzione:\n"
    "  def accedi(ctx):\n"
    "      # restituisce una lista di dict {campo: valore}, un record per elemento\n"
    "\n"
    "REGOLE (una funzione che le viola è inutile):\n"
    "- NON importare nulla. NON usare rete, file o os direttamente.\n"
    "- Usa SOLO i metodi di `ctx`: ctx.fetch(url, timeout), ctx.estrai(html, url, "
    "stato), ctx.params, ctx.timeout, ctx.url_elenco(...), ctx.seleziona(pagina), "
    "ctx.carta(voce), ctx.cursore.\n"
    "- Leggi in modo INCREMENTALE: parti da ctx.cursore e restituisci solo i record "
    "nuovi o cambiati.\n"
    "- Deterministica: nessuna casualità, nessuna chiamata a un modello.\n"
    "Rispondi con il solo codice della funzione e l'elenco dei campi estratti."
)


class Compilatore:
    """Compiles a source's navigation knowledge into a stored access `Snippet`.

    It receives the LLM client by **injection** (`ClientLLM`, the same `.testo(...)`
    adapter the `Navigatore` uses). `compila(fonte, conoscenza)` asks the model for a
    snippet under `SCHEMA_SNIPPET`, builds a `Snippet` and **stores** it. It does NOT
    execute the returned code — running model-authored Python safely is the separate,
    sandboxed step performed by an `Esecutore` (see docs/xaiscawa-sandbox.md). Without
    a client, or with the layer off, it is inert (returns None).

    `conoscenza` is the knowledge dict the caller assembles from the existing
    artifacts — e.g. {"appunti": [...], "ricette": [...], "esempi": [...],
    "obiettivo": "..."}. This module does not reach into `contesti`/`registro` itself,
    to stay decoupled; the caller (or a thin helper) passes what the model should see.
    """

    def __init__(self, client_llm=None, *, config: ConfigScawa | None = None) -> None:
        self.client = client_llm
        self.config = config if config is not None else config_attiva()

    def disponibile(self) -> bool:
        return self.client is not None and self.config.raccolta.attiva

    def compila(self, fonte: str, conoscenza: dict, *, lingua: str = "",
                timeout: float = 45.0) -> "Snippet | None":
        """Produce and store a snippet for `fonte` from `conoscenza`. Returns the
        stored `Snippet`, or None if inert / the model failed. Does not raise."""
        if not self.disponibile():
            logger.info("scawa raccolta: compiler inert (client=%s, attiva=%s)",
                        self.client is not None, self.config.raccolta.attiva)
            return None
        host = _host(fonte) or (fonte or "").strip().lower()
        if not host:
            return None
        utente = self._prompt_utente(host, conoscenza, lingua)
        try:
            grezzo = self.client.testo(
                [{"role": "system", "content": _SISTEMA_COMPILA},
                 {"role": "user", "content": utente}],
                schema=SCHEMA_SNIPPET, timeout=timeout)
            dato = json.loads(grezzo)
        except Exception:
            logger.info("scawa raccolta: snippet not produced for %s", host,
                        exc_info=True)
            return None
        codice = str(dato.get("codice") or "").strip()
        if not codice or "def accedi" not in codice:
            logger.info("scawa raccolta: snippet for %s has no accedi(); discarded",
                        host)
            return None
        snippet = Snippet(
            fonte=host, codice=codice,
            lingua=(lingua or "").strip().lower(),
            cadenza=str(dato.get("cadenza") or self.config.raccolta.cadenza_default),
            firma=self._firma(host, conoscenza))
        if not snippet.valido():
            return None
        salva_snippet(snippet, self.config)
        logger.info("scawa raccolta: snippet compiled and stored for %s "
                    "(%d chars, cadence %s)", host, len(codice), snippet.cadenza)
        return snippet

    @staticmethod
    def _prompt_utente(host: str, conoscenza: dict, lingua: str) -> str:
        appunti = conoscenza.get("appunti") or []
        ricette = conoscenza.get("ricette") or []
        esempi = conoscenza.get("esempi") or []
        obiettivo = conoscenza.get("obiettivo") or ""
        parti = [f"SITO: {host}", f"LINGUA: {lingua or '(predefinita)'}"]
        if obiettivo:
            parti.append(f"OBIETTIVO tipico: {obiettivo}")
        if appunti:
            parti.append("APPUNTI:\n" + "\n".join(f"- {a}" for a in appunti))
        if ricette:
            parti.append("RICETTE DI INTERROGAZIONE:\n"
                         + json.dumps(ricette, ensure_ascii=False, indent=2))
        if esempi:
            parti.append("ESEMPI della vista «vus»:\n" + "\n---\n".join(esempi))
        return "\n\n".join(parti)

    @staticmethod
    def _firma(host: str, conoscenza: dict) -> str:
        """A structural signature of what the snippet was compiled against: host +
        the knowledge inputs. Used later to detect drift (re-compile when it changes)."""
        base = host + "|" + json.dumps(conoscenza, sort_keys=True, ensure_ascii=False,
                                       default=str)
        return hashlib.sha1(base.encode("utf-8")).hexdigest()


# -- scheduler (selects due snippets; obtains records; merges them) -----------

class Pianificatore:
    """A scheduler tick over the stored snippets.

    `snippet_dovuti(ora)` returns the snippets due to run (by cadence). For each due
    snippet the scheduler obtains its records and merges them into the source's data
    list incrementally (`applica`), advancing the snippet's run timestamp.

    **Where the records come from.** `esegui_dovuti(...)` obtains records in one of
    two ways, in order:

      1. a `produttore(snippet) -> records` the caller passes (e.g. the caller's own
         external-sandbox runner, or a trusted extractor); or
      2. an injected `esecutore` (an `Esecutore`): the scheduler builds a
         `ContestoSnippet` (ctx) with the injected `fetch`/`fonti` and runs the
         snippet through the executor.

    If neither is available the snippet is skipped (no code is executed by default).
    **xaiscawa never runs snippet code unless you give it an executor or a producer**
    — and the bundled `EsecutoreRistretto` is not a security boundary (see
    docs/xaiscawa-sandbox.md). So the host owns *when* (cron/worker) and *how records
    are produced / how snippets are isolated*; xaiscawa owns *what is due* and the
    incremental merge."""

    def __init__(self, config: ConfigScawa | None = None, *, esecutore=None,
                 fetch=None, fonti=None) -> None:
        self.config = config if config is not None else config_attiva()
        self.esecutore = esecutore          # an Esecutore, or None
        self._fetch = fetch                 # injected fetch for ctx (None = bundled)
        self._fonti = fonti                 # a Fonti, for the ctx blacklist check

    def attivo(self) -> bool:
        return bool(self.config.raccolta.attiva)

    def snippet_dovuti(self, ora: float | None = None) -> "list[Snippet]":
        """The stored snippets due to run at `ora` (default: now). Empty if the layer
        is off. Only valid snippets (right contract, with `accedi`) are returned."""
        if not self.attivo():
            return []
        ora = time.time() if ora is None else ora
        cad = self.config.raccolta.cadenza_default
        return [s for s in elenca_snippet(self.config)
                if s.valido() and s.dovuto(ora, cad)]

    def applica(self, fonte: str, record, *, lingua: str = "") -> dict:
        """Merge `record` (DataCard or dicts) for `fonte` into its data list,
        incrementally. Returns the merge summary {aggiunte, aggiornate, invariate}."""
        lista = DataList(fonte, lingua=lingua, config=self.config)
        return lista.fondi(record)

    def esegui_snippet(self, snippet: "Snippet", *, cursore=None,
                       params: dict | None = None) -> list:
        """Run one snippet through the injected `esecutore`, building its ctx with the
        injected fetch/fonti. Raises `ErroreSnippet` if there is no executor or the
        run fails/overruns. Used by `esegui_dovuti` when no producer is given."""
        if self.esecutore is None:
            raise ErroreSnippet("no executor injected (and no producer given)")
        fetch = self._fetch
        if fetch is None:
            from xaiscawa import fetcher as _f
            fetch = lambda url, timeout, dati=None: _f.scarica_html(url, int(timeout),
                                                                    dati=dati)
        ctx = ContestoSnippet(snippet, fetch=fetch, fonti=self._fonti,
                              config=self.config, cursore=cursore, params=params)
        return self.esecutore.esegui(snippet, ctx)

    def esegui_dovuti(self, produttore=None, *, ora: float | None = None) -> dict:
        """One scheduler tick: for each due snippet, obtain its records (from
        `produttore(snippet)` if given, else the injected `esecutore`), merge them into
        the source's data list, and advance the snippet's run timestamp. Returns a
        per-source summary. Does not raise on a single source's failure (it is
        skipped, recorded as {"errore": True})."""
        ora = time.time() if ora is None else ora
        esiti: dict = {}
        for snippet in self.snippet_dovuti(ora):
            try:
                if produttore is not None:
                    record = list(produttore(snippet) or [])
                else:
                    record = list(self.esegui_snippet(snippet) or [])
            except Exception:
                logger.info("scawa raccolta: records not obtained for %s",
                            snippet.fonte, exc_info=True)
                esiti[snippet.fonte] = {"errore": True}
                continue
            esito = self.applica(snippet.fonte, record, lingua=snippet.lingua)
            snippet.eseguito_il = ora
            salva_snippet(snippet, self.config)
            esiti[snippet.fonte] = esito
        return esiti
