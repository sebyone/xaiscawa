"""Optional **structured-data** extractor (JSON-LD / microdata / Open Graph).

The core extractor (`estrattore.py`) reads only the page's *prose* plus `meta
description` / `og:description`. Many sites also publish machine-readable **structured
data** — `application/ld+json` (JSON-LD, the schema.org standard), microdata/RDFa, and
the full Open Graph set — describing events, products, articles, breadcrumbs, etc. as
clean fields. This extra reads that data and, optionally, **enriches** the extracted
page with it (`PaginaEstratta.dati_strutturati`), so the harvesting layer and any
consumer get first-class fields instead of guessing from prose.

It is the **`structured`** extra. Two backends, chosen automatically:

  * **`extruct`** (installed via the extra) → full extraction: JSON-LD, microdata,
    RDFa, Open Graph, Dublin Core — the richest result.
  * **stdlib fallback** (always available) → reads `<script type="application/ld+json">`
    blocks and `<meta property="og:*">` tags with `html.parser` + `json`. This covers
    the most common, highest-value case (JSON-LD + Open Graph) with **no dependency**,
    so the extra is useful even before `extruct` is installed.

It is injected/called by the host, not wired into the navigation loop automatically::

    from xaiscawa.extra.structured import EstrattoreStrutturato

    estr = EstrattoreStrutturato()
    dati = estr.estrai(html, "https://e.example/")        # list[dict]
    # or enrich an already-extracted page in place:
    pagina = estr.arricchisci(pagina, html)               # sets pagina.dati_strutturati

`estrai` / `arricchisci` never raise on malformed data: a bad JSON-LD block is skipped,
not fatal (a site's markup is untrusted input).
"""
from __future__ import annotations

import json
import logging
from dataclasses import replace
from html.parser import HTMLParser

from xaiscawa.tipi import PaginaEstratta

logger = logging.getLogger(__name__)


def _extruct_disponibile() -> bool:
    try:
        import extruct  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


class _RaccoglitoreLdJson(HTMLParser):
    """Collects the text of every <script type="application/ld+json"> and the
    <meta property="og:*"> / name="twitter:*" tags. stdlib-only."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_ldjson = False
        self.blocchi_ldjson: list[str] = []
        self.open_graph: dict[str, str] = {}
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._in_ldjson = True
            self._buf = []
        elif tag == "meta":
            chiave = a.get("property") or a.get("name") or ""
            if chiave.startswith("og:") or chiave.startswith("twitter:"):
                cont = a.get("content")
                if cont:
                    self.open_graph[chiave] = cont

    def handle_data(self, data):
        if self._in_ldjson:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ldjson:
            self._in_ldjson = False
            testo = "".join(self._buf).strip()
            if testo:
                self.blocchi_ldjson.append(testo)
            self._buf = []


class EstrattoreStrutturato:
    """Reads structured data from HTML (JSON-LD / microdata / Open Graph).

    Parameters
    ----------
    usa_extruct:
        None (default) → use `extruct` if the extra installed it, else the stdlib
        fallback. True → require `extruct` (raises if absent). False → always stdlib.
    includi_open_graph:
        also emit an ``{"@type": "OpenGraph", …}`` dict from `og:*`/`twitter:*` meta
        tags in the stdlib path (default True). `extruct` returns OG under its own key.
    """

    def __init__(self, *, usa_extruct: "bool | None" = None,
                 includi_open_graph: bool = True) -> None:
        if usa_extruct is True and not _extruct_disponibile():
            raise RuntimeError("usa_extruct=True but extruct is not installed "
                               "(install the 'structured' extra)")
        self._usa_extruct = (_extruct_disponibile() if usa_extruct is None
                             else usa_extruct)
        self.includi_open_graph = bool(includi_open_graph)

    # -- public API -----------------------------------------------------------

    def estrai(self, html: str, url: str = "") -> list[dict]:
        """The structured-data items found in `html`, as a list of plain dicts.
        Never raises on bad markup (malformed items are skipped)."""
        if not html:
            return []
        if self._usa_extruct:
            return self._estrai_extruct(html, url)
        return self._estrai_stdlib(html)

    def arricchisci(self, pagina: PaginaEstratta, html: str) -> PaginaEstratta:
        """Return a copy of `pagina` with `dati_strutturati` set from `html`. If no
        structured data is found, returns the page unchanged."""
        dati = self.estrai(html, pagina.url)
        if not dati:
            return pagina
        return replace(pagina, dati_strutturati=dati)

    # -- backends -------------------------------------------------------------

    def _estrai_extruct(self, html: str, url: str) -> list[dict]:
        try:
            import extruct
            dati = extruct.extract(html, base_url=url or None,
                                   syntaxes=["json-ld", "microdata", "rdfa",
                                             "opengraph", "dublincore"],
                                   uniform=True)
        except Exception:  # noqa: BLE001 - untrusted markup; degrade to stdlib
            logger.info("xaiscawa.structured: extruct failed; falling back to stdlib",
                        exc_info=True)
            return self._estrai_stdlib(html)
        fuori: list[dict] = []
        for sintassi, elementi in (dati or {}).items():
            for el in elementi or []:
                if isinstance(el, dict):
                    el.setdefault("_sintassi", sintassi)
                    fuori.append(el)
        return fuori

    def _estrai_stdlib(self, html: str) -> list[dict]:
        racc = _RaccoglitoreLdJson()
        try:
            racc.feed(html)
        except Exception:  # noqa: BLE001 - tolerant, like the core extractor
            pass
        fuori: list[dict] = []
        for testo in racc.blocchi_ldjson:
            fuori.extend(self._carica_ldjson(testo))
        if self.includi_open_graph and racc.open_graph:
            fuori.append({"@type": "OpenGraph", "_sintassi": "opengraph",
                          **racc.open_graph})
        return fuori

    @staticmethod
    def _carica_ldjson(testo: str) -> list[dict]:
        """Parse one JSON-LD block. It may be an object, a list, or a graph
        (`{"@graph": [...]}`). Bad JSON is skipped, not fatal."""
        try:
            dato = json.loads(testo)
        except (ValueError, TypeError):
            return []
        fuori: list[dict] = []

        def _aggiungi(x):
            if isinstance(x, dict):
                if "@graph" in x and isinstance(x["@graph"], list):
                    for g in x["@graph"]:
                        _aggiungi(g)
                else:
                    x.setdefault("_sintassi", "json-ld")
                    fuori.append(x)
            elif isinstance(x, list):
                for e in x:
                    _aggiungi(e)

        _aggiungi(dato)
        return fuori
