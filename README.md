# xaiscawa

**xaiscawa** is a pure-Python, framework-free **LLM-driven web navigation**
engine, and a reference realization of a **Virtual User Service** (**VUS**): a
machine-to-machine surface through which an automated client acts in a human
user's place, but only through the bounded, self-describing actions a system
exposes for automation (see the [VUS protocol draft](docs/vus-protocol-draft.md)).

Concretely, it opens a web page, reduces it to a readable text representation —
content, **numbered navigable links** `[n]`, **resources** `{id}` and **forms**
`((n))`, stripping JavaScript, styles and technical noise (the **"vus"
rendering**) — hands it to an LLM together with a **goal** ("find the event
listing / the detail page for X"), and **navigates** (follows links, fills and
submits forms, backtracks) until it reaches the target page, whose HTML it returns.
The rendered links and forms are exactly the admissible actions the Virtual User
may take; everything stripped is, by design, not exposed.

It is a Python reconstruction of the core of **scawa** (originally a
Node/TypeScript project), rebuilt as a standalone, dependency-free package.

The package's canonical API keeps **Italian** identifiers (`Navigatore`, `estrai`,
`rendi`, …); an equivalent **English** surface is available under
[`xaiscawa.vus`](xaiscawa/vus.py) (`Navigator`, `extract`, `render`, …) — the same
objects, English names.

**Version 0.1.0** · Python ≥ 3.10 · MPL-2.0

- **Pure via dependency injection.** xaiscawa imports **no** host application and
  **no** model SDK. It receives the LLM client, the HTML fetcher and the
  configuration from the caller. A **native stdlib fetcher** (with a basic SSRF
  guard) is bundled as a replaceable default, so the only hard requirement is the
  Python standard library — the DOM is parsed with `html.parser`.
