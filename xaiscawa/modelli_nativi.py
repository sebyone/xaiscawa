"""Native embedder and reranker: OpenAI-compatible HTTP clients, stdlib only.

They let **xaiscawa** *self-build* the RAG models from the configuration
parameters (`ConfigRagScawa.emb_*` / `rerank_*`) when the app does not inject them
— and in particular for the **xairag** provider, which (unlike xaiurag) does NOT
know how to build them itself: it requires them injected. With these, xaiscawa
offers *both* providers the same choice: injection, or self-construction from
config.

Pure: **no** dependency beyond the stdlib. xaiscawa does not import the app's model
layer (`aicommons.modelli`), so it stays a self-contained package; these clients
replicate the shape of `aicommons.modelli.ClientEmbed`/`ClientReranker`
(OpenAI-compatible `/embeddings` and `/rerank` endpoints).

Implemented protocols, chosen to match what the consumers expect, with no wrapper:

- `EmbedderNativo` → `.embed(list[str]) -> list[list[float]]`, `.uno(str)`: it is
  xaiscawa's **and** xairag's `Embedder` protocol (identical signatures). The
  vectors are **L2-normalized**, consistent with `ClientEmbed` and with
  `ConfigRag.metrica` "cosine" (cosine is a dot product).
- `RerankerNativo` → `.ordina(query, candidati, top_k) -> list[(indice, score)]`:
  it is **xairag**'s `Reranker` protocol. (xaiurag has its own C++ `RerankClient`
  with a different signature: for that provider this is not used, xaiurag builds it.)

Unlike the native fetcher, the URLs do **not come from the web**: they are service
endpoints the app configures (often on internal hosts), so the private-IP SSRF
block does NOT apply. Only http/https, a timeout and a byte cap on the response
remain.
"""

from __future__ import annotations

import http.client
import json
import logging
import math
import ssl
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

_TIMEOUT_DEFAULT = 30.0
_BYTE_MAX = 16_000_000   # embedding responses: many float vectors, generous cap


def _normalizza(vettore: list[float]) -> list[float]:
    """L2 normalization (like aicommons.modelli.*), so cosine similarity is a dot
    product and the scores match the other client."""
    norma = math.sqrt(sum(x * x for x in vettore)) or 1.0
    return [x / norma for x in vettore]


def _post_json(url: str, corpo: dict, intestazioni: dict, timeout: float) -> dict:
    """POST JSON to a service endpoint using only the stdlib. http/https only,
    byte cap and timeout. Returns the decoded JSON (dict). Raises on error."""
    parti = urlsplit(url)
    if parti.scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme: {parti.scheme!r}")
    host = parti.hostname or ""
    porta = parti.port or (443 if parti.scheme == "https" else 80)
    percorso = parti.path or "/"
    if parti.query:
        percorso += "?" + parti.query
    dati = json.dumps(corpo).encode("utf-8")
    if parti.scheme == "https":
        conn = http.client.HTTPSConnection(host, porta, timeout=timeout,
                                           context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(host, porta, timeout=timeout)
    try:
        conn.request("POST", percorso, body=dati, headers=intestazioni)
        resp = conn.getresponse()
        grezzo = resp.read(_BYTE_MAX + 1)
        if len(grezzo) > _BYTE_MAX:
            raise RuntimeError("response over the byte cap")
        if resp.status >= 400:
            raise RuntimeError(f"HTTP {resp.status}: "
                               f"{grezzo[:200].decode('utf-8', 'replace')}")
        try:
            risposta = json.loads(grezzo.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise RuntimeError(f"non-JSON response ({e})") from None
        if not isinstance(risposta, dict):
            raise RuntimeError("JSON response is not an object")
        return risposta
    finally:
        conn.close()


def _intestazioni(api_key: str) -> dict:
    h = {"Accept": "application/json", "Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    return h


class EmbedderNativo:
    """OpenAI-compatible HTTP embedder (`POST {url}/embeddings`), stdlib only.
    Implements xaiscawa's and xairag's `Embedder` protocol (`.embed`/`.uno`)."""

    def __init__(self, url: str, modello: str, *, api_key: str = "",
                 timeout: float = _TIMEOUT_DEFAULT) -> None:
        if not url:
            raise ValueError("EmbedderNativo: embedder URL not configured "
                             "(ConfigRagScawa.emb_url)")
        if not modello:
            raise ValueError("EmbedderNativo: embedder model not configured "
                             "(ConfigRagScawa.emb_modello)")
        self._url = url.rstrip("/") + "/embeddings"
        self._modello = modello
        self._timeout = float(timeout) if timeout and timeout > 0 else _TIMEOUT_DEFAULT
        self._intestazioni = _intestazioni(api_key)

    def embed(self, testi: list[str]) -> list[list[float]]:
        """The (L2) vectors of a list of texts, in the same order. Empty list for
        empty input. Raises if the endpoint responds badly: the caller
        (`MemoriaRag`) handles the exception by rendering the memory inert."""
        testi = list(testi)
        if not testi:
            return []
        risposta = _post_json(self._url, {"model": self._modello, "input": testi},
                              self._intestazioni, self._timeout)
        dati = risposta.get("data") or []
        return [_normalizza(d.get("embedding") or []) for d in dati]

    def uno(self, testo: str) -> list[float]:
        """The (L2) vector of a single text."""
        vettori = self.embed([testo])
        return vettori[0] if vettori else []


class RerankerNativo:
    """OpenAI-compatible HTTP reranker (`POST {url}{path}`), stdlib only. Implements
    **xairag**'s `Reranker` protocol (`.ordina(query, candidati, top_k)`)."""

    def __init__(self, url: str, modello: str, *, api_key: str = "",
                 path: str = "/rerank", timeout: float = _TIMEOUT_DEFAULT) -> None:
        if not url:
            raise ValueError("RerankerNativo: reranker URL not configured "
                             "(ConfigRagScawa.rerank_url)")
        if not modello:
            raise ValueError("RerankerNativo: reranker model not configured "
                             "(ConfigRagScawa.rerank_modello)")
        self._url = url.rstrip("/") + (path or "/rerank")
        self._modello = modello
        self._timeout = float(timeout) if timeout and timeout > 0 else _TIMEOUT_DEFAULT
        self._intestazioni = _intestazioni(api_key)

    def ordina(self, query: str, candidati: list[str],
               top_k: int | None = None) -> list[tuple[int, float]]:
        """[(index into `candidati`, score)], from most relevant. Empty list for
        empty input. Raises on an endpoint error (the caller decides the fallback)."""
        candidati = list(candidati)
        if not candidati:
            return []
        corpo = {"model": self._modello, "query": query, "documents": candidati}
        if top_k:
            corpo["top_n"] = top_k
        risposta = _post_json(self._url, corpo, self._intestazioni, self._timeout)
        risultati = risposta.get("results") or []
        coppie = [(r.get("index"), r.get("relevance_score", r.get("score", 0.0)))
                  for r in risultati
                  if isinstance(r, dict) and r.get("index") is not None]
        coppie.sort(key=lambda c: -c[1])
        return [(int(i), float(s)) for i, s in coppie]
