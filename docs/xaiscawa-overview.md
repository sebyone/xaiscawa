# xaiscawa — overview

`xaiscawa` is a **textual virtual browser** for **LLM-driven web navigation**. It
opens a page and returns a **textual representation** of it — the «vus»
metalanguage: readable content, **numbered navigable links** `[n]`, **resources**
`{id}` and **forms** `((n))` —, stripping out JavaScript, styles and technical
elements. It is designed for an **LLM agent with no visual browser**: it receives
the text and decides where to go (`vai n`, `invia n`), until it reaches the target
page, whose rendered HTML it returns.

It is the Python reconstruction of the core of **scawa** (the original Node/TypeScript
project in `web-crmpro/extra/scawa`, a standalone project **left untouched** here).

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
multiple starting points.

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

- **`xairag`** — the Python RAG (a separate repo,
  https://github.com/sebyone/xairag), with persistence on **Qdrant** (server or
  **embedded on disk**, the default: no server to start) or **PostgreSQL +
  pgvector**;
- **`xaiurag`** — the **C++ embedded** twin (a separate repo,
  https://github.com/sebyone/xaiurag), same interface.

**Pure and optional.** The **embedder** is injected like the LLM client and the
fetcher (xaiscawa does not import the app's model layer). If the chosen provider is
not installed or the embedder is missing, the memory is **inert** (`disponibile()` is
`False`) and navigation stays basic, with no errors. Active by default (`rag_attivo`);
backend and persistence are configurable (`rag_backend`,
`rag_qdrant_path`/`rag_qdrant_url`, `rag_collezione`, `rag_dimensione`). A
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
- [`../README.md`](../README.md) — overview and details.
