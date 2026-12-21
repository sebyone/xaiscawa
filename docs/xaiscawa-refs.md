# xaiscawa — reference guide

> **Version 0.1.0** · Python ≥ 3.10 · MPL-2.0

Usage reference for the `xaiscawa` package. For the big picture see
[`xaiscawa-overview.md`](xaiscawa-overview.md), for install & release see
[`xaiscawa-setup.md`](xaiscawa-setup.md), and the [`../README.md`](../README.md).

## Import

```python
from xaiscawa import (
    Navigatore, Risultato,                       # the LLM-driven loop
    ConfigScawa, imposta_config, config_attiva,  # configuration
    lingua_attiva, imposta_lingua,               # content language of the run
    ConfigRaccoltaScawa,                          # incremental-harvesting config
    DataCard, DataList, Snippet,                   # harvesting data model + snippet
    Compilatore, Pianificatore,                   # compile knowledge, schedule runs
    ClientLLM,                                    # Protocol to implement
    Browser, SessioneScawa,                       # low-level navigation
    estrai, rendi, PaginaEstratta,                # HTML -> model -> «vus»
    BloccoContenuto, LinkNavigabile, Risorsa,
    Entry, Fonti, profilo_attivo,                 # domain filter, known start points
    Navigazione, Passo, nuova_navigazione, salva_navigazione,
    fetcher, contesti, obiettivo,
    PROTO_ID, PROTO_VERSIONE,
)
```

### English surface (Virtual User Service)

The names above are the **canonical Italian** API (the Pertineo agents call it by
exact name). The same objects are also exported under **English** names from
`xaiscawa.vus` — "vus" being the **Virtual User Service** (see the
[VUS protocol draft](vus-protocol-draft.md)). Use whichever you prefer; both are
supported.

```python
from xaiscawa.vus import Navigator, Result, Config, Sources, extract, render
nav = Navigator(client_llm=my_client, fetch=my_fetch)
page = render(extract(html, "https://e.example/", 200))     # == rendi(estrai(...))
res = nav.navigate("events in Bologna", url, timeout=30)      # == nav.naviga(...)
```

Mapping (selected): `Navigatore`→`Navigator`, `Risultato`→`Result`,
`ConfigScawa`→`Config`, `Fonti`→`Sources`, `estrai`→`extract`, `rendi`→`render`,
`SessioneScawa`→`Session`, `MemoriaRag`→`RagMemory`, `Compilatore`→`Compiler`,
`Pianificatore`→`Scheduler`; methods too (`naviga`→`navigate`, `apri`→`open`,
`cerca`→`search`, …). See [`xaiscawa/vus.py`](../xaiscawa/vus.py) for the full list.

## Navigatore

```python
nav = Navigatore(client_llm=mio_client, *, fetch=mio_fetch, config=ConfigScawa())
nav.disponibile() -> bool                                     # is there an LLM client?
nav.naviga(obiettivo, url, timeout) -> Risultato | None       # the full loop
nav.schede(obiettivo, url, timeout) -> list[dict]             # only the cards found
nav.naviga_multi(obiettivo, partenze, *, ...) -> Risultato | None   # several start points (parallel)
```

> `naviga_multi` opens the starting points **in parallel** across `config.max_thread`
> threads (1 = sequential, the default; `<=0` = automatic from the cores). The
> starting points are independent and the collection stays deterministic (order of the
> starting points, dedup by URL, `max_schede` cap). More threads = more LLM-client
> calls in flight together: raise it only if the server can take the concurrency.

- `client_llm`: conforms to `ClientLLM` (`.testo(messaggi, schema=, pensiero=,
  timeout=) -> str`). Without it, `disponibile()` is `False`.
- `fetch`: `fetch(url, timeout, dati=None) -> (stato, html) | None`. Default: the
  built-in native fetcher (`fetcher.scarica_html`).
- `naviga(...)` returns `Risultato | None` (None = no target page).

### Risultato

`{url, stato, html, actor, extra}`. `extra` carries:
- `schede`: all the target pages found, `[{url, stato, html, peso}]`;
- `passi`: the steps of the run;
- `peso`: the weight of the main target page (`html` is the highest-weighted one).

