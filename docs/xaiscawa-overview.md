# xaiscawa — overview

> **Version 0.1.0** · Python ≥ 3.10 · MPL-2.0

`xaiscawa` is a **textual virtual browser** for **LLM-driven web navigation**, and a
reference realization of a **Virtual User Service** (**VUS**): a machine-to-machine
surface through which an automated client acts in a human user's place, but only
through the bounded, self-describing actions a system exposes for automation (see
the [VUS protocol draft](vus-protocol-draft.md)). It opens a page and returns a
**textual representation** of it — the «vus» **rendering**: readable content,
**numbered navigable links** `[n]`, **resources** `{id}` and **forms** `((n))` —,
stripping out JavaScript, styles and technical elements. The links and forms are the
*admissible actions* the Virtual User may take (`vai n`, `invia n`); what is
stripped is, by design, not exposed. It is built for an **LLM agent with no visual
browser**: it reads the text and decides where to go, until it reaches the target
page, whose rendered HTML it returns.

It is the Python reconstruction of the core of **scawa** (the original Node/TypeScript
project in `web-crmpro/extra/scawa`, a standalone project **left untouched** here).

## Features at a glance

| Feature | What it does | Default | Where |
|---|---|---|---|
| **«vus» rendering** | HTML → readable text + numbered links `[n]`, resources `{id}`, forms `((n))`; JS/styles stripped | always on | `estrattore.py`, `metatesto.py` |
| **LLM-driven navigation** | drives a run (`vai n` / `invia n` / `estrai` / `indietro` / `stop`) to the target page, returns its HTML | needs an injected LLM client | `navigatore.py` ([The run](#the-run)) |
| **Pure via dependency injection** | imports no host app, no model SDK; LLM client, fetcher and config are injected | — | ([Pure, via DI](#pure-via-dependency-injection)) |
| **Native fetcher** | bundled stdlib fetcher with a basic SSRF guard; replaceable (e.g. crawl4ai for JS) | used if no `fetch` injected | `fetcher.py` ([The fetcher](#the-fetcher-native-by-default-crawl4ai-by-injection)) |
| **JavaScript rendering** | render-on-miss adapter (Playwright): renders SPA/CSR pages only when the cheap fetch is empty | optional `render` extra, off unless injected | `extra/render/` |
| **Structured data** | reads JSON-LD / microdata / Open Graph into `PaginaEstratta.dati_strutturati` | optional `structured` extra; stdlib for JSON-LD + Open Graph, `extruct` for the rest | `extra/structured/` |
| **Content-policy validator** | injected gate that redacts personal data / drops secrets / blocks non-compliant pages (GDPR, security, ethics) before caching or rendering | optional, inert unless injected; **fails closed** | `validatore.py` ([setup](xaiscawa-setup.md#configuring-the-content-validator)) |
| **Multi-source navigation** | opens several starting points, in parallel, collecting deduplicated target pages | sequential (`max_thread=1`) | `Navigatore.naviga_multi` |
| **Sources & domain filter** | hand-curated starting points (`Entry`) + a blacklist (the only domain filter) | blacklist only, no whitelist | `fonti.py` |
| **Per-domain context notes** | prose notes + reusable query recipes learned per site, re-read on later runs | written with `thinking` on | `contesti.py` |
| **Navigation RAG memory** | semantic memory of notes, retrieved across domains; two interchangeable providers | optional, inert without a provider | `rag.py` ([RAG memory](#the-navigation-rag-memory)) |
| **Navigation registry** | one JSON per run with the weighted steps (0–10), for inspection/reuse | on (`registro`) | `registro.py` |
| **Page cache** | on-disk cache of extracted views (TTL + size cap) | on (`cache_abilitata`) | `cache.py` |
| **Content languages** | resolves a run's content language from the source, carries it through; multi-language design | default-only for now (`"it"`) | ([Content languages](#content-languages-multi-language-default-only-for-now)) |
| **Incremental harvesting** | compile navigation knowledge into access snippets, run them in a sandbox on a schedule, grow data cards/lists | **off** (`raccolta.attiva=False`) | `raccolta.py` ([sandbox](xaiscawa-sandbox.md)) |

Everything below the «vus» rendering and the navigation loop is **additive and
optional**: with the memory, the registry, the languages beyond the default and the
harvesting layer all left at their defaults, xaiscawa is a stdlib-only textual
browser that an LLM drives.

## Pure, via dependency injection

`xaiscawa` **imports nothing from the host application** — neither its
configuration nor its network layer. It receives everything by injection:

| what | how | default |
|---|---|---|
| **LLM client** | `.testo(messaggi, schema=, pensiero=, timeout=) -> str` (`ClientLLM` Protocol) | none → `disponibile()` is `False` |
| **HTML fetcher** | `fetch(url, timeout, dati=None) -> (stato, html) \| None` (`Fetch` type) | the **built-in native fetcher** (stdlib + basic SSRF) |
| **configuration** | a `ConfigScawa` | the legacy defaults, or `config_attiva()` |

The **usage logic stays in the application**: it is the application that builds the
adapters (the real LLM client, a fetcher with JS rendering, the config from file)
and orchestrates the run. Typically the app writes a small **adapter** that wraps
its LLM client and its fetcher in the expected signatures, and reads the
`ConfigScawa` from the `ACTOR_SCAWA_*` keys of its own configuration file.

## The run

`Navigatore.naviga(obiettivo, url, timeout)` starts from a URL (or picks a starting
point among the known **Fonti**), opens the page, reduces it to «vus», passes it to
the LLM client together with the objective, and follows the LLM's decisions
(go/fill/submit) until it reaches the target page. It returns a `Risultato` (`url`,
`stato`, `html`, `actor`, `extra`), with `extra.schede` (all the target pages found,
weighted), `extra.passi` and `extra.peso`. `naviga_multi(obiettivo, partenze)` runs
multiple starting points and returns the collected cards **directly** as a
`list[{url, stato, html, peso}]` (not a `Risultato`), deduplicated by URL.

## The goal (objective): the component's purpose

What scawa is *for* is captured in the **goal** (`obiettivo`): a **free,
natural-language brief** that the LLM reads at every step to decide which link `[n]` to
follow, which form `((n))` to submit, and when it has reached a target page. A goal
always frames a **virtual perimeter** — the bounded region of the web a run may roam and
must stay relevant to. The component's finality is exactly this: **harvest the data a
caller needs from within a perimeter it controls**, exposing only the admissible actions
of each page.

xaiscawa stays **agnostic**: a goal is just a string, you pass any text to
`naviga`/`schede`/`naviga_multi`, and the package **owns no card schema**. The builders
in `xaiscawa/obiettivo.py` are **optional helpers** — deterministic, no LLM cost — that
compose a consistent brief from data the host app already holds; the caller may use them,
replace them with a hand-written string, or copy and adapt them.

| Builder (optional) | For |
|---|---|
| `libero(richiesta)` | a free search — the request becomes the brief, no assumed place or type |
| `per_eventi` / `per_scheda` / `per_campi(…)` | a single detail page (optionally extracting fields) |
| `per_set_schede(prototipi, domini=…)` | **fill every card** fillable from a **set of card prototypes**, within a **domain** perimeter |
| `per_scoperta_fonti(prototipi, semi=…)` | the **reverse**: **discover the domains** useful to obtain the cards' data |

Two perimeters compose. Both yield *free* goals; the host app owns the card prototypes
(any `dict` shape — the helpers read a few keys best-effort) and xaiscawa only receives
the resulting text.

**1 — Perimeter by domain(s).** The brief says *what* to collect; the **start point(s)**
and the blacklist bound *where*. `naviga` starts from a URL (and `naviga_multi` from
several), and the LLM may only follow links whose domain is admitted (`Fonti.ammesso` —
the blacklist is the only domain filter).

> *"Compila le card `evento.card` navigando sul web per recuperare le informazioni
> necessarie."*

```python
from xaiscawa.obiettivo import libero
goal = libero("compila le card «evento.card» navigando sul web per recuperare "
              "le informazioni necessarie")
ris = nav.naviga(goal, "https://comune.example/eventi", timeout=30)   # Risultato (domain = perimeter)
# several start points as the perimeter (naviga_multi returns a list of cards):
# cards = nav.naviga_multi(goal, ["https://comune.example/eventi",
#                                 "https://proloco.example/agenda"])
```

**2 — Perimeter by card prototype(s), with field filters.** The brief is framed by one
or more **card prototypes** `<cardprototypefile>` — the shape of a result — and
optionally by **characteristic values** for one or more card fields
(`<cardfieldkey>` = `<keyfiltervalue>`), which narrow the perimeter.

> *"Naviga i portali tematici per compilare `evento.card` e `luogo.card` per il
> `comune` a `Lecce`."*

```python
from xaiscawa.obiettivo import per_campi
campi = "titolo:\ndata:\nluogo:\ndescrizione:"          # the card prototype's fields
goal = per_campi(
    "compila le schede «evento.card» e «luogo.card» navigando i portali tematici",
    campi,
    place="Lecce",                                       # <cardfieldkey>=comune → <keyfiltervalue>=Lecce
)
schede = nav.schede(goal, "https://portale-eventi.example/", timeout=30)   # the filled cards
```

### The two perimeters, combined (card-set × domains) — and its reverse

**Card-set over a domain perimeter.** Ask to fill **all** the cards that can be filled
from the **whole set** of available card definitions, staying inside a set of domains —
"compila tutte le schede compilabili rispetto al set delle definizioni card disponibili
per un perimetro di domini". `per_set_schede` takes the prototype **set** and names the
domain perimeter; the run harvests as many valid detail pages as it can (collected in
`Risultato.extra['schede']`).

```python
from xaiscawa.obiettivo import per_set_schede
prototipi = [                                            # the host app's card definitions
    {"nome": "evento.card", "campi": ["titolo", "data", "luogo"],
     "chiave": "titolo", "filtri": {"comune": "Lecce"}}, # <cardfieldkey>=<keyfiltervalue>
    {"nome": "luogo.card",  "campi": ["indirizzo", "telefono"]},
]
goal = per_set_schede(prototipi, domini=["comune.example", "proloco.example"])
cards = nav.naviga_multi(goal, ["https://comune.example/eventi",   # list of card pages
                                "https://proloco.example/agenda"])  # [{url, stato, html, peso}]
```

**Reverse — discover domains useful for the cards.** Given the same card definitions,
find *where* to look — "viceversa, individua domini di navigazione utili per ottenere i
dati previsti dalle card". `per_scoperta_fonti` steers the LLM toward listing/aggregator
pages and reports useful entry URLs/domains, which the host app can register as `Entry`
sources (via `aggiungi_entry`) for a later `per_set_schede` run — closing the loop
without any new engine.

```python
from xaiscawa.obiettivo import per_scoperta_fonti
goal = per_scoperta_fonti(prototipi, place="Lecce",
                          semi=["https://search.example/?q=eventi+e+luoghi+Lecce"])
fonti_utili = nav.naviga(goal, "https://search.example/?q=eventi+e+luoghi+Lecce",
                         timeout=30)                     # entry pages to seed the next run
```

Across every form, fields a detail page does not report are **left empty, never
invented**; a page is a valid result if it carries at least its card's key field.

## The fetcher: native by default, crawl4ai by injection

The **built-in fetcher** (`fetcher.py`) uses the standard library only: basic SSRF
protection (http/https only, rejection of private/loopback IPs at every redirect,
connection to the already-verified IP to guard against DNS rebinding, byte and time
caps). It is not as robust as a production fetcher: **no JavaScript rendering**,
robots.txt or retry. It is fine for static pages; not for sites that build their
content via JS.

For JS rendering and a more robust network stack, the host app **injects** its own
`fetch`. In the case of `aiscr`, the adapter (`fasi/actor/scawa_adattatore.py`)
injects `aicommons.rete.scarica_html`, which puts **crawl4ai in front of GETs** to
render pages (a headless browser that runs the JavaScript), with **Scrapling/urllib**
and full SSRF as the fallback path. This way scawa navigates even the event boards
and calendars that would show nothing without JS, while the package stays pure —
xaiscawa knows nothing of crawl4ai, it only receives the `fetch(url, timeout, dati)`
signature.

The DOM, however rendered, is then read with `html.parser` (stdlib): xaiscawa has no
dependencies of its own beyond the standard library (the optional ones — crawl4ai on
the app side, the RAG — stay outside the core).

## The navigation RAG memory

Beyond the run, scawa keeps a **semantic memory of its own** (`rag.py`): what a
navigation learns about a domain — notes, query recipes, the objectives that led to a
target page — is **indexed** (one *file* per note) and **retrieved** (`search`) when a
similar objective comes up again, so later runs start better informed (starting
points that already paid off are offered again). It is **navigation-specific**
knowledge, distinct from the content of the target pages (which stays with the app).

The memory wraps a RAG engine exposing the **OpenAI Vector Stores** API
(`create_store`/`add_file`/`search`), chosen via `ConfigScawa.rag_provider`:

- **`xaiurag`** — the **C++ embedded** vector store (a separate repo,
  https://github.com/sebyone/xaiurag; the default), persisting to a single store
  file (`rag_db_path`), no server to start;
- **`xairag`** — the Python RAG (a separate repo,
  https://github.com/sebyone/xairag), same interface. Its persistence (**Qdrant**
  server or embedded, or **PostgreSQL**) is configured on xairag's own side, not
  in xaiscawa.

**Pure and optional.** The **embedder** is injected like the LLM client and the
fetcher (xaiscawa does not import the app's model layer). If the chosen provider is
not installed or the embedder is missing, the memory is **inert** (`disponibile()` is
`False`) and navigation stays basic, with no errors. Active by default (`rag_attivo`);
persistence is `rag_db_path` (xaiurag's store file), and `rag_collezione` /
`rag_dimensione` are shared. xairag's storage backend (Qdrant / PostgreSQL) is
configured on xairag's own side, not here. A
**"no deletions"** policy: documents are indexed and searched, never removed if they
belong to others (consistent with the registry and the contexts); `ricorda` is
**idempotent by key** (revisiting the same domain updates its note, it does not
accumulate notes).

> **The two providers do not behave the same, and `rag.py` levels them out.** `xairag`
> *upserts* both the store (by name) and the file (by filename); `xaiurag` does
> **not** — every `create_store`/`add_file` creates a new entity. Because the
> `MemoriaRag` is built on every `Navigatore` (so, effectively, on every request),
> on xaiurag this would accumulate empty stores and duplicate documents, and the
> writes and reads of different runs would land on distinct stores: the memory would
> "forget". That is why `rag.py` **reuses the existing store** by name
> (`_store_xaiurag`) and **emulates the file upsert** by deleting the same-named file
> before rewriting it (`_elimina_per_filename`). Result: the same idempotent behavior
> on both providers.

Alongside the RAG, scawa keeps context notes **per domain** (`contesti.py`, one file
per domain): navigation notes rougher than the semantic memory, read when a page of
the same site is opened.

**When the `Navigatore` uses the memory.** The RAG memory **sits alongside** the
per-file context, at the same two moments: on a successful navigation
(`_salva_contesto`), the note the model writes about the domain is **indexed** in the
memory too (in addition to the domain's file), with key **`contesto|<dominio>`** —
**per domain**, not per objective: the note is "how to navigate this site" and does
not depend on the single request, so re-navigating it updates the single document. At
the start of a run (`_con_contesto` → `_appunti_simili`), the notes semantically
closest to the objective are **retrieved** and enrich the prompt — **even from
domains other** than the starting one (the starting domain is excluded from RAG
retrieval because the per-file context already carries its notes, without duplicating
them). When the memory is inert, both steps are no-ops: only the per-file context
remains.

> The key is the *filename* in the store: it must be kept **short**. It once
> contained the whole objective — the extraction prompt, thousands of characters —
> and on top of that it created a different document on every request to the same
> site; `contesto|<dominio>` makes it short, readable and stable.

## Content languages (multi-language, default-only for now)

`xaiscawa` is **designed to navigate content and web sources in several languages**.
Two config fields hold this, separate from the HTTP `lingua` (Accept-Language)
header:

- **`lingua_predefinita`** (default **`"it"`**, ISO 639-1) — the content language a
  run uses when none is requested, and the one a source without its own `lingua`
  inherits;
- **`lingue_supportate`** (default **`("it",)`**) — the languages the deployment
  declares it can work with.

Sources are tagged per language: each starting point in `scawa_entries.json` may
carry a `lingua` code (see `Entry.lingua` / `Entry.lingua_di`). `config.risolvi_lingua(code)`
resolves a requested language to a supported one, **falling back to the default**.

**Threaded through the run.** Each `Navigatore` run resolves its content language
once the starting point is fixed — from the covering entry's `lingua`
(`Fonti.lingua_per`), else the default — and publishes it on a per-thread
ContextVar readable with `lingua_attiva()` (mirroring the goal). It is also carried
back in `Risultato.extra["lingua"]`, and attached to each memory note's metadata
(`lingua`). So any prompt builder or retrieval step can branch on the active
language; today it resolves to the default, but the value flows everywhere a
per-language behaviour would attach.

For now the system operates on the **default language only**: as long as
`lingue_supportate` holds just the default, every request resolves to it, without
error. Activating another language (adding it to `lingue_supportate`, and the
per-language navigation prompts) is future work; the data model, the resolution and
the threading are already in place. A sample tagged sources file:
[`tools/scawa_entries.esempio.json`](../tools/scawa_entries.esempio.json).

## Boundaries

`xaiscawa` does: HTML→model→«vus» extraction, the navigation session, the LLM-driven
run, domain filtering (blacklist only), caching, the registry, the per-domain context
notes and the **navigation RAG memory** (on xairag/xaiurag, optional and via DI). It
does **not**: build the clients (the LLM client and embedder are injected by the app),
do the **fetching** with JS rendering (the crawl4ai `fetch` is injected by the app),
decide what to do with the target pages found, nor publish them or apply a content
policy to them — that stays with the application. Whoever changes navigation extends
**this** package or their own adapter.

## References

- [`xaiscawa-refs.md`](xaiscawa-refs.md) — reference guide (API, config, «vus»).
- [`vus-protocol-draft.md`](vus-protocol-draft.md) — VUS (Virtual User Service):
  the generalized machine-to-machine protocol this package realizes.
- [`xaiscawa-sandbox.md`](xaiscawa-sandbox.md) — the snippet sandbox: executing
  model-authored access code, the threat model, and external sandboxes.
- [`../README.md`](../README.md) — overview and details.

> **Naming.** The canonical API uses Italian identifiers (`Navigatore`, `estrai`,
> `rendi`, …), which the Pertineo agents call by exact name. The generalized
> **English** surface — the Virtual User Service face — is in
> [`xaiscawa.vus`](../xaiscawa/vus.py) (`Navigator`, `extract`, `render`, …): the
> same objects, English names, both spellings supported.
