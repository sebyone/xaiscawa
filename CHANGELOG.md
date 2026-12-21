# Changelog

All notable changes to **xaiscawa** are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Packaging
- **PyPI metadata completed.** Added classifiers for the MPL-2.0 license, Python
  3.10–3.13, OS-independence and `Typing :: Typed`; shipped a PEP 561 `py.typed`
  marker (in wheel and sdist) so consumers can type-check against xaiscawa's hints.
- **New `all` convenience extra** = the default RAG provider (`xaiurag`) + `render`
  (Playwright) + `dlp` (httpx); it excludes the alternative `rag-xairag` provider.
- **Build verified in clean containers** (`python:3.10–3.13-slim`): the `py3-none-any`
  wheel installs with **zero** runtime deps and imports on every version; the full
  test suite passes from the sdist on Linux (where the POSIX `EsecutoreSottoprocesso`
  rlimit tests run, not just skip); and `[all]`/`[dlp]` resolve. Procedure documented
  in `docs/xaiscawa-setup.md`.
- **CI container jobs** in `.github/workflows/ci.yml`: `containers` (install the built
  wheel in `python:3.10–3.13-slim`, assert zero runtime deps + smoke test),
  `container-tests` (full suite from the sdist on Linux — runs the subprocess sandbox
  tests), and `container-extras` (`[all]`/`[dlp]` resolve). They reuse the `build`
  job's `dist` artifact (no rebuild).

### Changed
- **Local extra adapters reorganized under `xaiscawa/extra/<name>/`**, one sub-package
  per `pyproject.toml` extra: `extra/render/` (was `render_playwright.py`),
  `extra/dlp/` (was `validatore_dlp.py`), `extra/structured/` (new). They re-export
  from the top-level `xaiscawa` package, so `from xaiscawa import FetchRenderOnMiss` /
  `ValidatoreDLPHttp` / `EstrattoreStrutturato` are unchanged and the English `vus`
  surface is unchanged. **Breaking only for direct sub-module imports**: use
  `xaiscawa.extra.render` / `xaiscawa.extra.dlp` instead of the old
  `xaiscawa.render_playwright` / `xaiscawa.validatore_dlp` paths.

### Added
- **Card-set goal builders (`per_set_schede`, `per_scoperta_fonti`).** Two optional
  helpers in `xaiscawa/obiettivo.py` for the two virtual perimeters a goal frames:
  `per_set_schede(prototipi, domini=…)` asks to **fill every card** fillable from a
  **set** of card prototypes within a **domain** perimeter; `per_scoperta_fonti(prototipi,
  semi=…)` is the **reverse** — discover the domains/listings useful to obtain the cards'
  data. Both read a card prototype as any `dict` (keys `nome`/`campi`/`chiave`/`filtri`,
  aliases accepted, all optional) — **xaiscawa stays agnostic and owns no card schema**;
  the builders are helpers the caller may use, replace with a plain string, or adapt.
  Fields are left empty, never invented. Tests in `tests/test_obiettivo.py`.
- **Worked examples under `tools/examples/`.** Two complete, self-contained setups —
  `eventi-territorio/` (domain perimeter: harvest events/venues from a known set of
  domains) and `scoperta-fonti/` (card perimeter + source discovery, feeding the first) —
  each with its own `config.json`, card prototypes (`cards/*.card.json`),
  `scawa_entries.json` / `scawa_blacklist.json`, a `data/` list file, and a README walking
  the full use case. An index README maps them to the two perimeters. Each folder also
  ships **`run.sh` / `run.ps1`** that run the example and **print every step to the
  console** — each LLM call (prompt → decision), each fetch (url → status/bytes) and the
  collected cards — via a shared stdlib-only runner (`tools/examples/_runner.py`) with a
  real OpenAI-compatible `ClientLLM` configured from `XAISCAWA_LLM_*` env vars.
- **Structured-data extractor (optional `structured` extra).** `EstrattoreStrutturato`
  (`xaiscawa/extra/structured/`, English alias `StructuredExtractor`) reads a page's
  **JSON-LD / microdata / RDFa / Open Graph** and enriches the extracted page
  (`PaginaEstratta.dati_strutturati`, a new field, empty in the core). It works on the
  **standard library** (reads JSON-LD + Open Graph with `html.parser` + `json`, graphs
  and lists flattened, bad blocks skipped); the `structured` extra adds `extruct` for
  the remaining syntaxes, used automatically when present. `estrai(html, url)` returns
  the items; `arricchisci(pagina, html)` returns an enriched copy. Tests in
  `tests/test_structured.py`. The `all` extra now includes `extruct`.
