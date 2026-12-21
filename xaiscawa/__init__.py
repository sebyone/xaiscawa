"""xaiscawa: a textual virtual browser for LLM-driven web navigation.

A Python reimplementation of the core of **scawa** (the original Node/TypeScript
project in `web-crmpro/extra/scawa`): a virtual browser that opens a page and
returns a **textual representation** of it — the "vus" metalanguage: readable
content, **numbered navigable links** `[n]`, **resources** `{id}` and **forms**
`((n))`, stripping out JavaScript, styles and technical elements. It is meant for
an **LLM agent without a visual browser**: it receives the text and decides where
to go (`vai n`, `invia n`).

**A pure package, via dependency injection.** xaiscawa imports nothing from the
host app: it receives the LLM client, the HTML fetcher and the configuration. The
caller (`aiscr`) supplies the adapters (LLM from `aicommons.modelli`, fetch from
crawl4ai or `aicommons.rete`, config from `impostazioni`) and orchestrates the run.

Typical usage::

    from xaiscawa import Navigatore, ConfigScawa, imposta_config

    imposta_config(ConfigScawa.da_env())      # once at startup
    nav = Navigatore(client_llm=my_client, fetch=my_fetch)
    ris = nav.naviga("events in Bologna", "https://...", timeout=30)
    if ris:
        schede = ris.extra.get("schede", [])

Pieces (mirroring the modules of the original):
  * `tipi`       — the page model (`PaginaEstratta`, blocks/links/resources/forms)
  * `estrattore` — HTML5 → model, with `html.parser`
  * `metatesto`  — model → the textual "vus" metalanguage
  * `browser`    — the navigation session (open/go/fill/submit), injectable fetch
  * `navigatore` — the LLM-driven run (formerly `ScawaActor`), via DI
  * `fetcher`    — the bundled native fetcher (stdlib + basic SSRF), replaceable default
  * `config`     — `ConfigScawa` (the `ACTOR_SCAWA_*` parameters, injected)
  * `protocolli` — the interfaces the app implements (`ClientLLM`, `Fetch`)

No dependencies beyond the standard library: the DOM is read with `html.parser`.
"""

from __future__ import annotations

# The re-exports of the pure/config modules: they do NOT import `navigatore`, so
# there is no cycle (navigatore imports from `xaiscawa`, i.e. from here).
from xaiscawa import contesti  # noqa: F401
from xaiscawa import fetcher  # noqa: F401
from xaiscawa import obiettivo  # noqa: F401
from xaiscawa.config import (  # noqa: F401
    ConfigScawa, ConfigRagScawa, ConfigRaccoltaScawa, config_attiva, imposta_config,
)
from xaiscawa.protocolli import ClientLLM, Embedder  # noqa: F401
from xaiscawa.rag import MemoriaRag  # noqa: F401
from xaiscawa.modelli_nativi import EmbedderNativo, RerankerNativo  # noqa: F401
from xaiscawa.browser import Browser, SessioneScawa  # noqa: F401
from xaiscawa.estrattore import estrai  # noqa: F401
from xaiscawa.validatore import ValidatoreContenuti, ValidatoreRegex  # noqa: F401
# Optional extras, organized under xaiscawa.extra.<name>. Each imports its third-party
# dependency lazily, so these re-exports are safe without the extras installed.
from xaiscawa.extra.dlp import ValidatoreDLPHttp  # noqa: F401
from xaiscawa.extra.structured import EstrattoreStrutturato  # noqa: F401
from xaiscawa.fonti import Entry, Fonti  # noqa: F401
from xaiscawa.fonti import (  # noqa: F401
    aggiungi_entry,
    elenca_entries,
    rimuovi_entry,
)
from xaiscawa.metatesto import rendi  # noqa: F401
from xaiscawa.raccolta import (  # noqa: F401
    Compilatore,
    ContestoSnippet,
    DataCard,
    DataList,
    ErroreSnippet,
    Esecutore,
    EsecutoreRistretto,
    EsecutoreSottoprocesso,
    Pianificatore,
    Snippet,
)
from xaiscawa.profili import profilo_attivo  # noqa: F401
from xaiscawa.protocollo import PROTO_ID, PROTO_VERSIONE  # noqa: F401
from xaiscawa.registro import Navigazione, Passo  # noqa: F401
from xaiscawa.registro import nuova as nuova_navigazione  # noqa: F401
from xaiscawa.registro import salva as salva_navigazione  # noqa: F401
from xaiscawa.tipi import (  # noqa: F401
    BloccoContenuto,
    LinkNavigabile,
    PaginaEstratta,
    Risorsa,
)

# The Navigatore imports `from xaiscawa import Fonti, ...`: it must come AFTER the
# re-exports above, because those names must already exist in the package when it
# is imported.
from xaiscawa.navigatore import (  # noqa: E402,F401
    Navigatore,
    Risultato,
    imposta_lingua,
    imposta_obiettivo,
    lingua_attiva,
)

# Optional render-on-miss fetch adapter (Playwright). The module imports no browser
# at import time, so this is safe without the 'render' extra: the adapter is inert
# and falls back to the inner fetch until Playwright is installed.
from xaiscawa.extra.render import FetchRenderOnMiss  # noqa: E402,F401

# The generalized English surface of the package (Virtual User Service, VUS). It
# aliases the Italian names above, so it is imported LAST, once they all exist. Use
# `from xaiscawa.vus import Navigator, extract, ...` for the English API.
from xaiscawa import vus  # noqa: E402,F401

__all__ = [
    # DI and main surface
    "Navigatore", "Risultato", "ConfigScawa", "ConfigRagScawa", "ConfigRaccoltaScawa",
    "imposta_config", "config_attiva",
    "ClientLLM", "Embedder", "MemoriaRag", "EmbedderNativo", "RerankerNativo",
    "imposta_obiettivo", "imposta_lingua", "lingua_attiva", "fetcher",
    # browser and rendering
    "Browser", "SessioneScawa", "estrai", "rendi", "FetchRenderOnMiss",
    "ValidatoreContenuti", "ValidatoreRegex", "ValidatoreDLPHttp",
    "EstrattoreStrutturato",
    "PROTO_ID", "PROTO_VERSIONE",
    "BloccoContenuto", "LinkNavigabile", "PaginaEstratta", "Risorsa",
    "Entry", "Fonti", "profilo_attivo",
    "elenca_entries", "aggiungi_entry", "rimuovi_entry",
    "Navigazione", "Passo", "nuova_navigazione", "salva_navigazione",
    "contesti", "obiettivo",
    # incremental-harvesting layer (optional, off by default)
    "DataCard", "DataList", "Snippet", "Compilatore", "Pianificatore",
    "ContestoSnippet", "Esecutore", "EsecutoreRistretto", "EsecutoreSottoprocesso",
    "ErroreSnippet",
    # generalized English surface (Virtual User Service)
    "vus",
]
