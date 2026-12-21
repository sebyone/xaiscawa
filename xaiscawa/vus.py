"""The generalized **English** surface of xaiscawa — the Virtual User Service (VUS).

"VUS" is **Virtual User Service**: a machine-to-machine interface through which an
automated client acts in a human user's place, but only through the *admissible*
actions a system has sanctioned for automation (see `docs/vus-protocol-draft.md`).
xaiscawa is a reference realization of that idea for web navigation: it turns a page
into a bounded, self-describing textual surface — the «vus» rendering — that an
LLM-driven Virtual User reads and acts on.

The package's canonical identifiers are Italian (`Navigatore`, `estrai`, `rendi`,
…), because the Pertineo agents call that exact surface. This module adds **English
aliases** for every public name, so new code can use an English, generalized API
without breaking the Italian one. The objects are the *same* — these are aliases,
not wrappers:

    from xaiscawa.vus import Navigator, extract, render, Config
    # identical to xaiscawa.Navigatore / estrai / rendi / ConfigScawa

Both spellings stay supported. Method-level English aliases are added on the main
classes too (e.g. `Navigator.navigate` == `Navigatore.naviga`).
"""
from __future__ import annotations

import xaiscawa as _x

# -- class / function aliases (same objects, English names) -------------------

# Core navigation loop.
Navigator = _x.Navigatore
Result = _x.Risultato

# Configuration.
Config = _x.ConfigScawa
RagConfig = _x.ConfigRagScawa
HarvestConfig = _x.ConfigRaccoltaScawa
set_config = _x.imposta_config
active_config = _x.config_attiva

# Protocols / injected adapters.
LLMClient = _x.ClientLLM
Embedder = _x.Embedder
RagMemory = _x.MemoriaRag
NativeEmbedder = _x.EmbedderNativo
NativeReranker = _x.RerankerNativo

# Run state.
set_goal = _x.imposta_obiettivo
set_language = _x.imposta_lingua
active_language = _x.lingua_attiva

# Browser / rendering.
Browser = _x.Browser
Session = _x.SessioneScawa
extract = _x.estrai
render = _x.rendi
PROTO_ID = _x.PROTO_ID
PROTO_VERSION = _x.PROTO_VERSIONE

# Optional render-on-miss fetch adapter (Playwright).
RenderOnMissFetch = _x.FetchRenderOnMiss

# Optional content-policy validator (GDPR / security / ethics).
ContentValidator = _x.ValidatoreContenuti
RegexValidator = _x.ValidatoreRegex
HttpDLPValidator = _x.ValidatoreDLPHttp

# Optional structured-data extractor (JSON-LD / microdata / Open Graph).
StructuredExtractor = _x.EstrattoreStrutturato

# Page model.
ContentBlock = _x.BloccoContenuto
NavigableLink = _x.LinkNavigabile
ExtractedPage = _x.PaginaEstratta
Resource = _x.Risorsa

# Sources (starting points + domain filter) and profile.
Entry = _x.Entry
Sources = _x.Fonti
active_profile = _x.profilo_attivo
list_entries = _x.elenca_entries
add_entry = _x.aggiungi_entry
remove_entry = _x.rimuovi_entry

# Registry.
Navigation = _x.Navigazione
Step = _x.Passo
new_navigation = _x.nuova_navigazione
save_navigation = _x.salva_navigazione

# Incremental harvesting (the snippets layer).
DataCard = _x.DataCard
DataList = _x.DataList
Snippet = _x.Snippet
Compiler = _x.Compilatore
Scheduler = _x.Pianificatore
SnippetContext = _x.ContestoSnippet
Executor = _x.Esecutore
RestrictedExecutor = _x.EsecutoreRistretto
SubprocessExecutor = _x.EsecutoreSottoprocesso
SnippetError = _x.ErroreSnippet


