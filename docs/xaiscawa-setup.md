# xaiscawa — install, packaging & release

> **Version 0.1.0** · Python ≥ 3.10 · MPL-2.0

How to install `xaiscawa`, what its optional extra pulls in, how its
distributions are built, and how a release reaches PyPI. For the big picture see
[`xaiscawa-overview.md`](xaiscawa-overview.md); for the API see
[`xaiscawa-refs.md`](xaiscawa-refs.md).

`xaiscawa` is **pure Python**. The core has **no runtime dependency beyond the
standard library** (the DOM is parsed with `html.parser`, and the bundled native
fetcher uses `urllib`/`ssl`/`socket`/`ipaddress`), so it ships as a single
**universal `py3-none-any` wheel** — there is no native toolchain, no
platform-specific build, and no compiled extension.

---

## Install

From the repository root (or any checkout):

```bash
pip install .                 # core: standard library only
pip install ".[rag]"          # core + the DEFAULT RAG provider (xaiurag)
pip install ".[render]"       # core + render-on-miss JS rendering (Playwright)
pip install ".[dlp]"          # core + httpx for the example HTTP DLP validator
pip install ".[structured]"   # core + extruct for full JSON-LD/microdata/RDFa extraction
pip install ".[all]"          # core + xaiurag + Playwright + httpx + extruct (not rag-xairag)
```

Once published to PyPI:

```bash
pip install xaiscawa
pip install "xaiscawa[rag]"
pip install "xaiscawa[render]" && playwright install chromium
pip install "xaiscawa[dlp]"
pip install "xaiscawa[structured]"
pip install "xaiscawa[all]"   && playwright install chromium   # everything but rag-xairag
```

> **Local extra adapters** live under `xaiscawa/extra/<name>/`, one sub-package per
> extra (`render`, `dlp`, `structured`); they re-export from the top-level `xaiscawa`
> package, so application code keeps using `from xaiscawa import FetchRenderOnMiss`,
> `EstrattoreStrutturato`, etc.

> **The `all` extra** bundles the **default** RAG provider (`xaiurag`), JS rendering
> (`playwright`), the DLP adapter's `httpx` and the structured-data `extruct`. It
> deliberately **excludes `rag-xairag`**, which is the *alternative* RAG provider —
> pick `rag` **or** `rag-xairag`, not both. Playwright still needs its browser binary
> afterwards (`playwright install chromium`).

