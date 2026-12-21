"""Example **DLP content validator** over an HTTP policy service (optional `dlp`
extra).

This is a reference `ValidatoreContenuti` (see `xaiscawa/validatore.py`) that delegates
the policy decision to a **remote DLP / PII-classification / content-policy service**:
it sends the page's readable text to a configurable HTTP endpoint and applies the
service's verdict — **redact** the reported spans, **allow**, or **block** the page.
It is the production-shaped counterpart of the bundled regex gate: the real detection
lives in a service your compliance regime trusts, xaiscawa only enforces the result at
extraction time (before the page is cached, logged or shown to the model).

It is **provider-agnostic**: it speaks a small, documented JSON contract (below), so
you point it at your own DLP endpoint (or a thin shim in front of a vendor API such as
a cloud DLP / PII service). It introduces **no mandatory dependency** — it works on the
standard library — but the optional **`dlp` extra** installs `httpx` for pooled,
HTTP/2-capable requests, which the adapter uses automatically when present.

Wire contract
-------------
Request (POST, JSON)::

    {
      "text": "<the page's readable text>",
      "metadata": {"url": "<page url>", "lang": "<lang or null>"}
    }

Response (JSON) — the adapter accepts either shape::

    {"action": "allow"}                       # pass unchanged
    {"action": "block", "reason": "..."}      # drop the page (valida -> None)
    {"action": "redact",                      # mask the reported spans
     "findings": [{"text": "mario@ex.com", "type": "EMAIL"},
                  {"text": "+39 06 1234567", "type": "PHONE"}]}

If `action` is absent it is inferred: `findings` present → redact, else allow.

**Fail-closed.** Like every validator, if the service errors or times out the page is
**blocked** (the generic `applica_validatore` wrapper turns an exception into a block).
A DLP gate that cannot reach its service must not leak the content.

Usage::

    from xaiscawa import Navigatore
    from xaiscawa.extra.dlp import ValidatoreDLPHttp

    dlp = ValidatoreDLPHttp(
        endpoint="https://dlp.internal.example/v1/inspect",   # your service
        api_key="…",            # from YOUR secrets, not xaiscawa's config
        timeout=5.0,
    )
    nav = Navigatore(client_llm=cliente, validatore=dlp)

See `docs/xaiscawa-setup.md#configuring-the-content-validator` for the environment and
data-residency considerations (GDPR region, DPA, auditing of decisions not raw data).
"""
from __future__ import annotations

import http.client
import json
import logging
import ssl
from dataclasses import replace
from urllib.parse import urlsplit

from xaiscawa.tipi import BloccoContenuto, PaginaEstratta

logger = logging.getLogger(__name__)

_BYTE_MAX = 8_000_000     # cap on the service's JSON response


def _testo_pagina(pagina: PaginaEstratta) -> str:
    """The readable text sent to the DLP service: title, description, block text and
    list items. Links/forms are structural and not included in the policy text."""
    pezzi = [pagina.titolo or "", pagina.descrizione or ""]
    for b in pagina.blocchi:
        if b.testo:
            pezzi.append(b.testo)
        if b.voci:
            pezzi.extend(b.voci)
        for riga in b.righe:
            pezzi.extend(riga)
    return "\n".join(p for p in pezzi if p)


def _post_json_stdlib(url: str, corpo: dict, intestazioni: dict, timeout: float) -> dict:
    """POST JSON with the stdlib only (http/https, byte cap, timeout). Raises on error."""
    parti = urlsplit(url)
    if parti.scheme not in ("http", "https"):
        raise ValueError(f"unsupported scheme: {parti.scheme!r}")
    host = parti.hostname or ""
    porta = parti.port or (443 if parti.scheme == "https" else 80)
    percorso = (parti.path or "/") + (("?" + parti.query) if parti.query else "")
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
            raise RuntimeError("DLP response over the byte cap")
        if resp.status >= 400:
            raise RuntimeError(f"DLP HTTP {resp.status}: "
                               f"{grezzo[:200].decode('utf-8', 'replace')}")
        risposta = json.loads(grezzo.decode("utf-8"))
        if not isinstance(risposta, dict):
            raise RuntimeError("DLP JSON response is not an object")
        return risposta
    finally:
        conn.close()


def _post_json_httpx(url: str, corpo: dict, intestazioni: dict, timeout: float) -> dict:
    """POST JSON with httpx (pooled, HTTP/2-capable) — used when the `dlp` extra is
    installed. Same return/raise contract as the stdlib path."""
    import httpx
    r = httpx.post(url, json=corpo, headers=intestazioni, timeout=timeout)
    r.raise_for_status()
    risposta = r.json()
    if not isinstance(risposta, dict):
        raise RuntimeError("DLP JSON response is not an object")
    return risposta


