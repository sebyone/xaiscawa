"""Optional **extra** adapters, one sub-package per `pyproject.toml` extra.

Everything under `xaiscawa.extra` is optional and injected at one of xaiscawa's
dependency-injection seams (the `Fetch` callback, the content validator, the
extractor enrichment). Each sub-package corresponds to an extra declared in
`[project.optional-dependencies]`, imports its third-party dependency lazily, and is
**inert** (or absent) when the extra is not installed — the core never imports any of
these at package import time beyond the thin re-exports in `xaiscawa/__init__.py`.

Sub-packages:

  * `xaiscawa.extra.render`      — `render` extra (Playwright): render-on-miss `Fetch`
    adapter `FetchRenderOnMiss` for JavaScript/SPA pages.
  * `xaiscawa.extra.dlp`         — `dlp` extra (httpx): `ValidatoreDLPHttp`, the example
    content validator over a remote HTTP DLP/policy service.
  * `xaiscawa.extra.structured`  — `structured` extra (stdlib; optional `extruct`):
    `EstrattoreStrutturato`, which reads JSON-LD / microdata / Open Graph and enriches
    the extracted page with the structured data a site exposes.

These are re-exported from the top-level `xaiscawa` package (and from the English
`xaiscawa.vus` surface), so application code keeps using `from xaiscawa import
FetchRenderOnMiss` etc. — the sub-package layout is an internal organization.
"""
