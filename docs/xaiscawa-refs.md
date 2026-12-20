# xaiscawa — reference guide

Usage reference for the `xaiscawa` package. For the big picture see
[`xaiscawa-overview.md`](xaiscawa-overview.md) and the [`../README.md`](../README.md).

## Import

```python
from xaiscawa import (
    Navigatore, Risultato,                       # the LLM-driven loop
    ConfigScawa, imposta_config, config_attiva,  # configuration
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

## ConfigScawa

`ConfigScawa()` by hand, or `ConfigScawa.da_env()` (keys `ASCR_ACTOR_SCAWA_*`,
without the prefix in the fields), or `config_attiva()` / `imposta_config(cfg)` for
the process config. The fields mirror the legacy keys with the same defaults:

| group | fields (default) |
|---|---|
| **run** (permissive) | `max_passi` (8), `max_risultati` (3), `tempo_massimo` (0=no cap), `thinking` (False), `timeout` (45) |
| **parallelism** | `max_thread` (1): starting points opened together by `naviga_multi` (1=sequential, `<=0`=automatic) |
| **browser** | `delay_min` (1), `delay_max` (3), `max_caratteri_blocco` (2000), `max_link` (250), `max_risorse` (100) |
| **identity** | `profilo` ("firefox"), `user_agent` (""), `lingua` ("it-IT,…") |
| **cache** | `cache_abilitata` (True), `cache_cartella` (""), `cache_ttl_min` (1440), `cache_max_voci` (500) |
| **registry** | `registro` (True), `registro_max` (**0** = no deletions) |
| **sources** | `fonti_cartella`, `entries_file`, `blacklist_file` (the only domain filter) |
| **contexts** | `contesti_max` (**0** = no deletions) |
| **rag** (semantic memory) | `rag_attivo` (**True**), `rag_provider` ("xairag"\|"xaiurag"), `rag_backend` ("qdrant", xairag), `rag_qdrant_path`/`rag_qdrant_url` (xairag), `rag_db_path` (xaiurag), `rag_collezione` ("scawa_navigazione"), `rag_dimensione` (1024), `rag_k` (4) |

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

## Registry

`Navigazione`, `Passo`, `nuova_navigazione`, `salva_navigazione`: the registry of the
steps of the run (enabled by `config.registro`). With `registro_max = 0` the history
is never pruned ("no deletions").

## Internal RAG (`MemoriaRag`)

Navigation semantic memory. It indexes (`ricorda`) what a navigation learns — notes,
recipes, objectives that led to a target page — and retrieves it (`cerca`) for similar
objectives. The RAG engine is chosen via **`rag_provider`**: `xairag` (the Python RAG,
a separate repo — https://github.com/sebyone/xairag — Qdrant/Postgres) or `xaiurag`
(the C++ embedded twin, a separate repo — https://github.com/sebyone/xaiurag). The two
share the **OpenAI Vector Stores** interface (`create_store`/`add_file`/`search`), so
after construction the code is the same: only the client construction differs
(`ConfigRag` for xairag, a `db_path` for xaiurag) and, for xaiurag, a small embedder
adapter (which also wants `.dimension()`/`.model()`). **Optional and via DI**: it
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