The `[rag]` extra installs **xaiurag**, which is the default `rag_provider` — so
after `pip install ".[rag]"` the navigation memory is ready with no further
provider choice. See [The `rag` extra](#the-rag-extra) for the alternative
`[rag-xairag]` provider.

The **LLM client**, the **embedder** and (optionally) the **fetcher** are
injected by the host application — xaiscawa installs no model SDK or HTTP
library. Without an injected LLM client `Navigatore.disponibile()` is `False`
and the renderer (`estrai` → `rendi`) still works with nothing but the standard
library.

### The `rag` extra

The optional navigation memory (`xaiscawa.rag.MemoriaRag`) delegates to one of
**two interchangeable sibling providers that expose the same interface** (the
OpenAI Vector Stores API) — you pick one with `rag_provider`:

| Provider | What it is | On PyPI | Extra |
|---|---|---|---|
| [**xaiurag**](https://github.com/sebyone/xaiurag) | **C++ embedded** vector store (custom binary store + brute-force/HNSW indexes); no server, runs in-process; persists to a store file (`db_path`) | **yes** → [`pip install xaiurag`](https://pypi.org/project/xaiurag/) | `.[rag]` (default) |
| [**xairag**](https://github.com/sebyone/xairag) | the **standard Python** RAG; its storage backend (Qdrant / PostgreSQL) is configured on **xairag's own side** | not yet | `.[rag-xairag]` (see note) |

Because both speak the **same interface**, xaiscawa's `rag.py` treats them as
drop-in alternatives: switch between them by changing `rag_provider`
(`"xaiurag"` or `"xairag"`) without touching your navigation code. (The two do
differ in upsert semantics; `rag.py` levels that out — see
[`xaiscawa-overview.md`](xaiscawa-overview.md) and
[`xaiscawa-refs.md`](xaiscawa-refs.md).)

The memory is **lazy and optional**: `rag.py` imports the chosen provider inside
its functions, so if neither is installed the memory is inert and navigation
still works. Neither provider is a hard dependency.

**Using the embedded C++ provider (xaiurag, the default):** it is published to
PyPI and is what the `rag` extra pulls in:

```bash
pip install ".[rag]"                # xaiurag; then rag_provider = "xaiurag" (default)
```

| Requirement | Why |
|---|---|
| `xaiurag>=0.9` | the embedded C++ RAG provider |

**Using the standard Python provider (xairag):** the `rag-xairag` extra pulls it
in. xaiscawa does **not** declare a Qdrant client — xairag's storage backend and
its client (e.g. `qdrant-client`) are declared by **xairag itself**:

```bash
pip install ".[rag-xairag]"         # xairag; then rag_provider = "xairag"
```

| Requirement | Why |
|---|---|
| `xairag>=0.1` | the standard Python RAG provider (brings its own backend deps) |

> **Note — installing xairag before it is on PyPI.** The `rag-xairag` extra uses a
> plain version spec (`xairag>=0.1`), **not** a `git+https` URL. PyPI rejects any
> distribution whose metadata carries a direct (URL) reference, so pinning the git
> URL in `pyproject.toml` would make the whole package unpublishable. Until
> `xairag` is on PyPI, either use the embedded **xaiurag** provider above (already
> on PyPI), or install xairag alongside xaiscawa with an explicit URL:
>
> ```bash
> pip install xaiscawa "xairag @ git+https://github.com/sebyone/xairag.git@v0.1.0"
> ```

### The `render` extra (JavaScript rendering)

The `render` extra pulls in **Playwright** for the render-on-miss adapter
`FetchRenderOnMiss` (`xaiscawa.extra.render`, re-exported as `xaiscawa.FetchRenderOnMiss`).
It is **optional**: without it the
adapter is inert and falls back to the inner fetch, so server-rendered pages still
work — only JS-only (SPA/CSR) pages stay empty.

```bash
pip install ".[render]"
playwright install chromium          # one-time: download the browser binary
```

```python
from xaiscawa import Navigatore
from xaiscawa.extra.render import FetchRenderOnMiss   # or: from xaiscawa import FetchRenderOnMiss
nav = Navigatore(client_llm=cliente, fetch=FetchRenderOnMiss())
```

The adapter tries the cheap inner fetch first and renders in headless Chromium **only
when** that fetch returns an empty / JS-only page (no content blocks, links or forms),
so server-rendered pages never pay the browser cost. It re-applies the SSRF host check
before launching a browser and delegates form POSTs to the inner fetch.

| Package | Role |
|---|---|
| `playwright>=1.40` | headless browser automation (Chromium/Firefox/WebKit) |

> **Note.** `pip install` fetches the Python package; the browser binaries are a
> separate download via `playwright install chromium` (or `playwright install` for
> all engines). In CI, cache them or run the install step before the tests that need
> rendering. xaiscawa's own unit tests stub the render step, so they need **no**
> browser; an **opt-in** integration test
> (`tests/test_render_playwright_integration.py`) renders a real JS fixture in
> headless Chromium and is **skipped** unless Playwright and a browser are installed —
> so `pip install ".[render]" && playwright install chromium` before running the suite
> exercises the real-browser path too.

### The `structured` extra (JSON-LD / microdata / Open Graph)

The `structured` extra adds **`extruct`** for the structured-data extractor
`EstrattoreStrutturato` (`xaiscawa.extra.structured`), which reads the machine-readable
data a site publishes — JSON-LD (schema.org), microdata, RDFa, Open Graph — and can
enrich the extracted page (`PaginaEstratta.dati_strutturati`). It is **optional**: the
extractor already reads **JSON-LD + Open Graph on the standard library**, so it is
useful without the extra; `extruct` only adds the remaining syntaxes.

```bash
pip install ".[structured]"      # adds extruct; the extractor also works without it
```

```python
from xaiscawa.extra.structured import EstrattoreStrutturato
estr = EstrattoreStrutturato()                     # stdlib; uses extruct when present
dati = estr.estrai(html, "https://e.example/")      # list[dict] of structured items
pagina = estr.arricchisci(pagina, html)             # sets pagina.dati_strutturati
```

It never raises on malformed markup (a bad JSON-LD block is skipped), and the core
never fills `dati_strutturati` — only this extractor does, so the feature is entirely
opt-in. High value for the harvesting layer: compiled snippets can read these fields
directly instead of re-parsing prose.

| Package | Role |
|---|---|
| `extruct>=0.16` | full multi-syntax structured-data extraction (JSON-LD, microdata, RDFa, Open Graph, Dublin Core) |

---

## Configuring the content validator

xaiscawa can enforce a **data policy** on every page it reads, through an **injected**
content validator (`xaiscawa.validatore`, English alias `ContentValidator`). This is
how you make navigation comply with your rules — **legal** (GDPR and equivalents),
**security**, and **ethical/moral** — without changing the core.

### What it is and why it matters

The validator receives the fully **extracted page** (`PaginaEstratta`) and returns the
page to use (possibly **redacted**) or ``None`` to **block** it. It runs at the last
point before content leaves xaiscawa's boundary — **before** the page is written to the
on-disk cache, logged, or rendered to the «vus» the model reads — so a redaction or a
block takes effect everywhere at once. The seam is **inert by default**: with no
validator injected, nothing is inspected and behaviour is unchanged.

Use it to implement, for example:

- **GDPR / data minimisation (legal).** Redact personal data (emails, phone numbers,
  national IDs, IBANs, card-like strings) so it never reaches a model, a cache file or
  a log — a technical control for data-minimisation and purpose-limitation duties.
- **Security.** Strip secrets/credentials that leak into page text; block pages from
  sources that must not be processed.
- **Ethical / moral policy.** Block or scrub content your organisation's policy
  disallows, so the automated client does not act on or store it.

> **Fail-closed.** A validator that raises is treated as a **block**: a policy gate
> that errors must not silently pass data through. Keep this in mind for a remote DLP
> service — a timeout blocks the page rather than leaking it.

### How to configure it

Inject it into the `Navigatore` (it is passed to every session it opens) or directly
into a `SessioneScawa`:

```python
from xaiscawa import Navigatore, ValidatoreRegex

# Bundled reference gate: redact common personal data; block pages matching a term.
validatore = ValidatoreRegex(
    sostituzione="[redatto]",                     # replacement for each match
    termini_vietati=["riservato", "confidential"],  # block a page containing these
)
nav = Navigatore(client_llm=cliente, fetch=mio_fetch, validatore=validatore)
```

The bundled `ValidatoreRegex` is a convenience for development and low-risk use, **not**
a certified DLP/GDPR engine — regexes over- and under-match. For production, delegate the
decision to a real policy service.

#### Example DLP adapter (the `dlp` extra)

xaiscawa ships an **example** validator that calls a remote DLP / PII-classification /
content-policy service over HTTP: `ValidatoreDLPHttp` (English alias
`HttpDLPValidator`, `xaiscawa.extra.dlp`, re-exported as `xaiscawa.ValidatoreDLPHttp`).
It is **provider-agnostic** — you point
it at *your* endpoint (your own service, or a thin shim in front of a cloud DLP/PII
API) — and introduces **no vendor SDK**. It works on the standard library; the optional
**`dlp` extra** adds `httpx` for pooled, HTTP/2-capable requests, used automatically
when present:

```bash
pip install ".[dlp]"       # optional: adds httpx; the adapter also works without it
```

```python
from xaiscawa import Navigatore
from xaiscawa.extra.dlp import ValidatoreDLPHttp   # or: from xaiscawa import ValidatoreDLPHttp

dlp = ValidatoreDLPHttp(
    endpoint="https://dlp.internal.example/v1/inspect",   # YOUR service
    api_key="…",            # from YOUR secrets, never xaiscawa's config
    timeout=5.0,            # fails closed: a timeout blocks the page
)
nav = Navigatore(client_llm=cliente, validatore=dlp)
```

The adapter sends the page's readable text and applies the service's verdict. Wire
contract (request / response JSON):

```jsonc
// POST body
{ "text": "<page text>", "metadata": {"url": "...", "lang": "..."} }

// response — any of:
{ "action": "allow" }                                    // pass unchanged
{ "action": "block", "reason": "..." }                   // drop the page
{ "action": "redact",                                    // mask the spans
  "findings": [ {"text": "mario@ex.com", "type": "EMAIL"} ] }
```

It redacts each returned span across the structured page (blocks, list items, table
cells, resource descriptions), so the «vus», the cache and the log never carry it. To
use a different service shape, write your own validator satisfying the same one-method
contract:

```python
class ValidatoreDLP:                               # your policy over any service
    def valida(self, pagina):
        # return pagina (allow) · a modified pagina (redacted) · None (block)
        ...
```

### Configuring the environment / external service

The regex gate needs **no** external service. A production validator typically does —
configure it on **your** side, not in xaiscawa (the package stays pure). For the bundled
`ValidatoreDLPHttp`, this is exactly its `endpoint` / `api_key` / `timeout` /
`intestazioni_extra` constructor arguments; for your own validator, whatever its
constructor takes:

- **Credentials & endpoint** of the DLP / classification service: provide them to your
  validator object (constructor args, your app's config/secrets) — **never** put a
  user's personal data or your service keys into xaiscawa's config or into snippet
  inputs. xaiscawa treats the user's own identifiers as private and does not send them
  anywhere.
- **Data residency.** For GDPR, prefer an EU-region endpoint and a provider with an
  adequate data-processing agreement; the validator runs in-process, so the page text
  only leaves your process if *your* validator sends it out — keep that call region-
  and policy-appropriate.
- **Latency budget.** The validator is on the navigation path; set a timeout in your
  validator and remember it **fails closed** (a timeout blocks the page). Cache policy
  decisions on your side if the same content recurs.
- **Auditing.** If your compliance regime requires it, log the *decisions* (allowed /
  redacted / blocked) in your validator — not the raw personal data.

> This is a **control point, not a certification.** It gives you the place to enforce
> policy and the fail-closed default; meeting a specific legal or ethical standard is a
> property of the validator you inject and the process around it.

---

## Requirements

| | |
|---|---|
| **Python** | ≥ 3.10 (`requires-python` in `pyproject.toml`) |
| **Core runtime deps** | none (standard library only) |
| **Build backend** | `hatchling` (PEP 517) |
| **License** | Mozilla Public License 2.0 (`MPL-2.0`) |

---

## Building the distributions

The project builds with any PEP 517 front-end. From the repo root:

```bash
pip install build twine
python -m build          # -> dist/xaiscawa-0.1.0.tar.gz  (sdist)
                         #    dist/xaiscawa-0.1.0-py3-none-any.whl  (universal wheel)
python -m twine check dist/*
```

Packaging is configured in `pyproject.toml`:

- `[tool.hatch.build.targets.wheel]` ships the `xaiscawa` package.
- `[tool.hatch.build.targets.sdist]` additionally includes `docs/`, `tools/`,
  `requirements.in`, `VERSION`, `LICENSE`, `README.md` and `CHANGELOG.md`.

Because the wheel is `py3-none-any`, the **same artifact runs on every OS and
every supported Python** — there is nothing to build per platform.

---

## Continuous integration

`.github/workflows/ci.yml` runs on every push / PR to `main`:

- **test** — installs the **core only** (no extras) across Python 3.10–3.13 and
  runs the stdlib-only smoke test (HTML → the "vus" text, and that the public
  re-exports import). Installing without extras guards against accidentally
  adding a mandatory runtime dependency.
- **rag** — installs the core, then **tries** the default RAG extra (`.[rag]` →
  **xaiurag**, matching the default `rag_provider`). The extra is best-effort:
  since xaiurag may not be on PyPI yet, a failed install does **not** fail the
  job. Then it runs one of two smoke tests by what installed:
  - **xaiurag present** → builds a `MemoriaRag` and runs a full index-and-search
    round-trip. With no embedding endpoint configured, xaiurag falls back on its
    built-in `LocalEmbedder`, so the memory goes active and the check runs offline.
  - **xaiurag absent** → asserts the memory stays **inert without raising**
    (`disponibile()` is `False`, `ricorda`/`cerca` are safe no-ops) — the
    guarantee that navigation still works when the optional provider is missing.

  Once xaiurag is published, the active test takes over automatically, with no
  change to the workflow.
- **build** — builds the sdist + wheel and validates them with `twine check`, so
  packaging breakage is caught in CI rather than at release time. It uploads the
  distributions as the `dist` artifact for the container jobs below.
- **containers** (matrix 3.10–3.13) — installs the **built wheel** inside a clean
  `python:*-slim` container and asserts the core pulls **zero** runtime dependencies
  (via `importlib.metadata.requires`), then runs a smoke test (the "vus" pipeline, the
  validator redaction, the render adapter inert, the `py.typed` marker shipped). The
  pristine interpreter makes "no mandatory dependency" a real assertion.
- **container-tests** — unpacks the **sdist** in a clean `python:3.12-slim` container
  and runs the full `unittest` suite. On Linux the five `EsecutoreSottoprocesso` rlimit
  tests **run** (they skip on non-POSIX), so this is where the subprocess sandbox is
  actually exercised in CI.
- **container-extras** — proves the optional extras **resolve and import** in a clean
  container: `[all]` (xaiurag + Playwright + httpx), falling back to `[dlp]` if the
  default RAG provider is not yet on PyPI (best-effort, like the `rag` job).

### Testing the build in clean containers

The `py3-none-any` wheel is the same on every OS, but it is worth proving it installs
and imports in a **clean** interpreter — and Linux containers also run the **POSIX
subprocess-executor tests** that skip on Windows. Build first (`python -m build`), then:

```bash
# Core only — must pull ZERO runtime dependencies and import on every version.
for V in 3.10 3.11 3.12 3.13; do
  docker run --rm -v "$PWD/dist":/w:ro python:$V-slim sh -c \
    "pip install -q /w/xaiscawa-*.whl && \
     python -c 'import xaiscawa; from xaiscawa import estrai, rendi; \
                print(rendi(estrai(\"<h1>Hi</h1><a href=/x>go</a>\", \"https://e/\", 200))[:1])'"
done

# Full test suite from the sdist (on Linux the subprocess sandbox tests RUN):
docker run --rm -v "$PWD/dist":/w:ro python:3.12-slim sh -c \
  "cd /tmp && tar xzf /w/xaiscawa-*.tar.gz && cd xaiscawa-* && \
   pip install -q . && python -m unittest discover -s tests"

# Optional extras resolve (adds httpx / Playwright / the default RAG provider):
docker run --rm -v "$PWD/dist":/w:ro python:3.12-slim sh -c \
  "pip install -q '/w/xaiscawa-*.whl[all]' && python -c 'import xaiscawa'"
```

> On Windows + Git Bash, prefix the `docker run` commands with `MSYS_NO_PATHCONV=1`
> and use a drive-style source path (e.g. `-v E:/…/dist:/w:ro`), or the container
> path gets mangled. The `render` extra additionally needs `playwright install
> chromium` inside the image before its integration test runs; the core and the other
> extras need no browser.

Verified on `python:3.10–3.13-slim`: core installs with **only** `xaiscawa` in
`pip list`; the full suite passes from the sdist (on Linux the five
`EsecutoreSottoprocesso` rlimit tests run, not just skip); and `[all]` resolves
`xaiurag` (C++, from PyPI) + `playwright` + `httpx`.

---

## Releasing to PyPI

Publishing is driven by `.github/workflows/publish_pypi.yml` and uses **PyPI
Trusted Publishing (OIDC)** — no API token is stored in the repository.

### Release steps

1. **Bump the version** in all three places and keep them in sync
   (see [CLAUDE.md → Versioning](../CLAUDE.md)):
   - `VERSION`
   - `pyproject.toml` (`[project] version`)
   - a new `CHANGELOG.md` entry
   - and the `> Version x.y.z` lines in the README and these docs.
2. **Tag and push:**
   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```
3. **Publish a GitHub Release** for that tag. The release event triggers the
   workflow, which builds the sdist + wheel and uploads them to PyPI. (A manual
   `workflow_dispatch` run only builds and checks; it does not publish.)

### One-time PyPI setup

On <https://pypi.org/manage/account/publishing/> add a **pending publisher** for:

| Field | Value |
|---|---|
| PyPI project | `xaiscawa` |
| Owner | `sebyone` |
| Repository | `xaiscawa` |
| Workflow | `publish_pypi.yml` |
| Environment | `pypi` |

After the first successful publish the pending publisher becomes a regular
trusted publisher; no further setup is needed for subsequent releases.

---

## Version

The current version is **0.1.0**. It is recorded in `VERSION`, in
`pyproject.toml` (`[project] version`), and in the top `CHANGELOG.md` entry.
These must be bumped together on every release.
