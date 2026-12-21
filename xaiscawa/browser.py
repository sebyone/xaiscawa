"""The virtual browser: navigation session (open/go/history).

A `SessioneScawa` is a "tab" of the virtual browser, with its own history and the
current page. `apri(url)` downloads and extracts; `vai(n)` follows link `n` of the
current page; `indietro`/`ricarica` navigate the history. It mirrors
`core/browser.ts`, reduced to what the actor needs (no HTTP server, no remote
sessions: the session lives in the process, for one navigation run).

The **fetch engine** is the one from aiscraper: the headless-browser fetcher
(crawl4ai) is tried for JS rendering, otherwise the native fetcher
(Scrapling/urllib). In both cases the HTML passes through the SSRF protections of
`aicommons.rete`. Extraction is identical whatever engine rendered the HTML.
"""

from __future__ import annotations

import logging
import random
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from xaiscawa import fetcher as _fetcher
from xaiscawa.cache import cache as _cache
from xaiscawa.config import config_attiva
from xaiscawa.estrattore import estrai
from xaiscawa.fonti import Fonti
from xaiscawa.tipi import PaginaEstratta
from xaiscawa.tipi import host_di as _dominio
from xaiscawa.validatore import applica_validatore

logger = logging.getLogger(__name__)


def _fetch_html(url: str, timeout: float,
                dati: dict | None = None) -> tuple[int, str] | None:
    """The DEFAULT fetcher: the native fetcher bundled in xaiscawa (stdlib, with
    basic SSRF protections). It is used only if the app does not inject its own
    `fetch` into `SessioneScawa(fetch=...)`.

    An app that wants JS rendering (crawl4ai) or a more robust network fetcher
    passes it as `fetch`: the crawl4ai-vs-native logic that in the old project lived
    here now lives in the app's adapter, where it has access to its actors."""
    return _fetcher.scarica_html(url, int(timeout), dati=dati)


