# Changelog

All notable changes to **xaiscawa** are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to
follow [Semantic Versioning](https://semver.org/).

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
