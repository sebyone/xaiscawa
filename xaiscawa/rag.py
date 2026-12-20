"""xaiscawa's internal navigation RAG (semantic memory).

Wraps a RAG engine behind the **OpenAI Vector Stores** `Client` API — `xairag`
(Python, Qdrant/Postgres) or `xaiurag` (embedded C++), chosen by
`ConfigScawa.rag.provider` — to give scawa its own memory: what a navigation
learns about a domain (notes, query recipes, the goals that led to a record) is
**indexed** (one *file* per note) and **retrieved** (`search`) for similar goals,
so later runs start out better informed.

**Two interchangeable providers.** The RAG engine is chosen by
`ConfigScawa.rag.provider`: `xairag` (the repo's Python RAG, Qdrant/Postgres) or
`xaiurag` (its embedded C++ twin). They share the **same interface** (OpenAI Vector
Stores: `create_store`/`add_file`/`search`/`delete_*`), so after construction the
code is identical; only HOW the client is built changes — `ConfigRag` for
xairag, a `db_path` for xaiurag — and, for xaiurag, a small embedder adapter
(which also needs `.dimension()`/`.model()`).

**Optional and pure.** xaiscawa stays pure: this module does NOT import the app's
model layer. The **embedder** (and the optional reranker) are supplied by the RAG
component, not necessarily by the caller:

- with **xaiurag** the component *implements* them — `OpenAIEmbedder`/`RerankClient`
  (HTTP) built from `ConfigRagScawa.emb_*`/`rerank_*`, or the built-in
  `LocalEmbedder` if no endpoint is configured. xaiscawa keeps only the endpoint
  **config** and assembles the component's objects: the memory is
  self-configured from config alone, without injecting an embedder. An *injected*
  embedder stays an override (wrapped in the pybind11 trampoline);
- with **xairag** the embedder must be *injected* (the component does not build it):
  without it, the memory is inert.

The provider import is guarded: if the chosen package is not installed (or, for
xairag, the embedder is missing), the memory is **inert** (`disponibile()` is False)
and navigation stays at its baseline, without errors.

**"No-deletion" policy.** You index (`ricorda`) and you search (`cerca`); nothing
is removed. The semantic history accumulates: consistent with the same policy in
the registry and in the contexts (caps at 0). `ricorda` is idempotent by key, so
it rewrites a known document, but does not delete the others.

⚠️ **The store is REUSED, not re-created.** The two providers differ on
`create_store(name=...)`: xairag upserts by name (idempotent), xaiurag creates a
new one EVERY TIME. Since a `MemoriaRag` is built for each `Navigatore` (so
potentially for every request), on xaiurag this would accumulate empty stores and
break the memory — writes and reads from different runs would land on distinct
stores, and `cerca` would come back empty even though the DB holds the data. That
is why `_store_xaiurag` looks up the existing store by name and reuses it (see there).

Active by default (`ConfigScawa.rag.attivo`). The RAG parameters live in the
sub-object **`ConfigScawa.rag`** (`ConfigRagScawa`), grouped for cohesion.
Backend and persistence are **per provider**: xairag uses `rag.backend` +
`rag.qdrant_path`/`rag.qdrant_url` (default: Qdrant embedded on disk, no
server to start); xaiurag uses `rag.db_path`, its store file (empty =
`scawa_cache/scawa_rag/store.db` next to the cache). The two families of keys
do not cross: xaiurag's path does NOT look at `rag.qdrant_url` (see
`_costruisci_client`), so "the file in configuration" is always a file on disk
and the memory persists across restarts.
"""
from __future__ import annotations

import hashlib
import logging
import os

from xaiscawa.config import ConfigScawa, config_attiva

logger = logging.getLogger(__name__)

# The single store of the navigation memory.
_STORE = "scawa_navigazione"

# Default folder of the embedded RAG: next to scawa's cache.
_DEFAULT_PATH = os.path.abspath(os.path.join("scawa_cache", "scawa_rag"))