class SessioneScawa:
    """A tab of the virtual browser: history + current page.

    It uses the filesystem cache (it does not reopen the same URL within the TTL),
    the extraction limits and the browser profile from the configuration, and the
    domain filter of `Fonti` (blacklist): a `vai` towards a forbidden domain is
    refused."""

    def __init__(self, timeout: float = 25.0, *, max_link: int | None = None,
                 max_risorse: int | None = None,
                 max_caratteri_blocco: int | None = None, fetch=None,
                 fonti: Fonti | None = None, usa_cache: bool = True,
                 validatore=None) -> None:
        cfg = config_attiva()
        self.timeout = timeout
        self.max_link = max_link if max_link is not None else cfg.max_link
        self.max_risorse = (max_risorse if max_risorse is not None
                            else cfg.max_risorse)
        self.max_caratteri_blocco = (max_caratteri_blocco if max_caratteri_blocco
                                     is not None else cfg.max_caratteri_blocco)
        self._fetch = fetch or _fetch_html
        self._fonti = fonti if fonti is not None else Fonti()
        self._usa_cache = usa_cache
        # Optional content-policy gate (GDPR/security/ethics). Inert when None: the
        # page passes unchanged. Applied after extraction, before caching/rendering,
        # so redactions/blocks affect the «vus», the cache and the log alike.
        self._validatore = validatore
        self.cronologia: list[str] = []
        self.posizione = -1
        self.corrente: PaginaEstratta | None = None
        # Per-domain throttle: the last domain actually contacted (real fetch, not a
        # cache hit). Before contacting it again, it waits between MIN and MAX.
        self._ultimo_dominio = ""

    # -- navigazione ----------------------------------------------------------

    def apri(self, url: str) -> PaginaEstratta | None:
        """Opens `url`, extracts it and puts it at the top of the history. Respects
        the domain filter (blacklist): a url in the blacklist is not opened."""
        if not self._fonti.ammesso(url):
            logger.info("scawa: %s not allowed (blacklist)", url)
            return None
        pagina = self._carica(url)
        if pagina is None:
            return None
        del self.cronologia[self.posizione + 1:]
        self.cronologia.append(pagina.url)
        self.posizione = len(self.cronologia) - 1
        self.corrente = pagina
        return pagina

    def vai(self, n: int) -> PaginaEstratta | None:
        """Follows navigable link `n` of the current page (1-based). A link towards a
        domain forbidden by the blacklist is refused (`apri` does that)."""
        if self.corrente is None:
            return None
        for link in self.corrente.link:
            if link.n == n:
                return self.apri(link.url)
        logger.info("scawa: link %s does not exist in the current page", n)
        return None

    def _modulo(self, n: int):
        """Form number `n` of the current page, or None."""
        if self.corrente is None:
            return None
        for m in self.corrente.moduli:
            if m.n == n:
                return m
        return None

    def compila(self, n: int, valori: dict[str, str]) -> bool:
        """Sets the values of the fields of form `n` (VUS/1.1). `valori` is a
        field-name → value map. Unknown names are ignored (a warning is left in the
        log). Returns True if the form exists."""
        m = self._modulo(n)
        if m is None:
            logger.info("scawa: form %s does not exist in the current page", n)
            return False
        noti = {c.nome: c for c in m.campi}
        for nome, valore in (valori or {}).items():
            campo = noti.get(nome)
            if campo is None:
                logger.info("scawa: field '%s' not in form %s, ignored", nome, n)
                continue
            campo.valore = str(valore)
        return True

    def invia(self, n: int, valori: dict[str, str] | None = None) -> PaginaEstratta | None:
        """Submits form `n` (VUS/1.1): submit. If `valori` is given, it fills those
        fields first. With the GET method it builds the query on the action URL; with
        POST it sends the fields as the body. The resulting page becomes the current
        one. A disallowed action URL (blacklist) is not submitted."""
        if valori:
            self.compila(n, valori)
        m = self._modulo(n)
        if m is None:
            logger.info("scawa: form %s does not exist, not submitting", n)
            return None
        coppie = [(c.nome, c.valore) for c in m.campi
                  if c.nome and c.tipo not in ("submit", "button", "reset", "image")]
        if m.metodo == "post":
            url = m.azione
            dati = {k: v for k, v in coppie}
        else:
            # GET: the fields become the query string, merging with the action's query.
            pezzi = urlsplit(m.azione)
            base = [(k, v) for k, v in parse_qsl(pezzi.query, keep_blank_values=True)
                    if k not in {k2 for k2, _ in coppie}]
            query = urlencode(base + coppie, doseq=True)
            url = urlunsplit((pezzi.scheme, pezzi.netloc, pezzi.path, query,
                              pezzi.fragment))
            dati = None
        if not self._fonti.ammesso(url):
            logger.info("scawa: action of form %s not allowed: %s", n, url)
            return None
        pagina = self._carica(url, dati=dati)
        if pagina is None:
            return None
        del self.cronologia[self.posizione + 1:]
        self.cronologia.append(pagina.url)
        self.posizione = len(self.cronologia) - 1
        self.corrente = pagina
        return pagina

    def indietro(self) -> PaginaEstratta | None:
        if self.posizione <= 0:
            return None
        self.posizione -= 1
        self.corrente = self._carica(self.cronologia[self.posizione])
        return self.corrente

    def ricarica(self) -> PaginaEstratta | None:
        if self.corrente is None:
            return None
        return self._carica(self.corrente.url)

    # -- interno --------------------------------------------------------------

    def _carica(self, url: str, dati: dict | None = None) -> PaginaEstratta | None:
        # Submitting a form (POST, or GET with data in the query) is not served from
        # cache: it is an action, not a re-read.
        if dati is None and self._usa_cache:
            in_cache = _cache.leggi(url)
            if in_cache is not None:
                return in_cache  # from cache: no contact, no wait
        self._attendi_dominio(url)
        esito = self._invoca_fetch(url, dati)
        if esito is None:
            return None
        stato, html = esito
        if stato >= 400:
            logger.info("scawa: %s HTTP %d, not reading it", url, stato)
            return None
        pagina = estrai(html, url, stato,
                        max_caratteri_blocco=self.max_caratteri_blocco,
                        max_link=self.max_link, max_risorse=self.max_risorse)
        # Content-policy gate: redact or block BEFORE the page is cached or rendered.
        if self._validatore is not None:
            pagina = applica_validatore(self._validatore, pagina)
            if pagina is None:
                logger.info("scawa: %s blocked by the content validator (policy)", url)
                self._ultimo_dominio = _dominio(url)
                return None
        if dati is None and self._usa_cache:
            _cache.scrivi(pagina)
        self._ultimo_dominio = _dominio(url)
        return pagina

    def _invoca_fetch(self, url: str, dati: dict | None):
        """Calls the fetcher. Passes `dati` (POST) if the fetcher accepts it; a
        fetcher injected in tests may have the two-argument signature
        `(url, timeout)`, in which case it is called again without `dati`."""
        if dati is None:
            return self._fetch(url, self.timeout)
        try:
            return self._fetch(url, self.timeout, dati)
        except TypeError:
            return self._fetch(url, self.timeout)

    def _attendi_dominio(self, url: str) -> None:
        """Courtesy towards a domain: if the next fetch is on the SAME domain as the
        previous real contact, it waits a random time between DELAY_MIN and DELAY_MAX
        (seconds). A different domain does not wait. 0/0 = never."""
        dominio = _dominio(url)
        if not dominio or dominio != self._ultimo_dominio:
            return
        cfg = config_attiva()
        lo = max(0.0, cfg.delay_min)
        hi = max(lo, cfg.delay_max)
        if hi <= 0.0:
            return
        attesa = random.uniform(lo, hi)
        logger.debug("scawa: waiting %.1fs before contacting %s again", attesa, dominio)
        time.sleep(attesa)

    def _html_corrente(self) -> str | None:
        """The raw HTML of the current page (for the readers in pagine.py). It is
        reloaded from the network: scawa keeps the model, not the original HTML."""
        if self.corrente is None:
            return None
        esito = self._fetch(self.corrente.url, self.timeout)
        return esito[1] if esito and esito[0] < 400 else None


class Browser:
    """Minimal session factory (for symmetry with the original; here one session per
    actor navigation run)."""

    def __init__(self, timeout: float = 25.0, **kw) -> None:
        self._timeout = timeout
        self._kw = kw

    def sessione(self) -> SessioneScawa:
        return SessioneScawa(self._timeout, **self._kw)