- **Content-policy validator hook (GDPR / security / ethics).** A new
  dependency-injection seam, `ValidatoreContenuti` (`xaiscawa/validatore.py`, English
  alias `ContentValidator`), inspects each extracted page **before** it is cached,
  logged or rendered to the «vus», and may **redact** it, pass it through, or **block**
  it (`valida(pagina) -> PaginaEstratta | None`). Wired into `Navigatore(validatore=…)`
  and `SessioneScawa(validatore=…)`; **inert by default**. A bundled reference
  `ValidatoreRegex` (English `RegexValidator`) redacts common personal data (emails,
  phones, IBAN/card-like strings) and can block on forbidden terms — a convenience
  gate, not a certified DLP/GDPR engine; for production inject a DLP/classifier
  service with the same one-method contract. The gate **fails closed** (a validator
  that raises blocks the page). Documented in
  `docs/xaiscawa-setup.md#configuring-the-content-validator` and the new
  "Configurable features" table in the README. Tests in `tests/test_validatore.py`.
- **Example DLP content validator (optional `dlp` extra).** `ValidatoreDLPHttp`
  (`xaiscawa/extra/dlp/`, English alias `HttpDLPValidator`): a production-shaped
  `ValidatoreContenuti` that delegates the policy decision to a **remote HTTP DLP /
  PII-classification service** and applies its verdict (redact the reported spans,
  allow, or block). Provider-agnostic (a small documented JSON contract — no vendor
  SDK); works on the standard library, with the optional `dlp` extra adding `httpx`
  for pooled/HTTP/2 requests (used automatically when present). Fails closed. Tests in
  `tests/test_validatore_dlp.py` (a loopback stub server; no real service or httpx
  required).
- **Render-on-miss JavaScript rendering (optional `render` extra).** New adapter
  `FetchRenderOnMiss` (`xaiscawa/extra/render/`, English alias
  `RenderOnMissFetch`): a `Fetch` callable that tries a cheap inner fetch first and
  re-fetches in headless Chromium (Playwright) **only when** the page comes back empty
  / JS-only (no blocks, links or forms), so server-rendered pages never pay the
  browser cost. Inert and falls back to the inner fetch when the extra is absent;
  re-applies the SSRF host check before launching a browser; delegates form POSTs to
  the inner fetch. Options: `renderizza_su_errore`, `attesa`, `attesa_extra_ms`, a
  custom `inner`. New extra `render = ["playwright>=1.40"]` (then
  `playwright install chromium`). Tests in `tests/test_render_playwright.py` (the
  render step is stubbed — no browser needed) plus an **opt-in** integration test
  `tests/test_render_playwright_integration.py` that renders a real JS fixture in
  headless Chromium (skipped unless Playwright + a browser are installed).
- **VUS generalized to "Virtual User Service", with an English API surface.** "VUS"
  now denotes the generalized machine-to-machine protocol — a surface that exposes
  only the *admissible*, self-described actions a system sanctions for automation —
  specified in the new Internet-Draft `docs/vus-protocol-draft.md`. The textual
  «vus» the renderer produces is reframed as one *rendering* of that surface (the
  wire token `VUS/x.y` is unchanged). A generalized **English** API is added in
  `xaiscawa/vus.py`: English aliases for every public name (`Navigator`, `extract`,
  `render`, `Config`, `Sources`, `Compiler`, …) and English method aliases
  (`naviga`→`navigate`, `apri`→`open`, …) — the **same objects**, both spellings
  supported. The canonical Italian names are unchanged (the Pertineo agents rely on
  them).
- **Content-language support (multi-language, default-only for now).** New config
  fields `lingua_predefinita` (default `"it"`) and `lingue_supportate` (default
  `("it",)`) describe the language of the *navigated content*, distinct from the
  HTTP `lingua` (Accept-Language) header. `ConfigScawa.risolvi_lingua(code)` /
  `lingua_supportata(code)` resolve a requested language to a supported one,
  falling back to the default. Starting points can be tagged per language: `Entry`
  gains an optional `lingua` (ISO 639-1) and `Entry.lingua_di(config)`;
  `aggiungi_entry`/`elenca_entries` carry it. Env keys `ACTOR_SCAWA_LINGUA_PREDEFINITA`
  and `ACTOR_SCAWA_LINGUE_SUPPORTATE` (comma-separated). A sample tagged sources
  file is added at `tools/scawa_entries.esempio.json`. The system is designed to
  navigate several content/source languages; for now it operates on the default
  language only, and every request resolves to it without error.
- **Resolved language threaded through the navigator.** Each `Navigatore` run now
  resolves its content language from the chosen starting entry (`Fonti.lingua_per`,
  `Fonti.entry_per`), falling back to the default, and publishes it on a per-thread
  ContextVar readable via `lingua_attiva()` (with `imposta_lingua()`), mirroring the
  goal. The language is returned in `Risultato.extra["lingua"]` and stored in each
  navigation note's memory metadata (`lingua`), so prompts and retrieval can branch
  on it later. No behavioural change today (it resolves to the default).