## obiettivo (the goal, and its builders)

The **goal** is a free, natural-language string: the brief the LLM reads to choose which
link `[n]` to follow, which form `((n))` to submit, and when a page is a target. You may
pass any string to `naviga`/`schede`/`naviga_multi`. `xaiscawa/obiettivo.py` ships
deterministic builders (no LLM call) so callers share one phrasing:

The builders are **optional helpers** (a goal is just text — pass any string, or copy and
adapt them); xaiscawa stays **agnostic** and owns no card schema.

```python
from xaiscawa.obiettivo import (libero, per_eventi, per_scheda, per_campi,
                                per_set_schede, per_scoperta_fonti)

libero(richiesta) -> str                                   # free search, no assumed place/type
per_eventi(place, periodo=None, da=None, a=None) -> str    # a detail page in a municipality
per_scheda(place, soggetto, periodo=None, da=None, a=None) -> str   # one named event's page
per_campi(richiesta, campi, *, place=None, periodo=None, da=None, a=None) -> str
#   ^ find the detail page AND extract `campi` (one field per line) from it
per_set_schede(prototipi, *, domini=None, place=None, periodo=None, da=None, a=None) -> str
#   ^ fill EVERY card fillable from a SET of prototypes, within a DOMAIN perimeter
per_scoperta_fonti(prototipi, *, place=None, periodo=None, da=None, a=None, semi=None) -> str
#   ^ REVERSE: discover the domains/listings useful to obtain the cards' data
```

A **card prototype** is any `dict` the host app owns; the helpers read a few keys
best-effort (all optional, aliases accepted): `nome`/`name`, `campi`/`fields` (field
names, `{"nome","desc"}` dicts, or a pre-formatted string), `chiave`/`key` (the key
field), `filtri`/`filters` (`{<cardfieldkey>: <keyfiltervalue>}`). A dict it cannot read
just contributes less text — never an error.

A goal frames a **virtual perimeter** — the bounded region the run may roam. Two
perimeters compose, and both are *free* goals:

| Perimeter | Bounded by | Example brief |
|---|---|---|
| **by domain(s)** | the start point(s) of `naviga`/`naviga_multi` + the blacklist (`Fonti.ammesso`) | *"Compila le card `evento.card` navigando sul web per recuperare le informazioni necessarie."* |
| **by card prototype(s)** | one or more card prototypes `<cardprototypefile>`, optionally a field value `<cardfieldkey>`=`<keyfiltervalue>` | *"Naviga i portali tematici per compilare `evento.card` e `luogo.card` per il `comune` a `Lecce`."* |

```python
# domain perimeter — a free brief, scoped by where you start:
ris = nav.naviga(libero("compila le card «evento.card» navigando sul web"),
                 "https://comune.example/eventi", timeout=30)

# card-prototype perimeter — the prototype's fields + a field filter:
campi = "titolo:\ndata:\nluogo:\ndescrizione:"                      # <cardprototypefile> fields
goal  = per_campi("compila «evento.card» e «luogo.card» navigando i portali tematici",
                  campi, place="Lecce")                            # <cardfieldkey>=comune → Lecce
schede = nav.schede(goal, "https://portale-eventi.example/", timeout=30)
```

The host app owns the card prototypes and composes `campi` from its own schema — xaiscawa
stays agnostic about the shape. Fields a detail page does not report are **left empty,
never invented**; a page is a valid result if it carries at least the key field.

**The two perimeters, combined — and the reverse.** `per_set_schede` fills every card of
a **set** of prototypes within a **domain** perimeter; `per_scoperta_fonti` does the
reverse, finding the domains that would feed those cards.

```python
prototipi = [{"nome": "evento.card", "campi": ["titolo", "data", "luogo"],
              "chiave": "titolo", "filtri": {"comune": "Lecce"}},
             {"nome": "luogo.card", "campi": ["indirizzo", "telefono"]}]

# card-set × domains: fill ALL fillable cards inside the domain perimeter
goal  = per_set_schede(prototipi, domini=["comune.example", "proloco.example"])
cards = nav.naviga_multi(goal, ["https://comune.example/eventi",   # list[{url,stato,html,peso}]
                                "https://proloco.example/agenda"])

# reverse: discover the domains/listings useful for the cards' data
goal = per_scoperta_fonti(prototipi, place="Lecce",
                          semi=["https://search.example/?q=eventi+Lecce"])
fonti = nav.naviga(goal, "https://search.example/?q=eventi+Lecce", timeout=30)
```