- **Optional JavaScript rendering (render-on-miss).** The bundled fetcher reads only
  server-delivered HTML; for SPA/CSR pages the optional `render` extra adds
  `FetchRenderOnMiss` (Playwright), which renders in a headless browser **only when**
  the cheap fetch comes back empty — server-rendered pages never pay the browser cost.
  `pip install "xaiscawa[render]"` then `playwright install chromium`. See
  [The `render` extra](docs/xaiscawa-setup.md#the-render-extra-javascript-rendering).
- **Optional navigation memory (RAG).** A semantic memory of navigation
  notes/recipes is available but entirely optional; it delegates to the sibling
  projects [xairag](https://github.com/sebyone/xairag) (Python) or
  [xaiurag](https://github.com/sebyone/xaiurag) (C++). Without them the memory is
  inert and navigation still works.
- **Multi-language content, default-only for now.** The content language of a run
  is resolved from the source and carried through (`Risultato.extra["lingua"]`);
  the design supports several content/source languages, but today it navigates the
  default (`"it"`).
- **Incremental harvesting (optional, off by default).** Turns navigation knowledge
  into reusable Python access *snippets*, runs them in a **sandbox** on a schedule
  (no LLM at run time), and grows **data cards/lists** incrementally. Executing a
  snippet runs model-authored code: it is gated separately and uses a **pluggable
  executor** — the bundled in-process one is a hardening layer, **not** a security
  boundary (see [`docs/xaiscawa-sandbox.md`](docs/xaiscawa-sandbox.md)). Purely
  additive and off unless enabled.
- **Optional content-policy validator (GDPR / security / ethics).** An **injectable**
  gate inspects each extracted page before it is cached or shown to the model, so it
  can **redact** personal data (GDPR data-minimisation), **drop** secrets, or **block**
  non-compliant content. A regex reference implementation is bundled; for production
  you inject a DLP/classifier service. Inert unless injected. See
  [Configurable features](#configurable-features) and
  [the setup paragraph](docs/xaiscawa-setup.md#configuring-the-content-validator).

For a one-glance capability map, see the **Features at a glance** table in
[`docs/xaiscawa-overview.md`](docs/xaiscawa-overview.md), and the
[Configurable features](#configurable-features) table below for the advantages and
external dependencies of each.

Developed and maintained by the **development team of Sebyone S.r.l.** —
<developers@sebyone.it>. Released under the **Mozilla Public License 2.0** (see
[License](#license)).

---

## Configurable features

Every capability below is **optional and injected** (nothing is a mandatory runtime
dependency); the core is standard-library only. Each row lists what you gain and the
external dependency the feature introduces — and links to the **setup paragraph** that
documents how to configure the feature and the environment/services it needs.

| Feature | Advantage | External dependency | How to configure |
|---|---|---|---|
| **Native fetcher (default)** | Works stand-alone over HTTP/HTTPS with an SSRF guard (IP-pin vs. DNS rebinding, per-redirect re-check); no setup | none (stdlib) | [The bundled fetcher & security](#the-bundled-fetcher--security) |
| **JavaScript rendering** (`render-on-miss`) | Reads SPA/CSR pages a plain fetch cannot; renders **only on a miss**, so server pages stay fast | `playwright` (+ `playwright install chromium`) · `render` extra | [The `render` extra](docs/xaiscawa-setup.md#the-render-extra-javascript-rendering) |
| **Structured data** (`structured`) | Reads JSON-LD / microdata / Open Graph into first-class fields (events, products, articles) instead of prose | none for JSON-LD + Open Graph (stdlib); `extruct` for the rest · `structured` extra | [The `structured` extra](docs/xaiscawa-setup.md#the-structured-extra-json-ld--microdata--open-graph) |
| **Navigation memory (RAG)** | Reuses past navigation notes/recipes across runs; fewer LLM steps | `xaiurag` (default) or `xairag` · `rag` / `rag-xairag` extra | [The `rag` extra](docs/xaiscawa-setup.md#the-rag-extra) |
| **Content-policy validator** | Enforces GDPR/security/ethics: redacts personal data, drops secrets, or blocks non-compliant pages **before** they are cached or seen by the model | none for the bundled regex gate; the example DLP adapter uses your HTTP policy **service** (optional `dlp` extra adds `httpx`) | [Content validator](docs/xaiscawa-setup.md#configuring-the-content-validator) |
| **Incremental harvesting** (snippets) | Compiles navigation knowledge into fast access *snippets*, run on a schedule with **no LLM at run time** | none to compile/store; an **executor** (sandbox) to run — optional external sandbox for untrusted code | [Sandbox & setup](docs/xaiscawa-sandbox.md) |
| **Snippet execution — in-process** | Runs trusted snippets with AST/builtins restrictions and caps | none (stdlib) — *not a security boundary* | [Sandbox §3](docs/xaiscawa-sandbox.md) |
| **Snippet execution — subprocess** | Hard CPU/memory/time limits for snippet runs (POSIX rlimits) | none (stdlib, POSIX only) | [Sandbox §5.1](docs/xaiscawa-sandbox.md) |
| **Multi-language content** | Resolves and carries each run's content language; ready for per-language data | none (stdlib) | [Content languages](docs/xaiscawa-overview.md#content-languages-multi-language-default-only-for-now) |

> **On the content validator and data compliance.** The validator is the hook through
> which you make xaiscawa enforce your **data policy** — legal (GDPR and equivalents:
> minimise and redact personal data before it reaches a model, a cache or a log),
> **security** (strip credentials/secrets), and **ethical/moral** (refuse disallowed
> content). It is a *dependency-injection seam*: xaiscawa ships the interface and a
> regex reference gate, and you plug in whatever policy engine, DLP service or
> classifier your compliance regime requires. It is applied at extraction — the last
> point before content leaves xaiscawa — so a redaction or block affects the «vus» the
> model sees, the on-disk cache and the navigation log alike, and it **fails closed**
> (a validator that errors blocks the page). It is a control point, not a certification:
> the regex default catches common patterns, not everything. See
> [the setup paragraph](docs/xaiscawa-setup.md#configuring-the-content-validator).

---

## Documentation

| Document | Contents |
|---|---|
| **This README** | Overview, quick start, configurability, the "vus" format, the fetcher, install |
| [`docs/xaiscawa-overview.md`](docs/xaiscawa-overview.md) | Presentation, architecture, the navigation loop |
| [`docs/xaiscawa-refs.md`](docs/xaiscawa-refs.md) | **API reference** — `Navigatore`, `Browser`, config, types, memory |
| [`docs/xaiscawa-setup.md`](docs/xaiscawa-setup.md) | **Install, packaging & release** — extras, building, CI, publishing to PyPI |
| [`docs/xaiscawa-sandbox.md`](docs/xaiscawa-sandbox.md) | **Sandbox** — executing model-authored access snippets: the execution model, the threat model, the in-process executor and external sandboxes |
| [`docs/vus-protocol-draft.md`](docs/vus-protocol-draft.md) | **Internet-Draft** — VUS (Virtual User Service): the machine-to-machine protocol that exposes only admissible, self-described actions |

### Table of contents

- [Configurable features](#configurable-features)
- [How to use it](#how-to-use-it)
  - [Goals: a virtual perimeter](#goals-a-virtual-perimeter)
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

### Goals: a virtual perimeter

The **goal** is a free, natural-language brief. It frames a **virtual perimeter** —
the region of the web a run may roam and must stay relevant to — in one of two ways
(they compose). Builders live in `xaiscawa.obiettivo` (`libero`, `per_eventi`,
`per_scheda`, `per_campi`); you may also pass any string.

```python
from xaiscawa.obiettivo import libero, per_campi

# 1) Perimeter by DOMAIN(S): the brief says what; the start point(s) + blacklist say where.
goal = libero("compila le card «evento.card» navigando sul web per recuperare "
              "le informazioni necessarie")
ris = nav.naviga(goal, "https://comune.example/eventi", timeout=30)        # domain = perimeter

# 2) Perimeter by CARD PROTOTYPE(S), optionally narrowed by a field value
#    (<cardfieldkey> = <keyfiltervalue>):
campi = "titolo:\ndata:\nluogo:\ndescrizione:"                             # evento.card's fields
goal = per_campi("naviga i portali tematici per compilare «evento.card» e «luogo.card»",
                 campi, place="Lecce")                                     # comune = Lecce
schede = nav.schede(goal, "https://portale-eventi.example/", timeout=30)   # the filled cards
```

Both are **free** goals: #1 is scoped by the **domain** perimeter, #2 by the
**card-prototype** perimeter (plus any field-value filters). The builders are **optional
helpers** — a goal is just text; xaiscawa stays **agnostic** and owns no card schema. The
host app owns the card prototypes and composes the fields; missing fields are left
**empty, never invented**. `per_set_schede` / `per_scoperta_fonti` cover the combined
*card-set × domains* case and its reverse (discover useful domains for the cards). See
[The goal (objective)](docs/xaiscawa-overview.md#the-goal-objective-the-components-purpose)
for details, and [`tools/examples/`](tools/examples/) for two complete, runnable setups.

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
- **identity**: `profilo` ("firefox"), `user_agent` (""), `lingua` ("it-IT,…" —
  the HTTP Accept-Language header);
- **content language** (multi-language, default-only for now): `lingua_predefinita`
  (**"it"**), `lingue_supportate` (**("it",)**) — the language of the *navigated
  content* (ISO 639-1), distinct from the HTTP `lingua`. xaiscawa is designed for
  several content/source languages (sources tagged per language via `Entry.lingua`
  in `scawa_entries.json`), but navigates only the default for now;
  `config.risolvi_lingua(code)` resolves a request, falling back to the default;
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

- The engine is chosen by `rag_provider`: **`xaiurag`** (C++ embedded store, on
  PyPI — [`pip install xaiurag`](https://pypi.org/project/xaiurag/),
  [repo](https://github.com/sebyone/xaiurag)) or **`xairag`** (the standard
  Python RAG, Qdrant / PostgreSQL — [repo](https://github.com/sebyone/xairag)).
  Both expose the **same interface** (OpenAI Vector Stores) and are
  **interchangeable** — switch provider without changing navigation code. Both
  are **optional imports**: without the chosen provider the memory is inert.
- The **embedder** (and optional **reranker**) is either **injected** by the app,
  or **auto-built from config** by xaiscawa's bundled stdlib HTTP clients
  (`EmbedderNativo` / `RerankerNativo`) from `ConfigRagScawa.emb_*` / `rerank_*`.
- It is active by default (`rag_attivo`); `ricorda` is idempotent per key
  (updates, never duplicates). The `Navigatore` builds it from `embedder=` and
  exposes it as `.memoria`.

`ConfigRagScawa` fields: `attivo`, `provider` (`xaiurag`|`xairag`), `db_path`
(xaiurag's store file), `collezione` ("scawa_navigazione"), `dimensione` (1024),
`k` (4), and the connector keys `emb_url`/`emb_modello`/`emb_api_key`,
`rerank_url`/`rerank_modello`/`rerank_api_key`. xairag's storage backend (Qdrant /
PostgreSQL) is configured on xairag's own side, not here. Install the memory's
optional deps with `pip install ".[rag]"` (xaiurag) or `pip install
".[rag-xairag]"` (xairag).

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
pip install ".[rag]"          # + the default RAG provider (xaiurag, C++ embedded, on PyPI)
pip install ".[rag-xairag]"   # or the Python RAG provider (xairag)
pip install ".[render]"       # + render-on-miss JS rendering (Playwright; then: playwright install chromium)
pip install ".[dlp]"          # + httpx for the example HTTP DLP content validator
pip install ".[structured]"   # + extruct for full JSON-LD / microdata / Open Graph extraction
pip install ".[all]"          # + xaiurag + Playwright + httpx + extruct (not the alternative rag-xairag)
```

The optional navigation memory has **two interchangeable providers with the same
interface**: **`xaiurag`** (C++ embedded, [on PyPI](https://pypi.org/project/xaiurag/))
and **`xairag`** (the standard Python version). Pick one with `rag_provider`; see
[`docs/xaiscawa-setup.md`](docs/xaiscawa-setup.md) for details.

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
