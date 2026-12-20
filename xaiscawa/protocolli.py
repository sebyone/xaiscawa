"""The interfaces the host app injects into xaiscawa.

xaiscawa knows neither the models layer (`aicommons.modelli`) nor the app's
network stack: it receives them as **protocols**. This keeps the package pure and
replaceable — in tests fakes are injected, in production the real adapters.
"""

from __future__ import annotations

from typing import Callable, Protocol, runtime_checkable


@runtime_checkable
class ClientLLM(Protocol):
    """The «brain» that steers the navigation. The only method used is `testo`:
    it receives the messages (role/content), a constrained JSON schema, and returns
    a string (typically the JSON conforming to the schema). It is implemented, for
    example, by `aicommons.modelli.chat.ClientChat`.

    Signature deliberately identical to that of `ClientChat.testo`, so a real
    client satisfies the protocol without a wrapper."""

    def testo(self, messaggi: list, schema: dict | None = None,
              timeout: float | None = None, pensiero: bool | None = None,
              **extra) -> str:
        ...


# The fetcher: given a URL (and, optionally, the data of a POST), returns
# (http_status, html) or None on error. It is the point where the app can inject
# JS rendering (crawl4ai) or the robust fetcher of `aicommons.rete`; without
# injection, xaiscawa uses the bundled native fetcher (`fetcher.scarica_html`).
Fetch = Callable[..., "tuple[int, str] | None"]


@runtime_checkable
class Embedder(Protocol):
    """The embedding computer for the internal navigation RAG (`rag.py`). The app
    injects it (xaiscawa does not know the models layer); without it, the RAG stays
    inert. Signature identical to that of `xairag`'s `Embedder`, so a real embedder
    satisfies both protocols without a wrapper."""

    def embed(self, testi: list[str]) -> list[list[float]]:
        """The vectors of a list of texts (same order)."""
        ...

    def uno(self, testo: str) -> list[float]:
        """The vector of a single text."""
        ...