See [`tools/examples/`](../tools/examples/) for two complete, runnable example setups
(config + card prototypes + entries + blacklist + list, each with its own README).

## ClientLLM (Protocol to implement)

```python
class ClientLLM(Protocol):
    def testo(self, messaggi, *, schema=None, pensiero=False, timeout=30) -> str: ...
```

The app passes an adapter over its real LLM client (any chat client conforming to
this signature).

## Fetch (type to provide, or the built-in fetcher)

```python
fetch(url: str, timeout: float, dati: dict | None = None) -> tuple[int, str] | None
```

The built-in fetcher `fetcher.scarica_html` uses only stdlib + basic SSRF protection
(http/https only; rejection of private/loopback IPs at every redirect; connection to
the already-verified IP to guard against DNS rebinding; byte and time caps). For JS
rendering or full SSRF protection, the app injects its own fetcher (e.g. one based on
a headless browser).

### Render-on-miss adapter (optional, `render` extra)

`extra.render.FetchRenderOnMiss` (English alias `vus.RenderOnMissFetch`; re-exported as
`xaiscawa.FetchRenderOnMiss`) is a `Fetch` adapter that tries a cheap inner fetch first
and renders in headless Chromium **only when** the page comes back empty / JS-only (no
blocks, links or forms). Inert without the `render` extra; re-applies the SSRF host
check before rendering; delegates POST to the inner fetch.
`Navigatore(fetch=FetchRenderOnMiss())`.

### Structured-data extractor (optional, `structured` extra)

`extra.structured.EstrattoreStrutturato` (English alias `vus.StructuredExtractor`;
re-exported as `xaiscawa.EstrattoreStrutturato`) reads **JSON-LD / microdata / RDFa /
Open Graph** from HTML. `estrai(html, url) -> list[dict]`; `arricchisci(pagina, html)`
returns a copy with `PaginaEstratta.dati_strutturati` set. Works on the stdlib (JSON-LD
+ Open Graph); the `structured` extra adds `extruct` for the other syntaxes. Never
raises on malformed markup.

## ValidatoreContenuti (content-policy gate, optional, inert by default)

`validatore.ValidatoreContenuti` (English alias `vus.ContentValidator`) is a Protocol:

```python
valida(pagina: PaginaEstratta) -> PaginaEstratta | None
```

Injected into `Navigatore(validatore=…)` / `SessioneScawa(validatore=…)`, it inspects
each extracted page **before** it is cached, logged or rendered, and may **redact** it
(return a modified page), **allow** it (return it), or **block** it (return `None`).
It enforces a data policy — GDPR (minimise/redact personal data), security (strip
secrets), ethics (block disallowed content). It **fails closed**: a validator that
raises blocks the page. Inert when not injected.

Two bundled implementations:

- **`ValidatoreRegex`** (English `RegexValidator`) — redacts common personal data and
  can block on forbidden terms. A reference gate, not a certified DLP engine.
- **`ValidatoreDLPHttp`** (English `HttpDLPValidator`, optional `dlp` extra) — an
  **example** gate that calls a remote HTTP DLP/policy service and applies its verdict
  (redact spans / allow / block). Provider-agnostic (small JSON contract, no vendor
  SDK); stdlib-capable, with `httpx` from the `dlp` extra used when present.

For production inject a real service. See
`docs/xaiscawa-setup.md#configuring-the-content-validator`.

## ConfigScawa

`ConfigScawa()` by hand, or `ConfigScawa.da_env()` (keys `ASCR_ACTOR_SCAWA_*`,
without the prefix in the fields), or `config_attiva()` / `imposta_config(cfg)` for
the process config. The fields mirror the legacy keys with the same defaults:

| group | fields (default) |
|---|---|
| **run** (permissive) | `max_passi` (8), `max_risultati` (3), `tempo_massimo` (0=no cap), `thinking` (False), `timeout` (45) |
| **parallelism** | `max_thread` (1): starting points opened together by `naviga_multi` (1=sequential, `<=0`=automatic) |
| **browser** | `delay_min` (1), `delay_max` (3), `max_caratteri_blocco` (2000), `max_link` (250), `max_risorse` (100) |
| **identity** | `profilo` ("firefox"), `user_agent` (""), `lingua` ("it-IT,…" — the HTTP Accept-Language header) |
| **content language** | `lingua_predefinita` (**"it"**), `lingue_supportate` (**("it",)**) — the language of the navigated content (ISO 639-1), separate from the HTTP `lingua`. Designed for several languages; default-only for now. Resolve a request with `config.risolvi_lingua(code)`. Each run resolves its language from the starting entry (`Fonti.lingua_per`), publishes it on a ContextVar (`lingua_attiva()`), and returns it in `Risultato.extra["lingua"]`. |
| **cache** | `cache_abilitata` (True), `cache_cartella` (""), `cache_ttl_min` (1440), `cache_max_voci` (500) |
| **registry** | `registro` (True), `registro_max` (**0** = no deletions) |
| **sources** | `fonti_cartella`, `entries_file`, `blacklist_file` (the only domain filter) |
| **contexts** | `contesti_max` (**0** = no deletions) |
| **rag** (semantic memory) | `rag_attivo` (**True**), `rag_provider` ("xaiurag"\|"xairag"), `rag_db_path` (xaiurag's store file), `rag_collezione` ("scawa_navigazione"), `rag_dimensione` (1024), `rag_k` (4). xairag's storage backend is configured on xairag's own side. |
| **raccolta** (harvesting, nested `ConfigRaccoltaScawa`, **OFF** by default) | `attiva` (**False**), `esecutore_abilitato` (**False**, master gate for running snippet code), `cartella` (""=under the cache), `cadenza_default` ("1d"), `max_carte_per_lista` (**0**=no cap), `sandbox_timeout` (10.0), `sandbox_max_record` (1000), `sandbox_max_fetch` (50), `sandbox_max_output` (1_000_000). Optional snippet/scheduler layer — see below and the [sandbox doc](xaiscawa-sandbox.md). |

> Empty `cache_cartella` and `fonti_cartella` fall back to defaults relative to the
> app's cwd (`scawa_cache/`, `scawa_entries/…`): in the isolated package there is no
> longer the legacy hard-wired path, so it is better to set them.

## Extraction and «vus»

```python
estrai(html) -> PaginaEstratta        # HTML5 -> model (html.parser)
rendi(pagina) -> str                   # model -> «vus» metalanguage
```

The «vus»: readable content, **numbered links** `[n]`, **resources** `{id}`,
**forms** `((n))`. `PaginaEstratta` carries `BloccoContenuto`, `LinkNavigabile`,
`Risorsa`.

## Fonti (domain filter and starting points)

`Fonti` / `Entry`: the domain blacklist and the known starting points (hand-curated,
read-only files). The blacklist is the only domain filter: navigation is allowed on
every public domain EXCEPT those on the blacklist (no whitelist; SSRF control stays
downstream, in the app's fetcher).

Each `Entry` (a line of `scawa_entries.json`) carries `url`, `descrizione` (read by
the piloting LLM), optional `tag`, an optional **`lingua`** (the source's ISO 639-1
content-language code), an optional `contesto_file`, and — for protected sites — a
`login` block (secrets, never sent to the model). `lingua` is empty by default,
meaning "the configured default language"; `entry.lingua_di(config)` resolves it
(its own code if supported, otherwise `config.lingua_predefinita`). Sources can thus
be tagged per language — xaiscawa is designed to navigate several content
languages — though only the default language is navigated for now (see
`config.lingue_supportate`). A sample file lives at
[`tools/scawa_entries.esempio.json`](../tools/scawa_entries.esempio.json).
`aggiungi_entry(url, descrizione, tag, contesto_file, lingua)` adds/updates one at
runtime; `elenca_entries()` exposes them (url, descrizione, tag, lingua,
contesto_file, protetta) without secrets.

## Registry

`Navigazione`, `Passo`, `nuova_navigazione`, `salva_navigazione`: the registry of the
steps of the run (enabled by `config.registro`). With `registro_max = 0` the history
is never pruned ("no deletions").

## Internal RAG (`MemoriaRag`)

Navigation semantic memory. It indexes (`ricorda`) what a navigation learns — notes,
recipes, objectives that led to a target page — and retrieves it (`cerca`) for similar
objectives. The RAG engine is chosen via **`rag_provider`**: `xaiurag` (the C++
embedded vector store, a separate repo — https://github.com/sebyone/xaiurag; the
default) or `xairag` (the Python RAG, a separate repo —
https://github.com/sebyone/xairag). The two share the **OpenAI Vector Stores**
interface (`create_store`/`add_file`/`search`), so after construction the code is the
same: only the client construction differs (a `db_path` for xaiurag, plus a small
embedder adapter that also wants `.dimension()`/`.model()`; the component's own
configuration for xairag — its storage backend, Qdrant/PostgreSQL, is set on xairag's
side, not here). **Optional and via DI**: it
receives an `Embedder` (injected by the app); the provider import is guarded. Without
the chosen provider, without an embedder, or with `rag_attivo=False`, it is **inert**
(`disponibile()` is False) and navigation stays basic. The `Navigatore` builds the
memory from `embedder=` and exposes it as `.memoria`.

**Idempotency, and why the providers must be leveled out.** `ricorda` is idempotent by
**key** (= filename): revisiting a domain updates its note, it does not accumulate
notes; the key is `contesto|<dominio>`, short and stable (it does not contain the
objective). But only `xairag` does a native *upsert* (of the store by name and the
file by filename); **`xaiurag` always creates a new entity**. Left as is, on xaiurag
every `Navigatore` (so ~every request) would create a new `scawa_navigazione` store and
every `ricorda` a duplicate document — writes and reads of different runs on different
stores, a memory that "forgets". `rag.py` fixes this: `_store_xaiurag` **reuses** the
existing store by name (if there is more than one, the one with the most files), and
`ricorda` **emulates the file upsert** by deleting the same-named file before rewriting
it (`_elimina_per_filename`, on xaiurag only; the other documents are left untouched).
A **"no deletions"** policy on *others'* notes: the semantic history accumulates, only
the document with the same key is replaced.

## Incremental harvesting (`raccolta`, optional, OFF by default)

The **snippets** model: turn the knowledge a navigation leaves behind into reusable
Python access *snippets*, run them on a schedule, and grow data cards/lists
incrementally — **no LLM at run time**. Purely additive and **off by default**
(`ConfigScawa.raccolta.attiva = False`): with it off, xaiscawa navigates exactly as
before. Running a snippet executes **model-authored code**, so it is gated separately
and performed by a **pluggable** executor; the bundled in-process one is a hardening
layer, **not** a security boundary. **Read [the sandbox doc](xaiscawa-sandbox.md)
before enabling execution.**

- **`DataCard`** — one localized record: flat `campi` + metadata (`fonte`, `lingua`,
  `url`, `chiave`, `visto_il`, `aggiornato_il`). `chiave` is a stable idempotent key;
  `firma_contenuto()` detects content changes.
- **`DataList(fonte, lingua=)`** — the accumulating set of cards for a source
  (optionally per language). `fondi(cards)` is the **incremental merge**: new keys are
  added, changed records refreshed (keeping their first-seen date), unchanged ones left;
  nothing is deleted unless `max_carte_per_lista` caps it (0 = no cap). One JSON file per
  host (per language) under `<raccolta>/dati/`.
- **`Snippet`** — a compiled, stored access path: the generated `codice` (a function with
  the fixed `accedi(ctx)` contract) plus metadata (`lingua`, `cadenza`, `firma`,
  `contratto`, `eseguito_il`). `valido()` checks shape/contract; `dovuto(ora)` checks the
  cadence. Store helpers: `salva_snippet` / `carica_snippet` / `elenca_snippet`
  (`<raccolta>/snippets/<host>.json`).
- **`Compilatore(client_llm)`** — asks the **injected** LLM, once per source, to
  **produce** snippet code from a `conoscenza` dict the caller assembles (context notes,
  query recipes, «vus» samples, the goal), under `SCHEMA_SNIPPET`. It **stores** the
  snippet; it does **not** run it. Inert without a client or when the layer is off.
- **`ContestoSnippet`** — the `ctx` a snippet's `accedi(ctx)` receives: the **only**
  I/O it gets (injected `fetch` pinned to the source host, bundled `estrai`, `params`,
  `cursore`, `carta` helpers). A capability boundary, enforced with the per-run caps.
- **`Esecutore`** / **`EsecutoreRistretto`** / **`EsecutoreSottoprocesso`** — the
  executor interface and two bundled executors. `EsecutoreRistretto` runs
  **in-process** (AST allowlist, no imports, restricted builtins, ctx-only I/O,
  wall-clock + record/size/fetch caps) — a hardening layer, **not a security
  boundary**. `EsecutoreSottoprocesso` runs each snippet in a **separate process**
  with POSIX `resource` rlimits (CPU, memory, file size, fds, no fork) and a kill
  deadline — a real boundary for resource exhaustion (POSIX only; it still shares the
  host kernel). Both gated by `raccolta.esecutore_abilitato`. For untrusted input at
  scale, implement `Esecutore` over a container/microVM/provider sandbox. See
  [the sandbox doc](xaiscawa-sandbox.md).
- **`Pianificatore`** — `snippet_dovuti(ora)` selects the snippets due by cadence;
  `esegui_dovuti()` is one tick: for each due snippet it obtains the records — from an
  **injected `esecutore`** (it builds the `ctx` and runs the snippet), or from a
  caller-supplied `produttore(snippet) -> records` (your own external-sandbox runner or
  a trusted extractor) — merges them into the data list, and advances the snippet's run
  time. **No code runs unless you inject an executor or a producer.** xaiscawa owns
  *what is due* and the incremental merge; the host owns *when* and *how snippets are
  isolated*.

```python
from xaiscawa import ConfigScawa, ConfigRaccoltaScawa, imposta_config
from xaiscawa import Compilatore, Pianificatore, DataCard

imposta_config(ConfigScawa(raccolta=ConfigRaccoltaScawa(attiva=True)))

# 1) compile knowledge into a stored snippet (LLM once; code is stored, not run):
comp = Compilatore(client_llm=mio_client)
comp.compila("https://events.example/",
             {"appunti": ["il cartellone è sotto /eventi"], "obiettivo": "eventi"},
             lingua="it")

# 2) a scheduled tick (host drives the clock). Either inject an executor…
from xaiscawa import EsecutoreRistretto, Fonti
cfg = ConfigScawa(raccolta=ConfigRaccoltaScawa(attiva=True, esecutore_abilitato=True))
imposta_config(cfg)
pian = Pianificatore(cfg, esecutore=EsecutoreRistretto(cfg),   # in-proc: trusted code only!
                     fetch=mio_fetch, fonti=Fonti())
pian.esegui_dovuti()                # runs due snippets, merges deltas incrementally

# …or keep execution outside xaiscawa and supply the records yourself:
def produttore(snippet):            # e.g. run the snippet in YOUR external sandbox
    return [DataCard(fonte=snippet.fonte, campi={"titolo": "…"}, chiave="…")]
Pianificatore(cfg).esegui_dovuti(produttore)
```

> **Executing a snippet runs model-authored code.** `EsecutoreRistretto` is in-process
> and **not a security boundary**; for untrusted input or production, inject an
> external-sandbox `Esecutore`. See **[the sandbox doc](xaiscawa-sandbox.md)**.

## Typical use

```python
from xaiscawa import Navigatore, ConfigScawa, imposta_config

imposta_config(ConfigScawa.da_env())          # once, at start-up
nav = Navigatore(client_llm=mio_client, fetch=mio_fetch)
ris = nav.naviga("events in Bologna", "https://city-portal/...", timeout=30)
if ris:
    principale = ris.html                      # the highest-weighted card
    schede = ris.extra.get("schede", [])       # all of them
```

## Dependencies

None beyond the standard library (see [`../requirements.in`](../requirements.in),
empty of runtime deps): the DOM is read with `html.parser`, the native fetcher uses
`urllib`/`ssl`/`socket`. The LLM/fetch clients the app injects bring their own
dependencies, not this package.
