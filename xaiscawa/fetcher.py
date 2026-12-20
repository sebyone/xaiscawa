"""The bundled native fetcher: downloads a page using only the standard library.

It is xaiscawa's default when the app does not inject its own `fetch`: it makes
the package usable stand-alone. A serious app injects its own fetcher anyway (JS
rendering via crawl4ai, or the robust `aicommons.rete.scarica`) by passing it to
`SessioneScawa(fetch=...)` / `Navigatore(fetch=...)`.

Basic SSRF protections (the URLs come from the web; a link to 127.0.0.1 or
169.254.169.254 would read internal resources):
  * http/https only;
  * every host is resolved and **refused** if the IP is private, loopback,
    link-local, reserved or multicast — at every redirect hop, not only on the
    first URL;
  * the connection goes to the already-verified IP (pinned with a resolver
    function that returns only that address), so a DNS that changes its answer
    between the check and the connection (rebinding) cannot reach into the network;
  * byte and time caps; redirects followed by hand, with the same check.

No dependencies beyond the stdlib. It is not as robust as `aicommons.rete`: no
Scrapling, no robots.txt, no retries. It is a reasonable default, not a
replacement for the production fetcher.
"""

from __future__ import annotations

import http.client
import ipaddress
import logging
import socket
import ssl
from urllib.parse import urlsplit, urlunsplit

log = logging.getLogger(__name__)

_REDIRECT = (301, 302, 303, 307, 308)
_REDIRECT_MAX = 5
_BYTE_MAX = 3_000_000
_TIMEOUT_DEFAULT = 30
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/125.0 Safari/537.36")


def _ip_pubblico(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_link_local
                or a.is_reserved or a.is_multicast or a.is_unspecified)


def _risolvi_pubblico(host: str) -> str | None:
    """The first public address of `host`, or None if it has none (or does not
    resolve). The connection uses only this address, never re-resolving the host."""
    try:
        info = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return None
    for fam, _, _, _, sockaddr in info:
        ip = sockaddr[0]
        if _ip_pubblico(ip):
            return ip
    return None


def _connessione(scheme: str, ip: str, host: str, porta: int | None, timeout: int):
    """A connection to the verified IP (not to the host), with SNI/Host = the real host."""
    if scheme == "https":
        ctx = ssl.create_default_context()
        return http.client.HTTPSConnection(
            ip, port=porta or 443, timeout=timeout, context=ctx,
            server_hostname=host)
    return http.client.HTTPConnection(ip, port=porta or 80, timeout=timeout)


def scarica_html(url: str, timeout: int = _TIMEOUT_DEFAULT,
                 dati: dict | None = None,
                 intestazioni: dict | None = None) -> tuple[int, str] | None:
    """(status, HTML) of `url`, or None on error. With `dati` it is a POST
    (application/x-www-form-urlencoded); without it, a GET. Follows up to
    `_REDIRECT_MAX` redirects, re-checking each hop. Signature compatible with the
    injectable `Fetch` callback (`(url, timeout, dati=None)`)."""
    corrente = url
    metodo = "POST" if dati else "GET"
    corpo = None
    testate = {"User-Agent": _UA, "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
               "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
    if intestazioni:
        testate.update(intestazioni)
    if dati:
        from urllib.parse import urlencode
        corpo = urlencode(dati).encode("utf-8")
        testate["Content-Type"] = "application/x-www-form-urlencoded"

    for _ in range(_REDIRECT_MAX + 1):
        pezzi = urlsplit(corrente)
        if pezzi.scheme not in ("http", "https"):
            log.info("xaiscawa.fetcher: non-http/https scheme refused (%s)", corrente)
            return None
        host = pezzi.hostname or ""
        ip = _risolvi_pubblico(host)
        if ip is None:
            log.info("xaiscawa.fetcher: host not public or not resolvable (%s)", host)
            return None
        conn = None
        try:
            conn = _connessione(pezzi.scheme, ip, host, pezzi.port, timeout)
            percorso = urlunsplit(("", "", pezzi.path or "/", pezzi.query, ""))
            conn.request(metodo, percorso, body=corpo,
                         headers={**testate, "Host": host})
            risp = conn.getresponse()
            stato = risp.status
            if stato in _REDIRECT:
                dove = risp.getheader("Location")
                if not dove:
                    return stato, ""
                # Resolve the relative redirect against the current URL, then
                # re-check (the loop repeats the SSRF check on the new host).
                from urllib.parse import urljoin
                corrente = urljoin(corrente, dove)
                metodo, corpo = "GET", None   # after a redirect we proceed with GET
                testate.pop("Content-Type", None)
                continue
            grezzo = risp.read(_BYTE_MAX + 1)
            if len(grezzo) > _BYTE_MAX:
                grezzo = grezzo[:_BYTE_MAX]
            tipo = (risp.getheader("Content-Type") or "").lower()
            cod = "utf-8"
            if "charset=" in tipo:
                cod = tipo.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
            try:
                html = grezzo.decode(cod, errors="replace")
            except LookupError:
                html = grezzo.decode("utf-8", errors="replace")
            return stato, html
        except (OSError, http.client.HTTPException, ssl.SSLError):
            log.info("xaiscawa.fetcher: download of %s failed", corrente, exc_info=True)
            return None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
    log.info("xaiscawa.fetcher: too many redirects for %s", url)
    return None
