# `xaiscawa.extra` — optional extra adapters

Everything under `xaiscawa.extra` is **optional**. Each sub-package corresponds to an
extra declared in `pyproject.toml` (`[project.optional-dependencies]`), imports its
third-party dependency **lazily**, and is **inert** (or absent) when the extra is not
installed. The pure, stdlib-only core never imports any of these at package-import time
beyond the thin re-exports in `xaiscawa/__init__.py`.

> **You rarely import from here directly.** Every public name below is re-exported from
> the top-level package (`from xaiscawa import FetchRenderOnMiss`) and from the English
> `xaiscawa.vus` surface. The `xaiscawa.extra.<name>` paths exist so the optional
> adapters live in one place; prefer the top-level import in application code.

## Layout

| Sub-package | Extra | Third-party dep | What it adds | Public name (alias) |
|---|---|---|---|---|
| `xaiscawa.extra.render` | `render` | `playwright` | Render-on-miss `Fetch` adapter: re-fetches JS/SPA pages in headless Chromium **only when** the cheap fetch comes back empty | `FetchRenderOnMiss` (`RenderOnMissFetch`) |
| `xaiscawa.extra.dlp` | `dlp` | `httpx` (optional) | Example content validator over a remote HTTP DLP / PII / policy service; provider-agnostic, stdlib-capable | `ValidatoreDLPHttp` (`HttpDLPValidator`) |
| `xaiscawa.extra.structured` | `structured` | `extruct` (optional) | Reads JSON-LD / microdata / RDFa / Open Graph and enriches `PaginaEstratta.dati_strutturati`; stdlib for JSON-LD + Open Graph | `EstrattoreStrutturato` (`StructuredExtractor`) |

## Install

```bash
pip install "xaiscawa[render]"      && playwright install chromium   # JS rendering
pip install "xaiscawa[dlp]"                                          # + httpx for the DLP adapter
pip install "xaiscawa[structured]"                                   # + extruct for full structured-data
pip install "xaiscawa[all]"         && playwright install chromium   # all three (not rag-xairag)
```

The `dlp` and `structured` adapters **also work without their extra** — `dlp` falls
back to the standard-library HTTP client, and `structured` reads JSON-LD + Open Graph on
the stdlib. The extra only adds the faster / more complete backend, used automatically
when present.

## Which seam each one plugs into

- **`render`** → the **`Fetch`** seam: `Navigatore(fetch=FetchRenderOnMiss())`. It
  re-applies the SSRF host check before launching the browser (Playwright bypasses the
  native fetcher's guard) and delegates POST to the inner fetch.
- **`dlp`** → the **content-validator** seam: `Navigatore(validatore=ValidatoreDLPHttp(...))`.
  It **fails closed** (an error on the policy call blocks the page) and is applied after
  extraction, before the page is cached or shown to the model.
- **`structured`** → the **extractor-enrichment** seam: call
  `EstrattoreStrutturato().arricchisci(pagina, html)` to populate
  `PaginaEstratta.dati_strutturati`. It never raises on malformed markup.

## Adding a new extra

1. Create `xaiscawa/extra/<name>/__init__.py`; import the third-party dependency
   **inside** the functions/methods that use it, never at module top level.
2. Declare the extra in `pyproject.toml` under `[project.optional-dependencies]`, add it
   to the `all` extra, and keep the adapter inert/degrading when the dependency is
   absent.
3. Re-export the public (Italian) name from `xaiscawa/__init__.py`, add its English alias
   in `xaiscawa/vus.py`, and list it in this table.

See the root [`README.md`](../../README.md) and
[`docs/xaiscawa-setup.md`](../../docs/xaiscawa-setup.md) (per-extra setup) for the full
story.