def _adattatore_xaiurag(xaiurag, embedder, dimensione: int, modello: str):
    """Adapts the injected embedder (xairag signature: `.embed`) to the signature
    `xaiurag.Client` expects (`.embed(texts)` + `.dimension()` + `.model()`).

    ⚠️ The C++ constructor of `xaiurag.Client` (pybind11) **types** the `embedder`
    argument as `xaiurag.Embedder`: a duck-typed adapter (any Python class) is
    **rejected** with `TypeError: __init__(): incompatible constructor arguments`.
    The adapter must therefore **inherit** from `xaiurag.Embedder` (pybind11
    trampoline). The class is defined here, after the guarded import, so as not to
    import `xaiurag` at module level (xaiscawa stays pure and the provider stays
    optional). xaiurag calls `embed` on lists; it needs `dimension`/`model` to size
    the store and label the model."""

    class _EmbedderXaiurag(xaiurag.Embedder):
        def __init__(self, e, dim: int, mod: str) -> None:
            super().__init__()
            self._e = e
            self._dim = int(dim)
            self._mod = mod or ""

        def dimension(self) -> int:
            return self._dim

        def model(self) -> str:
            return self._mod

        def embed(self, texts):
            return self._e.embed(list(texts))

    return _EmbedderXaiurag(embedder, dimensione, modello)


def _store_xaiurag(client, nome: str):
    """The store `nome` on a xaiurag `Client`: REUSES it if it already exists,
    otherwise creates it. ⚠️ `xaiurag.Client.create_store(name=...)` is **not**
    idempotent by name (unlike xairag): calling it at every startup creates a new
    empty store EVERY TIME, and on-disk persistence accumulates them. Writes and
    reads would then land on different stores — the memory "loses" what it had
    indexed in earlier runs (the DB has the data, but in another store). Here we
    first look among the existing stores for one with the same name and reuse it;
    only if none is found do we create one. Should several already exist (from
    startups before this fix), we take the one with the most files, so we reconnect
    to the historical memory."""
    try:
        esistenti = [s for s in client.list_stores()
                     if getattr(s, "name", None) == nome]
    except Exception:
        esistenti = []
    if esistenti:
        esistenti.sort(key=lambda s: getattr(s, "file_count", 0) or 0, reverse=True)
        return esistenti[0]
    return client.create_store(name=nome)


def _embedder_xaiurag(xaiurag, cfg, embedder):
    """The embedder to give `xaiurag.Client`, in order of precedence:

    1. **injected** by the app (`embedder`): it is wrapped in the pybind11
       trampoline (`_adattatore_xaiurag`), so any Python embedder is accepted by
       the C++ constructor. It is the override: if the app passes an embedder, that
       one wins.
    2. **self-configured** from `ConfigRagScawa.emb_url`: xaiurag has an
       `OpenAIEmbedder` **already implemented in C++** (OpenAI-compatible HTTP). It
       is built from `EndpointConfig(base_url, model, api_key, timeout)`. This way
       the memory is configurable from config alone, without the caller passing
       anything — xaiscawa does NOT implement the embedder, it uses the RAG
       component's.
    3. **built-in**: neither of the two → `None`, and `xaiurag.Client` uses its
       default `LocalEmbedder`. The memory stays available (low quality, but not
       inert)."""
    rag = cfg.rag
    if embedder is not None:
        return _adattatore_xaiurag(xaiurag, embedder, rag.dimensione or 1024,
                                   rag.emb_modello or "")
    if rag.emb_url:
        conf = xaiurag.EndpointConfig(rag.emb_url, rag.emb_modello or "",
                                      rag.emb_api_key or "", int(rag.emb_timeout or 30))
        return xaiurag.OpenAIEmbedder(conf, rag.dimensione or 1024)
    return None   # xaiurag falls back on the built-in LocalEmbedder