def _httpx_disponibile() -> bool:
    try:
        import httpx  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


class ValidatoreDLPHttp:
    """A `ValidatoreContenuti` backed by a remote HTTP DLP/policy service.

    Parameters
    ----------
    endpoint:
        the service URL (http/https) that inspects text and returns a verdict.
    api_key:
        bearer token, sent as ``Authorization: Bearer …`` when set. Pass it from YOUR
        app's secrets — never store service keys in xaiscawa's config.
    timeout:
        per-request timeout (seconds). Remember the gate **fails closed**: a timeout
        blocks the page.
    sostituzione:
        replacement for each redacted span (default ``"[redatto]"``).
    intestazioni_extra:
        extra request headers (e.g. a tenant id), merged into the defaults.
    usa_httpx:
        None (default) → use httpx if the `dlp` extra is installed, else stdlib.
        True → require httpx (raises if absent). False → always stdlib.
    """

    def __init__(self, endpoint: str, *, api_key: str = "", timeout: float = 5.0,
                 sostituzione: str = "[redatto]",
                 intestazioni_extra: "dict | None" = None,
                 usa_httpx: "bool | None" = None) -> None:
        if not endpoint:
            raise ValueError("ValidatoreDLPHttp needs an endpoint URL")
        self.endpoint = endpoint
        self.api_key = api_key
        self.timeout = float(timeout)
        self.sostituzione = sostituzione
        self._intestazioni = {"Accept": "application/json",
                              "Content-Type": "application/json"}
        if api_key:
            self._intestazioni["Authorization"] = f"Bearer {api_key}"
        if intestazioni_extra:
            self._intestazioni.update(intestazioni_extra)
        if usa_httpx is True and not _httpx_disponibile():
            raise RuntimeError("usa_httpx=True but httpx is not installed "
                               "(install the 'dlp' extra)")
        self._usa_httpx = (_httpx_disponibile() if usa_httpx is None else usa_httpx)

    # -- the ValidatoreContenuti contract -------------------------------------

    def valida(self, pagina: PaginaEstratta) -> "PaginaEstratta | None":
        # No readable content (e.g. an empty / JS-only page): nothing to inspect, so
        # do not spend a service call. The title alone is not DLP-scanned.
        if not pagina.blocchi:
            return pagina
        testo = _testo_pagina(pagina)
        if not testo.strip():
            return pagina                                 # nothing to inspect
        corpo = {"text": testo,
                 "metadata": {"url": pagina.url, "lang": pagina.lingua}}
        risposta = self._invoca(corpo)                    # raises → fail-closed block
        azione = (risposta.get("action") or "").lower()
        findings = risposta.get("findings") or []
        if azione == "block" or risposta.get("block") is True:
            logger.info("xaiscawa.dlp: %s blocked by DLP policy (%s)", pagina.url,
                        risposta.get("reason") or "no reason")
            return None
        if azione == "allow" and not findings:
            return pagina
        if not findings:
            return pagina                                 # allow by default
        return self._redigi_pagina(pagina, findings)

    # -- helpers --------------------------------------------------------------

    def _invoca(self, corpo: dict) -> dict:
        poster = _post_json_httpx if self._usa_httpx else _post_json_stdlib
        return poster(self.endpoint, corpo, dict(self._intestazioni), self.timeout)

    def _spans(self, findings: list) -> list[str]:
        out = []
        for f in findings:
            if isinstance(f, dict):
                t = f.get("text")
            else:
                t = f
            if isinstance(t, str) and t:
                out.append(t)
        # Redact longer spans first so a short span does not break a longer overlap.
        return sorted(set(out), key=len, reverse=True)

    def _redigi_testo(self, testo: "str | None", spans: list[str]) -> "str | None":
        if not testo:
            return testo
        for s in spans:
            if s in testo:
                testo = testo.replace(s, self.sostituzione)
        return testo

    def _redigi_pagina(self, pagina: PaginaEstratta, findings: list) -> PaginaEstratta:
        spans = self._spans(findings)
        if not spans:
            return pagina
        blocchi = [
            replace(
                b,
                testo=self._redigi_testo(b.testo, spans),
                voci=[self._redigi_testo(v, spans) or "" for v in b.voci],
                righe=[[self._redigi_testo(c, spans) or "" for c in riga]
                       for riga in b.righe],
            )
            for b in pagina.blocchi
        ]
        descrizione = self._redigi_testo(pagina.descrizione, spans)
        risorse = [replace(r, descrizione=self._redigi_testo(r.descrizione, spans) or "")
                   for r in pagina.risorse]
        return replace(pagina, blocchi=blocchi, descrizione=descrizione, risorse=risorse)