# -- method-level English aliases on the main classes -------------------------
#
# Added as attributes pointing at the Italian methods (same function object), so
# `nav.navigate(...)` and `nav.naviga(...)` are interchangeable. Only the public
# methods are aliased; internal ones keep their Italian names.

def _aggiungi_alias(cls, coppie: dict) -> None:
    for inglese, italiano in coppie.items():
        # Resolve the Italian member on THIS class (so a subclass's override wins).
        membro = getattr(cls, italiano, None)
        if membro is None:
            continue
        # Skip only if the class defines the English name itself; an inherited alias
        # must be re-bound here, else it would point at a base-class method and not
        # dispatch to this class's override.
        if inglese in cls.__dict__:
            continue
        setattr(cls, inglese, membro)


_aggiungi_alias(Navigator, {
    "navigate": "naviga",
    "navigate_multi": "naviga_multi",
    "cards": "schede",
    "available": "disponibile",
})
_aggiungi_alias(Session, {
    "open": "apri",
    "go": "vai",
    "submit": "invia",
    "back": "indietro",
    "reload": "ricarica",
})
_aggiungi_alias(Sources, {
    "allowed": "ammesso",
    "entry_for": "entry_per",
    "language_for": "lingua_per",
    "login_for": "login_per",
    "covers": "copre",
    "is_generic": "e_generico",
})
_aggiungi_alias(Entry, {
    "valid": "valido",
    "language_of": "lingua_di",
})
_aggiungi_alias(RagMemory, {
    "available": "disponibile",
    "why_inert": "perche_inerte",
    "remember": "ricorda",
    "search": "cerca",
})
_aggiungi_alias(Config, {
    "supported_language": "lingua_supportata",
    "resolve_language": "risolvi_lingua",
    "from_env": "da_env",
})
# Harvesting layer.
_aggiungi_alias(DataList, {"merge": "fondi", "cards": "carte"})
_aggiungi_alias(Compiler, {"compile": "compila", "available": "disponibile"})
_aggiungi_alias(Scheduler, {
    "due_snippets": "snippet_dovuti",
    "apply": "applica",
    "run_due": "esegui_dovuti",
    "run_snippet": "esegui_snippet",
    "active": "attivo",
})
_aggiungi_alias(Snippet, {"valid": "valido", "due": "dovuto"})
_aggiungi_alias(Executor, {"run": "esegui"})
_aggiungi_alias(RestrictedExecutor, {"run": "esegui"})
_aggiungi_alias(SubprocessExecutor, {"run": "esegui"})
# `disponibile` is a @staticmethod; alias it preserving the descriptor so both
# `RenderOnMissFetch.available()` and `instance.available()` work.
if not hasattr(RenderOnMissFetch, "available"):
    RenderOnMissFetch.available = staticmethod(RenderOnMissFetch.disponibile)
_aggiungi_alias(RegexValidator, {"validate": "valida"})
_aggiungi_alias(HttpDLPValidator, {"validate": "valida"})
_aggiungi_alias(StructuredExtractor, {"extract": "estrai", "enrich": "arricchisci"})


__all__ = [
    "Navigator", "Result",
    "Config", "RagConfig", "HarvestConfig", "set_config", "active_config",
    "LLMClient", "Embedder", "RagMemory", "NativeEmbedder", "NativeReranker",
    "set_goal", "set_language", "active_language",
    "Browser", "Session", "extract", "render", "RenderOnMissFetch",
    "ContentValidator", "RegexValidator", "HttpDLPValidator", "StructuredExtractor",
    "PROTO_ID", "PROTO_VERSION",
    "ContentBlock", "NavigableLink", "ExtractedPage", "Resource",
    "Entry", "Sources", "active_profile", "list_entries", "add_entry", "remove_entry",
    "Navigation", "Step", "new_navigation", "save_navigation",
    "DataCard", "DataList", "Snippet", "Compiler", "Scheduler",
    "SnippetContext", "Executor", "RestrictedExecutor", "SubprocessExecutor",
    "SnippetError",
]