def _reranker_xaiurag(xaiurag, cfg):
    """A xaiurag `RerankClient` (HTTP, already implemented in C++) from
    `ConfigRagScawa.rerank_url`, otherwise None. It is attached to the `Client` with
    `set_reranker`: from xaiurag ≥ 0.9.0 reranking happens INSIDE `search` (not on
    top of the RAG)."""
    rag = cfg.rag
    if not getattr(rag, "rerank_url", ""):
        return None
    conf = xaiurag.EndpointConfig(rag.rerank_url, rag.rerank_modello or "",
                                  rag.rerank_api_key or "", int(rag.emb_timeout or 30))
    return xaiurag.RerankClient(conf, rag.rerank_path or "/rerank")


def _embedder_nativo_da_cfg(cfg):
    """An `EmbedderNativo` (HTTP, stdlib) from the `ConfigRagScawa.emb_*`
    parameters, or None if `emb_url` is not set. It is the self-construction of the
    embedder for providers that do NOT implement it (xairag): xaiscawa holds the
    config and builds the client, staying pure (no `aicommons`)."""
    rag = cfg.rag
    if not rag.emb_url:
        return None
    from xaiscawa.modelli_nativi import EmbedderNativo
    return EmbedderNativo(rag.emb_url, rag.emb_modello or "",
                          api_key=rag.emb_api_key or "", timeout=rag.emb_timeout or 30)


def _reranker_nativo_da_cfg(cfg):
    """A `RerankerNativo` (HTTP, stdlib) from the `ConfigRagScawa.rerank_*`
    parameters, or None if `rerank_url` is not set. Signature of xairag's `Reranker`
    protocol (`.ordina`)."""
    rag = cfg.rag
    if not getattr(rag, "rerank_url", ""):
        return None
    from xaiscawa.modelli_nativi import RerankerNativo
    return RerankerNativo(rag.rerank_url, rag.rerank_modello or "",
                          api_key=rag.rerank_api_key or "",
                          path=rag.rerank_path or "/rerank",
                          timeout=rag.emb_timeout or 30)


