"""The configuration of xaiscawa, injected by the host app.

xaiscawa is **pure**: it does not read `impostazioni` nor the environment on its
own initiative. The caller builds a `ConfigScawa` (by hand, or with
`ConfigScawa.da_env()` for convenience) and passes it to the
`Navigatore`/`SessioneScawa`. All the modules that previously imported the 24
`ACTOR_SCAWA_*` keys from `impostazioni` now read from here, via the **active**
config (`config_attiva()`), set once by the app.

The field names mirror the old keys without the `ACTOR_SCAWA_` prefix, and the
defaults are the same as the old batch scraping project, so the behavior is
identical when the app changes nothing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_str(nome: str, default: str) -> str:
    v = os.environ.get(nome)
    return v if v is not None and v != "" else default


def _env_int(nome: str, default: int) -> int:
    v = os.environ.get(nome)
    try:
        return int(v) if v is not None and v != "" else default
    except ValueError:
        return default


def _env_float(nome: str, default: float) -> float:
    v = os.environ.get(nome)
    try:
        return float(v) if v is not None and v != "" else default
    except ValueError:
        return default


def _env_bool(nome: str, default: bool) -> bool:
    v = os.environ.get(nome)
    if v is None or v == "":
        return default
    s = v.strip().lower()
    if s in ("1", "true", "si", "sì", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off"):
        return False
    return default


@dataclass
class ConfigRagScawa:
    """The parameters of the internal navigation RAG (`rag.py`), grouped together.

    Semantic memory of the notes/recipes: it indexes what the navigation learns and
    retrieves it for similar goals. ACTIVE by default (`attivo`). "No deletions"
    policy: it indexes and searches, it removes nothing.

    `provider` chooses the engine, which exposes the SAME interface (OpenAI Vector
    Stores: create_store/add_file/search): `xairag` (the repo's Python RAG, on
    Qdrant/Postgres) or `xaiurag` (the embedded C++ twin). Having the same API, scawa
    uses them interchangeably; only HOW the client is built changes (`ConfigRag` for
    xairag, a `db_path` for xaiurag) — `rag.py` handles that.

    ⚠️ The keys are **per provider** and do NOT cross over: xairag's persistence is
    `backend` + `qdrant_path`/`qdrant_url`, xaiurag's is `db_path`. Grouped here for
    cohesion (previously they were `rag_*` fields scattered in `ConfigScawa`): it is
    clear which one serves which engine, and neither of the two drives the other.

    **Embedding and reranking: xaiscawa holds only the endpoint configuration, the
    models are implemented by the RAG component.** With `xaiurag` the `emb_*` /
    `rerank_*` keys build its `OpenAIEmbedder`/`RerankClient` (HTTP, in C++): the
    memory is self-configured from config alone, without injecting an embedder (and
    with an empty `emb_url` xaiurag uses its built-in `LocalEmbedder`). With `xairag`
    the embedder must be INJECTED into the Navigatore (xairag does not build it), and
    the `emb_*`/`rerank_*` keys do not apply. The app populates this data (like the
    rest of the config); it is xaiscawa that builds the Client, because for xaiurag it
    is necessary to wrap an *injected* embedder in a pybind11 trampoline and assemble
    the component's objects."""

    attivo: bool = True
    provider: str = "xairag"          # xairag | xaiurag
    backend: str = "qdrant"              # (xairag) qdrant | postgres
    qdrant_path: str = ""                # (xairag) empty = 'scawa_rag' next to the cache
    qdrant_url: str = ""                # (xairag) a Qdrant server, as an alternative to the path
    db_path: str = ""                    # (xaiurag) store file; empty = next to the cache
    collezione: str = "scawa_navigazione"
    dimensione: int = 1024              # must match the embedder
    k: int = 4

    # --- Model endpoints (embedding + reranking). ----------------------------
    # xaiscawa does NOT implement these models: it holds only the CONFIGURATION of
    # the endpoint and passes it to the RAG component, which implements them. With
    # provider **xaiurag** these keys build its `OpenAIEmbedder`/`RerankClient`
    # (HTTP, in C++): memory self-configured from config alone, without injecting
    # anything (empty `emb_url` → xaiurag uses its built-in `LocalEmbedder`). With
    # provider **xairag** the embedder must instead be INJECTED into the Navigatore
    # (xairag does not build it): there these keys are not used. `dimensione` must
    # match the embedding model; `emb_modello` is the name passed to the endpoint.
    emb_url: str = ""                    # /embeddings endpoint (OpenAI-compat); empty = LocalEmbedder (xaiurag)
    emb_modello: str = ""               # name of the embedding model at the endpoint
    emb_api_key: str = ""                # Bearer token of the embedding endpoint, if needed
    emb_timeout: float = 30.0            # HTTP timeout of the endpoints (embed and rerank)
    # Reranking, optional (xaiurag only, via `RerankClient`): if `rerank_url` is set,
    # `MemoriaRag.cerca` reorders the vector results with this model. Empty = no
    # rerank (vector similarity only).
    rerank_url: str = ""                 # reranking endpoint (OpenAI-compat); empty = no rerank
    rerank_modello: str = ""             # name of the reranking model at the endpoint
    rerank_api_key: str = ""             # Bearer token of the reranking endpoint, if needed
    rerank_path: str = "/rerank"         # path of the reranking endpoint


