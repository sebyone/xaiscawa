"""Optional **content validator** hook — a policy gate on extracted pages.

Before a fetched page is cached and handed to the LLM as the «vus» text, xaiscawa can
pass its extracted model (`PaginaEstratta`) through an **injected** validator that
enforces the host's **data policy**: legal (e.g. GDPR — minimise and redact personal
data before it ever reaches a model or a log), security (drop secrets/credentials),
and ethical/moral (refuse or scrub disallowed content). The validator is a
*dependency-injection seam*, like the fetcher and the executor: xaiscawa ships the
interface and a simple reference implementation, and the host app plugs in whatever
policy engine, DLP service or classifier it trusts.

**Why here.** The extracted page is the last point before content leaves xaiscawa's
boundary: redacting at extraction means the «vus» the model sees, the page cache on
disk, and the navigation log never contain what the policy forbids. A validator can:

  * **allow** the page unchanged (return it);
  * **redact / transform** it (return a modified `PaginaEstratta`) — e.g. mask emails,
    phone numbers, national IDs, card numbers; strip a disallowed block; drop a link;
  * **block** it entirely (return ``None``) — the page is treated as not readable
    (the navigator backtracks, nothing is cached or shown).

The seam is **inert by default**: with no validator injected, nothing is inspected
and behaviour is exactly as before. This is a hook, not a guarantee — a regex
reference implementation catches common patterns, not everything; for real GDPR / DLP
you inject a dedicated service (see `docs/xaiscawa-setup.md`).

Contract (a Protocol, so any object with `valida` satisfies it without a base class)::

    class ValidatoreContenuti(Protocol):
        def valida(self, pagina: PaginaEstratta) -> PaginaEstratta | None: ...

It receives the whole extracted page and returns the page to use (possibly changed)
or ``None`` to block it. It must not raise for ordinary content; xaiscawa guards the
call, but a validator that raises is treated as a **block** (fail-closed), because a
policy gate that errors must not silently pass data through.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Protocol, runtime_checkable

from xaiscawa.tipi import BloccoContenuto, PaginaEstratta, Risorsa


@runtime_checkable
class ValidatoreContenuti(Protocol):
    """The content-policy gate injected into the navigation. See the module docstring.

    `valida(pagina)` returns the page to use (unchanged or redacted) or ``None`` to
    block it. Implement it over your own policy engine / DLP / classifier."""

    def valida(self, pagina: PaginaEstratta) -> "PaginaEstratta | None":
        ...


# --- a small reference implementation: regex redaction + keyword blocking ----

# Conservative default patterns. They are a STARTING point for common personal data,
# not a complete GDPR/DLP solution — tune them, or inject a real service.
_PATTERN_DEFAULT: dict[str, re.Pattern] = {
    "email": re.compile(r"[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}", re.I),
    # International-ish phone: optional +, groups of digits with separators.
    "phone": re.compile(r"(?<!\w)(?:\+?\d{1,3}[ .\-]?)?(?:\(?\d{2,4}\)?[ .\-]?){2,4}\d{2,4}(?!\w)"),
    # 13–19 digit card-like runs (with optional spaces/dashes).
    "card": re.compile(r"(?<!\d)(?:\d[ \-]?){13,19}(?!\d)"),
    # IBAN-like: 2 letters + 2 digits + up to 30 alnum.
    "iban": re.compile(r"(?<!\w)[A-Z]{2}\d{2}[A-Z0-9]{10,30}(?!\w)"),
}


class ValidatoreRegex:
    """A bundled reference `ValidatoreContenuti`: **redacts** matches of a set of
    regex patterns (personal data by default) across all readable content, and
    optionally **blocks** a page whose content matches any of a set of forbidden
    terms (a blunt ethical/compliance stop).

    This is a convenience default for development and low-risk use, **not** a
    certified DLP/GDPR engine: regexes over-match and under-match. For production,
    inject a dedicated validator (a DLP API, a PII classifier, a policy service) that
    satisfies the same `valida(pagina)` contract.

    Parameters
    ----------
    pattern:
        name → compiled regex to redact. Default: emails, phones, card- and
        IBAN-like strings. Pass ``{}`` to disable redaction.
    sostituzione:
        the text each match is replaced with (default ``"[redatto]"``).
    termini_vietati:
        if any (case-insensitive) term appears in the page's text, the page is
        **blocked** (``valida`` returns ``None``). Default: none.
    redigi_descrizioni_risorse:
        also redact the resources' descriptions / alt text (default True).
    """

    def __init__(self, *, pattern: "dict[str, re.Pattern] | None" = None,
                 sostituzione: str = "[redatto]",
                 termini_vietati: "list[str] | None" = None,
                 redigi_descrizioni_risorse: bool = True) -> None:
        self.pattern = _PATTERN_DEFAULT if pattern is None else dict(pattern)
        self.sostituzione = sostituzione
        self.termini_vietati = [t.lower() for t in (termini_vietati or [])]
        self.redigi_descrizioni_risorse = bool(redigi_descrizioni_risorse)

    # -- the ValidatoreContenuti contract -------------------------------------

    def valida(self, pagina: PaginaEstratta) -> "PaginaEstratta | None":
        if self.termini_vietati and self._contiene_vietati(pagina):
            return None                                   # policy block
        if not self.pattern:
            return pagina
        blocchi = [self._redigi_blocco(b) for b in pagina.blocchi]
        risorse = pagina.risorse
        if self.redigi_descrizioni_risorse:
            risorse = [replace(r, descrizione=self._redigi(r.descrizione))
                       for r in pagina.risorse]
        descrizione = self._redigi(pagina.descrizione) if pagina.descrizione else None
        return replace(pagina, blocchi=blocchi, risorse=risorse,
                       descrizione=descrizione)

    # -- helpers --------------------------------------------------------------

    def _redigi(self, testo: str | None) -> str | None:
        if not testo:
            return testo
        for rx in self.pattern.values():
            testo = rx.sub(self.sostituzione, testo)
        return testo

    def _redigi_blocco(self, b: BloccoContenuto) -> BloccoContenuto:
        return replace(
            b,
            testo=self._redigi(b.testo),
            voci=[self._redigi(v) or "" for v in b.voci],
            righe=[[self._redigi(c) or "" for c in riga] for riga in b.righe],
        )

    def _contiene_vietati(self, pagina: PaginaEstratta) -> bool:
        testo = " ".join(filter(None, [
            pagina.titolo, pagina.descrizione,
            *(b.testo or "" for b in pagina.blocchi),
            *(" ".join(b.voci) for b in pagina.blocchi),
        ])).lower()
        return any(t in testo for t in self.termini_vietati)


def applica_validatore(validatore, pagina: PaginaEstratta) -> "PaginaEstratta | None":
    """Call `validatore.valida(pagina)` safely. Returns the (possibly redacted) page,
    or ``None`` to block. A validator that raises is treated as a **block**
    (fail-closed): a policy gate that errors must not let content through. With
    `validatore` None, the page passes unchanged (the seam is inert)."""
    if validatore is None:
        return pagina
    try:
        return validatore.valida(pagina)
    except Exception:  # noqa: BLE001 - fail closed on a misbehaving policy gate
        import logging
        logging.getLogger(__name__).info(
            "xaiscawa.validatore: validator raised; blocking the page (fail-closed)",
            exc_info=True)
        return None