def _costruisci_client(cfg, embedder, reranker=None):
    """Builds the `Client` of the chosen provider (`cfg.rag.provider`) and obtains
    the "scawa_navigazione" store (reusing it if already present). Returns
    (client, store_id). Raises if the provider is not installed or construction
    fails (the caller renders it inert).

    **Embedder and reranker, STANDARDIZED across the two providers, and ALWAYS
    inside the RAG component.** The rule is identical for both: *injected if passed
    by the app, otherwise self-built from the config parameters if set*. The
    reranker lives **inside the Client** (reranking happens in `search`, not in a
    layer above): `MemoriaRag.cerca` only calls `search` and receives already
    reordered results. Only WHICH object is built changes, to honor the engine's
    API:

    - **xaiurag** (C++): injected embedder → pybind11 trampoline; otherwise
      `OpenAIEmbedder` from `emb_url`; otherwise the built-in `LocalEmbedder`.
      Reranker: an injected `RerankClient`, or one built from `rerank_url`,
      **attached to the Client with `set_reranker`** (xaiurag ≥ 0.9.0 applies it in
      `search`); without it, no reranking.
    - **xairag** (Python): injected embedder → forwarded; otherwise `EmbedderNativo`
      from `emb_url`; with neither, xairag does not start (no built-in) → inert
      memory. Reranker: injected or `RerankerNativo` from `rerank_url`, passed to
      the `Client` (xairag integrates it in `search`); without it, no reranking. The
      native clients are xaiscawa's stdlib HTTP clients, so the package stays pure."""
    rag = cfg.rag
    provider = (rag.provider or "xairag").lower()
    if provider == "xaiurag":
        import xaiurag  # type: ignore
        # The xaiurag store file. `db_path` is ITS key: if set, it is used as-is
        # (it is "the file in configuration"). Empty → a file on disk next to the
        # cache, ALWAYS: xaiurag persists to file, so the default must be a file,
        # not memory. ⚠️ We do not look at `qdrant_url` (it is an *xairag* key, not a
        # xaiurag one): tying the fallback to it made xaiurag fall back to `:memory:`
        # when the app configured a Qdrant URL for xairag, and there NOTHING is
        # persisted — every startup restarted from scratch, the store was reborn
        # empty at each launch. Now the two providers' keys are grouped and
        # separated (ConfigRagScawa): no crossover.
        db = rag.db_path or os.path.join(_DEFAULT_PATH, "store.db")
        os.makedirs(os.path.dirname(db) or ".", exist_ok=True)
        emb = _embedder_xaiurag(xaiurag, cfg, embedder)
        client = xaiurag.Client(db, embedder=emb)
        # Reranker INSIDE the engine (xaiurag ≥ 0.9.0 `set_reranker`): an injected
        # RerankClient, or one built from rerank_url. If neither, no reranking.
        rer = _reranker_xaiurag_da(reranker, xaiurag, cfg)
        if rer is not None and hasattr(client, "set_reranker"):
            client.set_reranker(rer)
        # xaiurag creates the store/index implicitly: no inizializza().
        # create_store is NOT idempotent by name: reuse the existing store.
        store = _store_xaiurag(client, _STORE)
    else:
        from xairag import Client, ConfigRag  # type: ignore
        path = rag.qdrant_path or (_DEFAULT_PATH if not rag.qdrant_url else "")
        conf = ConfigRag(
            backend=rag.backend or "qdrant",
            qdrant_path=path,
            qdrant_url=rag.qdrant_url,
            collezione=rag.collezione or "scawa_navigazione",
            dimensione=rag.dimensione or 1024,
            emb_modello=rag.emb_modello or "",
            k=rag.k or 4,
        )
        # Embedder: injected or self-built (EmbedderNativo from emb_url). xairag
        # has no built-in: if both stay None, its Client raises and the memory
        # becomes inert — consistent with "without an embedder it does not start".
        emb = embedder if embedder is not None else _embedder_nativo_da_cfg(cfg)
        # Reranker INSIDE the Client (xairag integrates it in search): injected or
        # self-built (RerankerNativo from rerank_url). Without it, no reranking.
        rer = reranker if reranker is not None else _reranker_nativo_da_cfg(cfg)
        client = Client(conf, embedder=emb, reranker=rer)
        client.inizializza()   # xairag: creates the collection/schema
        store = client.create_store(name=_STORE)   # xairag: idempotent by name
    return client, store.id


def _reranker_xaiurag_da(reranker, xaiurag, cfg):
    """The reranker to attach to the xaiurag `Client` with `set_reranker`: an
    **injected** `RerankClient` (it must already be one — xaiurag types the
    argument), or one **self-built** from `ConfigRagScawa.rerank_url`. None if
    neither (no reranking). An injected reranker that is NOT a `xaiurag.RerankClient`
    is not usable here (the C++ binding would reject it): in that case it is ignored
    and we fall back on self-construction from config."""
    if reranker is not None and isinstance(reranker, xaiurag.RerankClient):
        return reranker
    if reranker is not None:
        logger.info("scawa RAG: injected reranker is not a xaiurag.RerankClient; "
                    "ignored, using rerank_url if configured")
    return _reranker_xaiurag(xaiurag, cfg)