- **Incremental-harvesting layer.** New optional module `raccolta.py` and config
  sub-object `ConfigRaccoltaScawa` (**off by default**, `attiva=False`): the additive
  "snippets" model. Adds `DataCard` (a localized record with a stable idempotent key),
  `DataList` (per-source/-language cards with an incremental `fondi` merge and a
  per-host store), `Snippet` + store (`salva_snippet` / `carica_snippet` /
  `elenca_snippet`), `Compilatore` (asks the injected LLM to **produce** and store
  snippet code), and `Pianificatore` (`snippet_dovuti` / `esegui_dovuti`). Env keys
  `ACTOR_SCAWA_RACCOLTA_*`. Tests in `tests/test_raccolta.py`.
- **Snippet executor + sandbox.** `raccolta.py` now executes compiled snippets, via a
  **pluggable** `Esecutore`: `ContestoSnippet` (the ctx — the only I/O a snippet gets,
  with its fetch pinned to the source host and the per-run caps), `Esecutore`
  (interface), `EsecutoreRistretto` (bundled **in-process** reference executor: AST
  allowlist, no imports, restricted builtins, ctx-only I/O, wall-clock +
  record/size/fetch caps) and `EsecutoreSottoprocesso` (bundled **subprocess**
  executor: POSIX `resource` rlimits — CPU, address space, file size, fds, no fork —
  plus a parent-side kill deadline; the child re-runs the snippet under the same
  restrictions). The in-process executor is a hardening layer, **not a security
  boundary**; the subprocess one is a real boundary for resource exhaustion but still
  shares the host kernel. For untrusted input at scale, inject an external
  container/microVM/provider `Esecutore`. Execution is gated by the new `raccolta.esecutore_abilitato` (default
  `False`) and bounded by `sandbox_max_record` / `sandbox_max_fetch` /
  `sandbox_max_output`. `Pianificatore.esegui_dovuti()` runs due snippets through an
  injected executor (or a caller's producer); it runs no code unless given one. New
  **[`docs/xaiscawa-sandbox.md`](docs/xaiscawa-sandbox.md)** documents the execution
  model, threat model and external sandboxes; the earlier snippets proposal was folded
  into it and removed. English aliases: `SnippetContext` / `Executor` /
  `RestrictedExecutor` / `SubprocessExecutor` / `SnippetError`. Tests in
  `tests/test_raccolta.py` (the subprocess tests skip on non-POSIX).

## [0.1.0] — 2026-12-20

First standalone release. xaiscawa was extracted into its own repository from the
Pertineo agents monorepo, where it had lived as a common package, and translated
to English. It is a pure-Python, framework-free LLM-driven web navigation engine
— a textual virtual browser ("vus").

### Added
- **The "vus" virtual browser** — opens a web page and renders it as a textual
  representation: readable content, numbered navigable links `[n]`, resources
  `{id}` and forms `((n))`, stripping JavaScript, styles and technical elements.
  Built for an LLM agent with no visual browser: it reads the text and decides
  where to go (`vai n`, `invia n`).
- **`Navigatore`** — the LLM-driven navigation loop: starts from a page, follows
  links toward a goal, and returns the target page's HTML (and discovered cards).
- **Pure via dependency injection** — the host app supplies the LLM client
  (`ClientLLM`), the HTML fetcher (`Fetch`) and the configuration (`ConfigScawa`);
  xaiscawa imports no application code and no model SDK. A **native stdlib
  fetcher** (basic SSRF guard) is bundled as a replaceable default.
- **HTML → model → "vus"** pipeline: `estrattore` (HTML5 → model with
  `html.parser`), `metatesto` (model → textual metalanguage), `browser`
  (navigation session: open / go / fill / submit).
- **Sources allow-list** (`Fonti`) and **per-URL contexts** (`contesti`): managed
  at runtime via `aggiungi_entry` / `rimuovi_entry` / `elenca_entries`.
- **Goal builders** (`obiettivo`): `per_eventi`, `per_scheda`, `per_campi`,
  `libero`.
- **Optional navigation-memory RAG** (`MemoriaRag`): indexes navigation
  notes/recipes and retrieves them for similar goals, over the OpenAI Vector
  Stores API. Two interchangeable providers — **xairag** (Python) or **xaiurag**
  (C++ embedded) — are **optional**: without them the memory is inert and
  navigation still works. Embedder/reranker are injected, or auto-built from
  config (`ConfigRagScawa`) via the bundled stdlib `EmbedderNativo` /
  `RerankerNativo`.
- **Configuration** (`ConfigScawa`): by hand or from the environment
  (`da_env`, `ACTOR_SCAWA_*`), with a nested `ConfigRagScawa` for the RAG memory.
- **Documentation** (English): `docs/xaiscawa-overview.md`,
  `docs/xaiscawa-refs.md`.

### License
- Released under the **Mozilla Public License 2.0** (see `LICENSE`).

[0.1.0]: https://github.com/sebyone/xaiscawa/releases/tag/v0.1.0
