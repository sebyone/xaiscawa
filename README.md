# xaiscawa

**xaiscawa** is a pure-Python, framework-free **LLM-driven web navigation**
engine: a **textual virtual browser** (the "vus" metalanguage). It opens a web
page, reduces it to a readable text representation — content, **numbered
navigable links** `[n]`, **resources** `{id}` and **forms** `((n))`, stripping
JavaScript, styles and technical noise — hands it to an LLM together with a
**goal** ("find the event listing / the detail page for X"), and **navigates**
(follows links, fills and submits forms, backtracks) until it reaches the target
page, whose HTML it returns.

It is a Python reconstruction of the core of **scawa** (originally a
Node/TypeScript project), rebuilt as a standalone, dependency-free package.

- **Pure via dependency injection.** xaiscawa imports **no** host application and
  **no** model SDK. It receives the LLM client, the HTML fetcher and the
  configuration from the caller. A **native stdlib fetcher** (with a basic SSRF
  guard) is bundled as a replaceable default, so the only hard requirement is the
  Python standard library — the DOM is parsed with `html.parser`.
- **Optional navigation memory (RAG).** A semantic memory of navigation
  notes/recipes is available but entirely optional; it delegates to the sibling
  projects [xairag](https://github.com/sebyone/xairag) (Python) or
  [xaiurag](https://github.com/sebyone/xaiurag) (C++). Without them the memory is
  inert and navigation still works.

Developed and maintained by the **development team of Sebyone S.r.l.** —
<developers@sebyone.it>. Released under the **Mozilla Public License 2.0** (see
[License](#license)).

---

## Documentation

| Document | Contents |
|---|---|
| **This README** | Overview, quick start, configurability, the "vus" format, the fetcher, install |
| [`docs/xaiscawa-overview.md`](docs/xaiscawa-overview.md) | Presentation, architecture, the navigation loop |
| [`docs/xaiscawa-refs.md`](docs/xaiscawa-refs.md) | **API reference** — `Navigatore`, `Browser`, config, types, memory |

### Table of contents

- [How to use it](#how-to-use-it)
- [What it exposes](#what-it-exposes)
- [The "vus" textual representation](#the-vus-textual-representation)
- [Configurability](#configurability)
  - [Injection points](#injection-points)
  - [`ConfigScawa` fields](#configscawa-fields)
  - [The optional navigation-memory RAG](#the-optional-navigation-memory-rag)
- [The bundled fetcher & security](#the-bundled-fetcher--security)
- [Install](#install)
- [Standalone use](#standalone-use)
- [Repository layout](#repository-layout)
- [Developers & contact](#developers--contact) · [License](#license)

---

## How to use it

```python
from xaiscawa import Navigatore, ConfigScawa, imposta_config

imposta_config(ConfigScawa.da_env())          # once, at application start-up
nav = Navigatore(client_llm=my_llm, fetch=my_fetch)   # both injected (fetch optional)
ris = nav.naviga("events in Bologna", "https://city-portal/...", timeout=30)
if ris:
    main_page = ris.html                       # the highest-weighted target page
    cards     = ris.extra.get("schede", [])    # all: [{url, stato, html, peso}]
```

`ConfigScawa.da_env()` reads the `ASCR_ACTOR_SCAWA_*` keys from the environment,
so an app that already populated `os.environ` from its own config needs nothing
more; it may also build `ConfigScawa(...)` by hand without touching the
environment. If you pass no `fetch`, xaiscawa uses its **bundled native fetcher**;
if you pass no `client_llm`, `nav.disponibile()` is `False` and navigation is a
no-op (the package degrades instead of crashing).

> The public API keeps its original (Italian) identifier names — `Navigatore`,
> `naviga`, `ConfigScawa`, `Fonti`, `contesti`, `obiettivo`, `MemoriaRag` — for
> compatibility with the agents that already consume it. All prose and
> documentation are in English.

---

## What it exposes

- **`Navigatore`** — the LLM-driven loop. `naviga(obiettivo, url, timeout) ->
  Risultato | None`; `naviga_multi(...)` for several starting pages;
  `disponibile() -> bool`.
- **`Risultato`** — `{url, stato, html, actor, extra}`; `extra` carries `schede`,
  `passi`, `peso`.
- **`SessioneScawa`** / **`Browser`** — low-level navigation (open / go / fill /
  submit), with an injectable `fetch=`.
- **`ConfigScawa`**, `imposta_config`, `config_attiva` — configuration.
- **`ClientLLM`**, **`Embedder`** (protocols) and the `Fetch` type — the
  interfaces the app implements.
- **`fetcher`** — the bundled native fetcher (replaceable default).
- **`estrai`**, **`rendi`**, `PaginaEstratta` and the types — the
  HTML → model → "vus" extraction.
- **`Fonti`**, `Entry` — the domain filter (blacklist only) and known start
  points; managed at runtime with `aggiungi_entry` / `elenca_entries` /
  `rimuovi_entry`.
- **`MemoriaRag`** — the optional navigation-memory RAG (see
  [below](#the-optional-navigation-memory-rag)).
- **`Navigazione`**, `Passo`, `nuova_navigazione`, `salva_navigazione`,
  `contesti`, `obiettivo` — the navigation log and per-domain notes/goal builders.

---

## The "vus" textual representation

xaiscawa turns an HTML page into a compact text an LLM can act on:

- **readable content** — the text, cleaned of scripts/styles/technical markup;
- **numbered navigable links** `[n]` — the LLM says `vai n` to follow link *n*;
- **resources** `{id}` — images/files referenced by the page;
- **forms** `((n))` — the LLM says `invia n` to submit form *n* (after filling).

The pipeline is `estrattore` (HTML5 → model, via `html.parser`) → `metatesto`
(model → the "vus" text) → `browser` (the open/go/fill/submit session). The LLM
never sees raw HTML; it reads "vus" and emits navigation commands.

---

## Configurability

Everything that is not injected is driven by a single `ConfigScawa`, built by hand
or from the environment (`ConfigScawa.da_env()`, keys `ACTOR_SCAWA_*`). The RAG
memory has its own nested `ConfigRagScawa`.

### Injection points

| What | How | Default |
|---|---|---|
| **LLM client** | an object with `.testo(messaggi, schema=, pensiero=, timeout=) -> str` (see `protocolli.ClientLLM`) | none → `disponibile()` is `False` |
| **HTML fetcher** | `fetch(url, timeout, dati=None) -> (stato, html) \| None` (see `protocolli.Fetch`) | the **bundled native fetcher** (`fetcher.scarica_html`, stdlib + basic SSRF) |
| **configuration** | a `ConfigScawa` | `ConfigScawa()` defaults, or `config_attiva()` |
| **embedder** (memory only) | an `Embedder` (`.embed` / `.uno`), or auto-built from config | none → memory inert (unless `emb_url` is configured) |

The usage *logic* stays in the application: it builds the adapters (its real LLM
client, a JS-rendering fetcher, the config) and orchestrates the run. Typically
the app writes a thin **adapter** wrapping its LLM client and fetcher in the
expected signatures.

### `ConfigScawa` fields

Grouped (defaults in parentheses; the run defaults are **permissive**, for the
heuristic mode):

- **run**: `max_passi` (8), `max_risultati` (3), `tempo_massimo` (0 = no cap),
  `thinking` (False), `timeout` (45);
- **browser**: `delay_min` (1), `delay_max` (3), `max_caratteri_blocco` (2000),
  `max_link` (250), `max_risorse` (100);
- **identity**: `profilo` ("firefox"), `user_agent` (""), `lingua` ("it-IT,…");
- **cache**: `cache_abilitata` (True), `cache_cartella` (""), `cache_ttl_min`
  (1440), `cache_max_voci` (500);
- **log**: `registro` (True), `registro_max` (**0** = no pruning, "no deletions");
- **sources** (hand-curated, read-only): `fonti_cartella`, `entries_file`,
  `blacklist_file` (the only domain filter: no whitelist — navigate anywhere
  except blacklisted domains);
- **contexts**: `contesti_max` (**0** = no cap, "no deletions");
- **rag** (semantic memory, nested `ConfigRagScawa`): see below.

`cache_cartella` and `fonti_cartella` left empty fall back to paths relative to
the app's working directory (`scawa_cache/`, and the entries/blacklist files in
the cwd). In the standalone package there is **no** hard-wired path to a host
service tree, so it is best to set them explicitly.

### The optional navigation-memory RAG

`MemoriaRag` indexes navigation notes/recipes (key `contesto|<dominio>`, short and
per-domain) and retrieves them for similar goals, over the **OpenAI Vector
Stores** interface. It is **optional** and **injected**:

- The engine is chosen by `rag_provider`: **`xairag`** (Python RAG, Qdrant /
  PostgreSQL — [repo](https://github.com/sebyone/xairag)) or **`xaiurag`** (C++
  embedded — [repo](https://github.com/sebyone/xaiurag)); same interface,
  interchangeable. Both are **optional imports** — without the chosen provider the
  memory is inert.
- The **embedder** (and optional **reranker**) is either **injected** by the app,
  or **auto-built from config** by xaiscawa's bundled stdlib HTTP clients
  (`EmbedderNativo` / `RerankerNativo`) from `ConfigRagScawa.emb_*` / `rerank_*`.
- It is active by default (`rag_attivo`); `ricorda` is idempotent per key
  (updates, never duplicates). The `Navigatore` builds it from `embedder=` and
  exposes it as `.memoria`.

`ConfigRagScawa` fields: `attivo`, `provider` (`xairag`|`xaiurag`), `backend`
(`qdrant`, xairag), `qdrant_path`/`qdrant_url` (xairag), `db_path` (xaiurag),
`collezione` ("scawa_navigazione"), `dimensione` (1024), `k` (4), and the
connector keys `emb_url`/`emb_modello`/`emb_api_key`, `rerank_url`/`rerank_modello`/
`rerank_api_key`. Install the memory's optional deps with `pip install
".[rag]"`.

---

## The bundled fetcher & security

The native fetcher (`fetcher.py`) uses only the standard library and applies
basic SSRF protections: `http`/`https` only; every host is resolved and rejected
if the IP is private/loopback/link-local/reserved — **at each redirect**;
connection is made to the already-verified IP (against DNS rebinding); byte and
time caps. It is **not** as robust as a production fetcher: no JS rendering, no
`robots.txt`, no retries. For the strongest behaviour (JS rendering, full SSRF)
the app injects its own `fetch`, e.g. one backed by a headless browser.

---

## Install

xaiscawa is a pure-Python package; the core has **no runtime dependency beyond
the standard library**:

```bash
pip install .                 # core (stdlib only), from the repo root
pip install ".[rag]"          # + the optional navigation-memory RAG (xairag + qdrant-client)
```

The **LLM client**, the **embedder** and (optionally) the **fetcher** are
injected by the host application — xaiscawa installs no model SDK or HTTP library.

---

## Standalone use

xaiscawa is self-contained and usable outside any particular application. The
minimum to drive it is an **LLM client** exposing `.testo(...)`; everything else
has a default or is optional:

```python
from xaiscawa import Navigatore, ConfigScawa, imposta_config

class MyLLM:
    def testo(self, messaggi, schema=None, pensiero=False, timeout=45) -> str:
        ...  # call your OpenAI-compatible / local model, return the reply text

imposta_config(ConfigScawa(cache_cartella="scawa_cache",
                           max_passi=8, timeout=45))
nav = Navigatore(client_llm=MyLLM())           # bundled fetcher, no memory
ris = nav.naviga("opening hours of the museum", "https://museum.example/")
print(ris.html if ris else "not found")
```

Add the memory only if you want it: `pip install ".[rag]"`, then pass an
`embedder=` (or configure `ConfigRagScawa.emb_url`) and pick a `rag_provider`.
The low-level `Browser` / `SessioneScawa` and the `estrai` / `rendi` helpers are
also usable directly if you only want HTML → "vus" rendering without the LLM loop.

---

## Repository layout

```
xaiscawa/
├── xaiscawa/                   # the Python package
│   ├── __init__.py            # public API (Navigatore, ConfigScawa, Fonti, …)
│   ├── navigatore.py          # the LLM-driven navigation loop (DI)
│   ├── browser.py             # the navigation session (open/go/fill/submit)
│   ├── estrattore.py          # HTML5 → model, via html.parser
│   ├── metatesto.py           # model → the "vus" textual metalanguage
│   ├── tipi.py                # the page model (PaginaEstratta, blocks/links/…)
│   ├── fetcher.py             # bundled native fetcher (stdlib + basic SSRF)
│   ├── obiettivo.py           # goal builders (per_eventi/per_scheda/…)
│   ├── config.py              # ConfigScawa + nested ConfigRagScawa
│   ├── protocolli.py          # ClientLLM / Embedder / Fetch interfaces
│   ├── protocollo.py          # the "vus" protocol id/version
│   ├── profili.py             # browser identity profiles
│   ├── fonti.py               # domain filter (blacklist) + known start points
│   ├── contesti.py            # per-URL navigation notes
│   ├── cache.py               # page cache
│   ├── registro.py            # navigation log ("no deletions")
│   ├── rag.py                 # optional memory (xairag / xaiurag, injected)
│   └── modelli_nativi.py      # stdlib HTTP embedder/reranker (autogen)
├── docs/
│   ├── xaiscawa-overview.md    # presentation, architecture, the loop
│   └── xaiscawa-refs.md        # API reference
├── tools/
│   └── config.esempio.json    # configuration example
├── requirements.in            # (core: none) + optional RAG deps, documented
├── pyproject.toml             # pip-installable package (extra: rag)
├── CHANGELOG.md
└── LICENSE                    # Mozilla Public License 2.0
```

---

## Developers & contact

xaiscawa is developed and maintained by the **development team of
Sebyone S.r.l.** For questions, bug reports, or contributions, contact:

**developers@sebyone.it**

## License

**Mozilla Public License 2.0.** See [`LICENSE`](LICENSE). The full, canonical text
is published at <https://www.mozilla.org/en-US/MPL/2.0/>.