class MemoriaRag:
    """The navigation RAG memory. Built once per process.

    **Embedder and reranker: injection or self-construction, on both providers.**
    The rule is the same for xairag and xaiurag: the *injected* object is used if
    passed (`embedder=`, `reranker=`); otherwise it is *self-built* from the
    `ConfigRagScawa` parameters (`emb_*`/`rerank_*`) when set. The reranker is
    always optional. For the embedder only the last safety net changes: xaiurag
    has a built-in `LocalEmbedder` (it starts even without an endpoint), xairag does
    not (without an injected embedder or `emb_url` the memory stays inert).

    Inert (no error) if `rag.attivo` is False, if the provider is not installed,
    or if construction fails (xairag without an embedder, unreachable endpoint…)."""

    def __init__(self, embedder=None, *, reranker=None,
                 config: ConfigScawa | None = None) -> None:
        self.config = config if config is not None else config_attiva()
        self._embedder = embedder
        self._reranker_iniettato = reranker
        self._client = None
        self._store_id: str | None = None
        self._inerte_perche: str | None = None
        self._provider = (self.config.rag.provider or "xairag").lower()
        self._costruisci()

    def _costruisci(self) -> None:
        cfg = self.config
        # The "inert by choice/config" cases used to be silent: in production the DB
        # stayed empty with no line saying why. Now they are logged, so "the memory
        # does not write" can be diagnosed from the logs (embedder missing? off?).
        if not cfg.rag.attivo:
            self._inerte_perche = "rag.attivo=False"
            logger.info("scawa RAG: memory off (rag.attivo=False); not indexing")
            return
        # An embedder is needed: injected, or self-buildable from emb_url, or
        # xaiurag's built-in. Only xairag WITHOUT an injected embedder AND WITHOUT
        # emb_url has nothing to start with → inert. xaiurag always has the built-in
        # LocalEmbedder.
        if (self._embedder is None and not cfg.rag.emb_url
                and self._provider != "xaiurag"):
            self._inerte_perche = "no embedder (neither injected nor emb_url) for xairag"
            logger.info("scawa RAG: provider=%s without an injected embedder or "
                        "emb_url in config; memory inert, not indexing", self._provider)
            return
        try:
            self._client, self._store_id = _costruisci_client(
                cfg, self._embedder, self._reranker_iniettato)
            # Source of the embedder and reranker, for diagnostics. The reranker
            # lives INSIDE the Client (both providers apply it in search): here we
            # only report where it comes from, we do not reuse it on top of the RAG.
            rer_fonte = ("injected" if self._reranker_iniettato is not None
                         else ("endpoint" if cfg.rag.rerank_url else "no"))
            logger.info("scawa RAG: memory active (provider=%s, store=%s, "
                        "embedder=%s, reranker=%s)",
                        cfg.rag.provider or "xairag", self._store_id,
                        "injected" if self._embedder is not None
                        else ("endpoint" if cfg.rag.emb_url else "built-in"),
                        rer_fonte)
        except ImportError as e:
            self._inerte_perche = f"provider '{cfg.rag.provider}' not installed: {e}"
            self._client = None
            logger.info("scawa RAG: %s; memory inert", self._inerte_perche)
        except Exception as e:  # noqa: BLE001 - the memory is a bonus, not a veto
            self._inerte_perche = f"{type(e).__name__}: {e}"
            self._client = None
            logger.info("scawa RAG: construction failed (%s); memory inert",
                        self._inerte_perche)

    def disponibile(self) -> bool:
        """Is the memory usable (provider installed + embedder available +
        rag.attivo)? The embedder is supplied by the provider (xaiurag) or by
        injection (xairag) — see `_costruisci`."""
        return self._client is not None

    def perche_inerte(self) -> str | None:
        """The reason the memory is inert, or None if it is active."""
        return self._inerte_perche

    def ricorda(self, obiettivo: str, testo: str, *, meta: dict | None = None,
                chiave: str | None = None, titolo: str = "") -> bool:
        """Indexes a navigation note/recipe, to retrieve it for similar goals.
        The idempotent `chiave` (default: hash of goal+title) is the *filename* of
        the file in the store: revisiting the same domain UPDATES that file, it does
        not create another. Whoever passes it keeps it SHORT (e.g. per domain): with
        the old scheme the key contained the whole goal — the extraction prompt,
        thousands of characters — and multiplied the documents for the same site. On
        xaiurag, which does not replace by filename, the update is emulated by first
        deleting the namesake (`_elimina_per_filename`); the other documents are not
        touched. The `titolo` and the meta travel in the file's meta. Returns True
        if it wrote. Does not raise."""
        if self._client is None:
            # Why the DB stays empty: the memory is inert (embedder/provider).
            # DEBUG so as not to flood INFO on every note when the memory is off
            # on purpose; the real reason is in `_costruisci`'s INFO log.
            logger.debug("scawa RAG: ricorda skipped, memory inert (%s)",
                         self._inerte_perche)
            return False
        if not (testo or "").strip():
            logger.debug("scawa RAG: ricorda skipped, empty text")
            return False
        ch = chiave or _chiave(obiettivo, titolo or testo[:64])
        try:
            # xaiurag does not upsert by filename (unlike xairag): re-adding the
            # same key would DUPLICATE the document. We emulate the upsert by first
            # deleting the namesakes, so "revisiting the same domain UPDATES" holds
            # for both providers.
            if self._provider == "xaiurag":
                self._elimina_per_filename(ch)
            self._client.add_file(
                self._store_id, filename=ch, content=testo,
                metadata={**(meta or {}),
                          "_titolo": titolo or (obiettivo or "")[:80]})
            logger.info("scawa RAG: indexed '%s' (%d characters)", ch, len(testo))
            return True
        except Exception:
            logger.info("scawa RAG: indexing failed", exc_info=True)
            return False

    def _elimina_per_filename(self, filename: str) -> None:
        """Removes from the store the files that have this `filename` (xaiurag does
        not replace them on its own). Does not raise: if cleanup fails, `add_file`
        proceeds anyway — at worst a duplicate remains, not an error."""
        try:
            for f in self._client.list_files(self._store_id):
                if getattr(f, "filename", None) == filename:
                    self._client.delete_file(self._store_id, getattr(f, "id", None))
        except Exception:
            logger.info("scawa RAG: duplicate cleanup failed for %s", filename,
                        exc_info=True)

    def cerca(self, obiettivo: str, *, k: int | None = None,
              filtri: dict | None = None) -> list[dict]:
        """The notes/recipes most relevant to the goal. A list of dicts
        {titolo, testo, meta, punteggio}, or empty. Does not raise.

        **No reranking here.** If a reranker is configured (injected or from
        `rerank_url`), it lives INSIDE the provider's `Client` and `search` already
        returns reordered results — this method only runs `search` and maps the
        fields. xaiscawa does not reorder on top of the RAG."""
        k = k or self.config.rag.k
        if self._client is None or not (obiettivo or "").strip():
            return []
        try:
            # ⚠️ `metadata_filter` only if there is a filter: the C++ binding of
            # `xaiurag.Client.search` types the argument as Mapping[str,str]
            # (default `{}`) and **rejects `None`** (TypeError). xairag accepts None,
            # but omitting the argument when not needed works for both.
            if filtri:
                risultati = self._client.search(
                    self._store_id, obiettivo, max_results=k, metadata_filter=filtri)
            else:
                risultati = self._client.search(
                    self._store_id, obiettivo, max_results=k)
        except Exception:
            logger.info("scawa RAG: search failed", exc_info=True)
            return []
        fuori = []
        for r in risultati:
            meta = dict(getattr(r, "metadata", {}) or {})
            titolo = meta.pop("_titolo", "") or getattr(r, "filename", "") or ""
            fuori.append({
                "titolo": titolo,
                "testo": getattr(r, "content", "") or "",
                "meta": meta,
                "punteggio": getattr(r, "score", None),
            })
        return fuori


def _chiave(obiettivo: str, titolo: str) -> str:
    """A stable, idempotent key for a memory document."""
    base = f"{(obiettivo or '').strip().lower()}|{(titolo or '').strip().lower()}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()