@dataclass
class ConfigScawa:
    """The parameters of a scawa navigation run. Defaults = those of the old
    `impostazioni.py`. Build it however you like, or with `da_env()`."""

    # Navigation run (read by scawa_actor/navigatore). PERMISSIVE defaults: the
    # heuristic model drives navigation with an ample budget (more steps, more target
    # pages per run), to find more content.
    max_passi: int = 8
    max_risultati: int = 3
    tempo_massimo: float = 0.0
    thinking: bool = False
    timeout: float = 45.0

    # Parallelism of `naviga_multi`: how many starting points to open together. Each
    # starting point is independent (its own session); cache/contexts/registry are
    # thread-safe. 1 = sequential (historical behavior); <=0 = automatic (a prudent
    # number from the machine's cores). The real ceiling stays the number of starting
    # points. Mind the load on the injected LLM client: more threads = more calls in
    # flight together.
    max_thread: int = 1

    # Virtual browser (browser.py). Permissive defaults: more followable links.
    delay_min: float = 1.0
    delay_max: float = 3.0
    max_caratteri_blocco: int = 2000
    max_link: int = 250
    max_risorse: int = 100

    # Profile/identity (profili.py).
    profilo: str = "firefox"
    user_agent: str = ""
    lingua: str = "it-IT,it;q=0.9,en;q=0.8"

    # Disk cache (cache.py). Empty cache_cartella = default next to the package.
    cache_abilitata: bool = True
    cache_cartella: str = ""
    cache_ttl_min: int = 1440
    cache_max_voci: int = 500

    # Navigation registry (registro.py). registro_max = 0 → no pruning: the history
    # of the runs accumulates in full ("no deletions" policy).
    registro: bool = True
    registro_max: int = 0

    # Sources: hand-curated files (fonti.py), read-only. The only domain filter is
    # the blacklist: no whitelist, navigation goes everywhere except the forbidden
    # domains (the SSRF check stays downstream, in the app's fetcher).
    fonti_cartella: str = ""
    entries_file: str = ""
    blacklist_file: str = ""

    # Per-domain context notes (contesti.py). contesti_max = 0 → no ceiling: the
    # notes/recipes accumulate in full ("no deletions" policy).
    contesti_max: int = 0

    # Internal navigation RAG (rag.py), grouped in a dedicated sub-object
    # (`ConfigRagScawa`) for cohesion: provider, persistence and parameters are
    # together, and it is immediately clear which keys are for xairag and which for
    # xaiurag. The old flat `rag_*` remain readable via the bridge properties below.
    rag: ConfigRagScawa = field(default_factory=ConfigRagScawa)

    # --- Read-only bridges towards the old flat `rag_*` names. ------------------
    # No known consumer writes them; they serve to avoid breaking any code that still
    # reads `config.rag_provider` etc. (deprecated: prefer `config.rag.*`).
    @property
    def rag_attivo(self) -> bool: return self.rag.attivo

    @property
    def rag_provider(self) -> str: return self.rag.provider

    @property
    def rag_backend(self) -> str: return self.rag.backend

    @property
    def rag_qdrant_path(self) -> str: return self.rag.qdrant_path

    @property
    def rag_qdrant_url(self) -> str: return self.rag.qdrant_url

    @property
    def rag_db_path(self) -> str: return self.rag.db_path

    @property
    def rag_collezione(self) -> str: return self.rag.collezione

    @property
    def rag_dimensione(self) -> int: return self.rag.dimensione

    @property
    def rag_k(self) -> int: return self.rag.k

    @property
    def rag_emb_modello(self) -> str: return self.rag.emb_modello

    @classmethod
    def da_env(cls, prefisso: str = "ASCR_ACTOR_SCAWA_") -> "ConfigScawa":
        """Builds the config by reading the same keys as the old project
        (`ASCR_ACTOR_SCAWA_*`) from the environment. A convenience for an app that
        has already populated `os.environ` from its config.json; the app remains free
        to build `ConfigScawa(...)` by hand without touching the environment."""
        p = prefisso
        return cls(
            max_passi=_env_int(p + "MAX_PASSI", 8),
            max_risultati=_env_int(p + "MAX_RISULTATI", 3),
            tempo_massimo=_env_float(p + "TEMPO_MASSIMO", 0.0),
            thinking=_env_bool(p + "THINKING", False),
            timeout=_env_float(p + "TIMEOUT", 45.0),
            max_thread=_env_int(p + "MAX_THREAD", 1),
            delay_min=_env_float(p + "DELAY_MIN", 1.0),
            delay_max=_env_float(p + "DELAY_MAX", 3.0),
            max_caratteri_blocco=_env_int(p + "MAX_CARATTERI_BLOCCO", 2000),
            max_link=_env_int(p + "MAX_LINK", 250),
            max_risorse=_env_int(p + "MAX_RISORSE", 100),
            profilo=_env_str(p + "PROFILO", "firefox").lower(),
            user_agent=_env_str(p + "USER_AGENT", ""),
            lingua=_env_str(p + "LINGUA", "it-IT,it;q=0.9,en;q=0.8"),
            cache_abilitata=_env_bool(p + "CACHE_ABILITATA", True),
            cache_cartella=_env_str(p + "CACHE_CARTELLA", ""),
            cache_ttl_min=_env_int(p + "CACHE_TTL_MIN", 1440),
            cache_max_voci=_env_int(p + "CACHE_MAX_VOCI", 500),
            registro=_env_bool(p + "REGISTRO", True),
            registro_max=_env_int(p + "REGISTRO_MAX", 0),
            fonti_cartella=_env_str(p + "FONTI_CARTELLA", ""),
            entries_file=_env_str(p + "ENTRIES_FILE", ""),
            blacklist_file=_env_str(p + "BLACKLIST_FILE", ""),
            contesti_max=_env_int(p + "CONTESTI_MAX", 0),
            rag=ConfigRagScawa(
                attivo=_env_bool(p + "RAG_ATTIVO", True),
                provider=_env_str(p + "RAG_PROVIDER", "xairag").lower(),
                backend=_env_str(p + "RAG_BACKEND", "qdrant").lower(),
                qdrant_path=_env_str(p + "RAG_QDRANT_PATH", ""),
                qdrant_url=_env_str(p + "RAG_QDRANT_URL", ""),
                db_path=_env_str(p + "RAG_DB_PATH", ""),
                collezione=_env_str(p + "RAG_COLLEZIONE", "scawa_navigazione"),
                dimensione=_env_int(p + "RAG_DIMENSIONE", 1024),
                k=_env_int(p + "RAG_K", 4),
                emb_url=_env_str(p + "RAG_EMB_URL", ""),
                emb_modello=_env_str(p + "RAG_EMB_MODELLO", ""),
                emb_api_key=_env_str(p + "RAG_EMB_API_KEY", ""),
                emb_timeout=_env_float(p + "RAG_EMB_TIMEOUT", 30.0),
                rerank_url=_env_str(p + "RAG_RERANK_URL", ""),
                rerank_modello=_env_str(p + "RAG_RERANK_MODELLO", ""),
                rerank_api_key=_env_str(p + "RAG_RERANK_API_KEY", ""),
                rerank_path=_env_str(p + "RAG_RERANK_PATH", "/rerank"),
            ),
        )


# The process's active config. The app sets it once (`imposta_config`); the library
# modules read it with `config_attiva()`. Without it, the defaults apply.
_attiva: ConfigScawa = ConfigScawa()


def imposta_config(config: ConfigScawa) -> None:
    """Sets the active config for the process. Call it once at app startup, before
    using scawa."""
    global _attiva
    _attiva = config


def config_attiva() -> ConfigScawa:
    """The active config (default if the app has not set one)."""
    return _attiva
