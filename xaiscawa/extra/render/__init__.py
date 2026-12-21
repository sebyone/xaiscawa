"""Optional **render-on-miss** fetch adapter backed by Playwright.

xaiscawa's bundled fetcher (`fetcher.scarica_html`) reads only the HTML the server
delivers; a client-rendered (SPA / JS-only) page comes back with no extractable
content. This adapter wraps a cheap inner fetch and, **only when that inner fetch
yields an empty page**, re-fetches the URL in a real headless browser (Chromium via
Playwright), waits for the DOM to settle and returns the *rendered* HTML. Pages that
already arrive server-rendered never pay the browser cost ("cheap-first,
render-on-miss").

It is an **optional extra** (`pip install "xaiscawa[render]"` → `playwright`, then
`playwright install chromium`). Nothing here is imported at package import time:
Playwright is imported lazily inside the call, so the module loads even when the
extra is absent — in which case the adapter transparently degrades to the inner
fetch (and logs once).

Injected like any other fetcher::

    from xaiscawa import Navigatore
    from xaiscawa.extra.render import FetchRenderOnMiss

    nav = Navigatore(client_llm=cliente, fetch=FetchRenderOnMiss())

The adapter is a plain `Fetch` callable `(url, timeout, dati=None) -> (stato, html)
| None`, so it drops into `Navigatore(fetch=...)` / `SessioneScawa(fetch=...)`.

**Security.** A headless browser bypasses the stdlib fetcher's IP-pin / SSRF guard,
so this adapter **re-checks the host** before rendering: a URL whose host resolves
only to a private / loopback / link-local / reserved address is refused (it falls
back to the inner fetch, which refuses it too). Keep any `Fonti` blacklist in the
navigator as usual — this is transport-level defence, not a replacement for it.
"""
from __future__ import annotations

import logging
from urllib.parse import urlsplit

from xaiscawa import fetcher as _fetcher
from xaiscawa.estrattore import estrai

logger = logging.getLogger(__name__)

# One-time notice when the extra is missing, so a run does not spam the log.
_avvisato_mancante = False


def _fetch_nativo(url: str, timeout: float, dati: dict | None = None):
    """The default inner fetch: the bundled stdlib fetcher."""
    return _fetcher.scarica_html(url, int(timeout), dati=dati)


def _pagina_vuota(html: str, url: str, stato: int) -> bool:
    """True if the extractor finds no usable content in `html` — the same signal that
    produces the «vus» "JS-only / empty" warning: no content blocks, no links and no
    forms. That is when a browser render is worth its cost."""
    try:
        p = estrai(html or "", url, stato)
    except Exception:  # noqa: BLE001 - a parse failure is itself an "empty" result
        return True
    return not p.blocchi and not p.link and not p.moduli


def _host_pubblico(url: str) -> bool:
    """Re-apply the fetcher's SSRF host check before handing the URL to a browser.
    True only if the host resolves to at least one public address."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    if not host:
        return False
    return _fetcher._risolvi_pubblico(host) is not None


class FetchRenderOnMiss:
    """A `Fetch` adapter: try the inner fetch, render with Playwright only on a miss.

    Parameters
    ----------
    inner:
        The cheap fetch tried first. Default: the bundled stdlib fetcher. Any
        `(url, timeout, dati=None) -> (stato, html) | None` works (e.g. an httpx-based
        one), so render-on-miss can sit on top of a better HTTP client too.
    renderizza_su_vuoto:
        Render when the inner fetch SUCCEEDS but the page is empty/JS-only. Default
        True — this is the point of the adapter.
    renderizza_su_errore:
        Also render when the inner fetch returns None (network error / refused).
        Default False, so a genuine failure is not masked by a browser attempt.
    attesa:
        Playwright `wait_until` for navigation: "networkidle" (default, waits for the
        network to go quiet — best for SPAs) or "load" / "domcontentloaded" (faster).
    attesa_extra_ms:
        Extra settle time after navigation, in milliseconds (default 0).
    browser_timeout_extra:
        Seconds added to the per-call timeout as the browser launch/navigation budget
        (default 10): rendering is slower than a plain GET.
    """

    def __init__(self, inner=None, *, renderizza_su_vuoto: bool = True,
                 renderizza_su_errore: bool = False, attesa: str = "networkidle",
                 attesa_extra_ms: int = 0, browser_timeout_extra: float = 10.0) -> None:
        self.inner = inner or _fetch_nativo
        self.renderizza_su_vuoto = bool(renderizza_su_vuoto)
        self.renderizza_su_errore = bool(renderizza_su_errore)
        self.attesa = attesa
        self.attesa_extra_ms = int(attesa_extra_ms)
        self.browser_timeout_extra = float(browser_timeout_extra)

    # -- the Fetch contract ---------------------------------------------------

    def __call__(self, url: str, timeout: float, dati: dict | None = None):
        # A POST (form submission) is an action, not a render-on-miss read: delegate
        # it to the inner fetch untouched.
        if dati is not None:
            return self._inner(url, timeout, dati)

        esito = self._inner(url, timeout, None)
        if esito is None:
            if self.renderizza_su_errore and self.disponibile():
                reso = self._renderizza(url, timeout)
                if reso is not None:
                    return reso
            return esito

        stato, html = esito
        # Only render a 2xx/3xx page that came back empty; don't try to "render" an
        # error page.
        if (self.renderizza_su_vuoto and stato < 400
                and _pagina_vuota(html, url, stato) and self.disponibile()):
            reso = self._renderizza(url, timeout)
            if reso is not None:
                logger.info("xaiscawa.render: rendered JS page %s (inner was empty)", url)
                return reso
        return esito

    # -- helpers --------------------------------------------------------------

    def _inner(self, url, timeout, dati):
        try:
            return self.inner(url, timeout, dati)
        except TypeError:
            # An inner fetch with the 2-arg signature (url, timeout).
            return self.inner(url, timeout)

    @staticmethod
    def disponibile() -> bool:
        """True if Playwright is importable. Logs once when it is not, so a run with
        the adapter but without the extra degrades quietly to the inner fetch."""
        global _avvisato_mancante
        try:
            import playwright.sync_api  # noqa: F401
            return True
        except Exception:  # noqa: BLE001 - absent or broken install → degrade
            if not _avvisato_mancante:
                _avvisato_mancante = True
                logger.info(
                    "xaiscawa.render: Playwright not available; render-on-miss is "
                    "inert (install the 'render' extra and run "
                    "`playwright install chromium`). Falling back to the inner fetch.")
            return False

    def _renderizza(self, url: str, timeout: float):
        """Render `url` in headless Chromium and return (stato, html), or None on any
        failure (the caller then keeps the inner result). Refuses non-public hosts."""
        if urlsplit(url).scheme not in ("http", "https"):
            return None
        if not _host_pubblico(url):
            logger.info("xaiscawa.render: refusing to render non-public host (%s)", url)
            return None
        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
        except Exception:  # noqa: BLE001
            return None

        nav_timeout_ms = int((float(timeout) + self.browser_timeout_extra) * 1000)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    pagina = browser.new_page()
                    try:
                        risposta = pagina.goto(url, wait_until=self.attesa,
                                               timeout=nav_timeout_ms)
                    except PWTimeout:
                        # Navigation did not fully settle; take whatever rendered.
                        risposta = None
                    if self.attesa_extra_ms:
                        pagina.wait_for_timeout(self.attesa_extra_ms)
                    html = pagina.content()
                    stato = risposta.status if risposta is not None else 200
                    return stato, html
                finally:
                    browser.close()
        except Exception:  # noqa: BLE001 - any render failure → fall back
            logger.info("xaiscawa.render: render of %s failed", url, exc_info=True)
            return None


# A ready-to-use instance with the defaults, for the common case.
fetch_render_on_miss = FetchRenderOnMiss()
