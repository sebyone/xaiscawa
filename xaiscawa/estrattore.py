"""HTML5 extractor -> page model (Python reconstruction of scawa).

Takes the HTML (already rendered, if the engine is a browser) and derives a
`PaginaEstratta` from it: readable content blocks, navigable links, media and
downloadable resources. Discards scripts, styles and technical elements. HTML5
compliant handling: recognizes the landmarks (`main`/`article`/`[role=main]`)
to isolate the content, and the semantic tags to classify the blocks.

The DOM is parsed with the standard library's `html.parser` (no new
dependency): a small tree of nodes, as linkedom would do in the original, but
sufficient for the selectors we need. Mirrors `core/estrattore.ts`.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from xaiscawa.tipi import (
    BloccoContenuto,
    CampoModulo,
    LinkNavigabile,
    Modulo,
    PaginaEstratta,
    Risorsa,
)

# Tags whose contents are never readable text.
TAG_RUMORE = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe",
    "link", "meta", "head", "button", "input", "select", "textarea", "form",
}

# Self-closing tags (no children, no closing tag).
TAG_VUOTI = {"br", "hr", "img", "input", "meta", "link", "source", "area",
             "base", "col", "embed", "param", "track", "wbr"}

_PER_ESTENSIONE = {
    "png": "immagine", "jpg": "immagine", "jpeg": "immagine", "gif": "immagine",
    "webp": "immagine", "svg": "immagine", "bmp": "immagine", "avif": "immagine",
    "mp4": "video", "webm": "video", "mov": "video", "avi": "video",
    "mkv": "video", "m3u8": "video",
    "mp3": "audio", "wav": "audio", "ogg": "audio", "flac": "audio", "m4a": "audio",
    "pdf": "documento", "doc": "documento", "docx": "documento", "xls": "documento",
    "xlsx": "documento", "ppt": "documento", "pptx": "documento", "odt": "documento",
    "ods": "documento", "csv": "documento", "rtf": "documento", "txt": "documento",
    "zip": "archivio", "rar": "archivio", "7z": "archivio", "gz": "archivio",
    "tar": "archivio",
}

_SPAZI = re.compile(r"[ \t ]+")
_NL = re.compile(r"\s*\n\s*")
_EST = re.compile(r"\.([a-z0-9]{1,5})$", re.I)
_BLOCCHI_TAG = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol",
                "blockquote", "pre", "table", "hr"}


class _Nodo:
    """A node of the mini-DOM: tag, attributes, children, and the text (for text nodes)."""

    __slots__ = ("tag", "attrs", "figli", "genitore", "testo")

    def __init__(self, tag: str, attrs: dict | None = None,
                 genitore: "_Nodo | None" = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.figli: list[_Nodo] = []
        self.genitore = genitore
        self.testo = ""

    def testo_completo(self) -> str:
        """The text of this node and its descendants, in order."""
        pezzi: list[str] = []
        _raccogli_testo(self, pezzi)
        return "".join(pezzi)

    def trova(self, tag: str) -> "_Nodo | None":
        for n in _discendenti(self):
            if n.tag == tag:
                return n
        return None

    def trova_tutti(self, tags: set[str]) -> list["_Nodo"]:
        return [n for n in _discendenti(self) if n.tag in tags]

    def antenato(self, tag: str) -> bool:
        n = self.genitore
        while n is not None:
            if n.tag == tag:
                return True
            n = n.genitore
        return False

    def figli_diretti(self, tag: str) -> list["_Nodo"]:
        return [c for c in self.figli if c.tag == tag]


def _raccogli_testo(nodo: _Nodo, out: list[str]) -> None:
    if nodo.tag == "#text":
        out.append(nodo.testo)
        return
    if nodo.tag in TAG_RUMORE:
        return
    for c in nodo.figli:
        _raccogli_testo(c, out)


def _discendenti(nodo: _Nodo):
    for c in nodo.figli:
        yield c
        yield from _discendenti(c)


class _Costruttore(HTMLParser):
    """Builds the mini-DOM from the HTML. Error-tolerant (convert_charrefs)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.radice = _Nodo("#root")
        self._corrente = self.radice

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        nodo = _Nodo(tag, {k.lower(): (v or "") for k, v in attrs}, self._corrente)
        self._corrente.figli.append(nodo)
        if tag not in TAG_VUOTI:
            self._corrente = nodo

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        nodo = _Nodo(tag, {k.lower(): (v or "") for k, v in attrs}, self._corrente)
        self._corrente.figli.append(nodo)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in TAG_VUOTI:
            return
        # Walk up to the node opened with this tag (tolerant of missing closing tags).
        n = self._corrente
        while n is not self.radice:
            if n.tag == tag:
                self._corrente = n.genitore or self.radice
                return
            n = n.genitore or self.radice

    def handle_data(self, data):
        if data:
            t = _Nodo("#text", genitore=self._corrente)
            t.testo = data
            self._corrente.figli.append(t)


def _pulisci(testo: str) -> str:
    return _NL.sub("\n", _SPAZI.sub(" ", testo)).strip()


def _tronca(testo: str, massimo: int) -> str:
    return testo[:massimo].rstrip() + " […]" if len(testo) > massimo else testo


def _estensione(url: str) -> str:
    try:
        m = _EST.search(urlsplit(url).path)
    except ValueError:
        return ""
    return m.group(1).lower() if m else ""


def _assoluto(href: str, base: str) -> str | None:
    try:
        u = urljoin(base, href)
        pezzi = urlsplit(u)
        if pezzi.scheme not in ("http", "https"):
            return None
        # Fragments are not a distinct navigation destination.
        return u.split("#", 1)[0]
    except ValueError:
        return None


def _stesso_host(url: str, base: str) -> bool:
    try:
        return urlsplit(url).netloc == urlsplit(base).netloc
    except ValueError:
        return False


def _natura(url: str, tag_media: str | None = None) -> str:
    ext = _estensione(url)
    if ext and ext in _PER_ESTENSIONE:
        return _PER_ESTENSIONE[ext]
    return tag_media or "file"


def _radice_contenuto(radice: _Nodo) -> _Nodo:
    """The root of the main content according to the HTML5 landmarks."""
    for tag in ("main", "article"):
        el = radice.trova(tag)
        if el and len(el.testo_completo().strip()) > 120:
            return el
    for el in _discendenti(radice):
        if el.attrs.get("role") == "main" and len(el.testo_completo().strip()) > 120:
            return el
    body = radice.trova("body")
    return body or radice


def estrai(html: str, url_base: str, stato: int, *, max_caratteri_blocco: int = 2000,
           max_link: int = 120, max_risorse: int = 80, max_moduli: int = 20,
           avvisi_in: list[str] | None = None) -> PaginaEstratta:
    """The page model from the HTML. `url_base` is the effective URL (after
    redirects), used to resolve relative links."""
    costruttore = _Costruttore()
    try:
        costruttore.feed(html)
    except Exception:
        pass
    radice = costruttore.radice
    avvisi = list(avvisi_in or [])

    titolo_el = radice.trova("title")
    titolo = _pulisci(titolo_el.testo_completo() if titolo_el else "") or "(untitled)"
    html_el = radice.trova("html")
    lingua = (html_el.attrs.get("lang") if html_el else "") or None
    meta_desc = _meta_descrizione(radice)

    cont = _radice_contenuto(radice)

    blocchi = _estrai_blocchi(cont, max_caratteri_blocco)
    link = _estrai_link(radice, url_base, max_link)
    risorse = _estrai_risorse(radice, url_base, max_risorse)
    moduli = _estrai_moduli(radice, url_base, max_moduli)

    if not blocchi:
        avvisi.append("No textual content extracted "
                      "(empty page, JS-only or blocked).")

    if meta_desc:
        descrizione = _pulisci(meta_desc)
        composta = False
    else:
        descrizione = _componi_descrizione(titolo, blocchi)
        composta = bool(descrizione)

    return PaginaEstratta(
        url=url_base, titolo=titolo, stato=stato, lingua=lingua,
        descrizione=descrizione or None, descrizione_composta=composta,
        blocchi=blocchi, link=link, risorse=risorse, moduli=moduli, avvisi=avvisi)


def _meta_descrizione(radice: _Nodo) -> str:
    for n in _discendenti(radice):
        if n.tag != "meta":
            continue
        if n.attrs.get("name") == "description" or n.attrs.get("property") == "og:description":
            c = n.attrs.get("content")
            if c:
                return c
    return ""


def _estrai_blocchi(cont: _Nodo, massimo: int) -> list[BloccoContenuto]:
    blocchi: list[BloccoContenuto] = []
    visti: set[int] = set()
    for el in cont.trova_tutti(_BLOCCHI_TAG):
        if _dentro_rumore(el) or id(el) in visti:
            continue
        tag = el.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            testo = _pulisci(el.testo_completo())
            if testo:
                blocchi.append(BloccoContenuto("titolo", livello=int(tag[1]),
                                               testo=_tronca(testo, massimo)))
        elif tag == "p":
            testo = _pulisci(el.testo_completo())
            if testo:
                blocchi.append(BloccoContenuto("paragrafo", testo=_tronca(testo, massimo)))
        elif tag in ("ul", "ol"):
            if el.antenato("li"):            # top-level lists only
                continue
            voci = [_tronca(_pulisci(li.testo_completo()), massimo)
                    for li in el.figli_diretti("li")
                    if _pulisci(li.testo_completo())]
            if voci:
                blocchi.append(BloccoContenuto("elenco", voci=voci))
        elif tag == "blockquote":
            testo = _pulisci(el.testo_completo())
            if testo:
                blocchi.append(BloccoContenuto("citazione", testo=_tronca(testo, massimo)))
        elif tag == "pre":
            testo = el.testo_completo().rstrip()
            if testo.strip():
                blocchi.append(BloccoContenuto("codice", testo=_tronca(testo, massimo)))
        elif tag == "table":
            righe = []
            for tr in el.trova_tutti({"tr"}):
                celle = [_pulisci(c.testo_completo()) for c in tr.trova_tutti({"th", "td"})]
                if any(celle):
                    righe.append(celle)
            if righe:
                blocchi.append(BloccoContenuto("tabella", righe=righe))
            for c in el.trova_tutti(_BLOCCHI_TAG):  # do not descend into cells
                visti.add(id(c))
        elif tag == "hr":
            blocchi.append(BloccoContenuto("separatore"))
    return blocchi


def _estrai_link(radice: _Nodo, url_base: str, massimo: int) -> list[LinkNavigabile]:
    link: list[LinkNavigabile] = []
    visti: set[str] = set()
    n = 0
    for a in _discendenti(radice):
        if a.tag != "a" or "href" not in a.attrs:
            continue
        if _dentro_rumore(a) or n >= massimo:
            if n >= massimo:
                break
            continue
        href = a.attrs.get("href", "")
        if (not href or href.startswith("javascript:")
                or href.startswith("mailto:") or href.startswith("tel:")):
            continue
        url = _assoluto(href, url_base)
        if not url or url in visti:
            continue
        ext = _estensione(url)
        if ext and ext in _PER_ESTENSIONE and _PER_ESTENSIONE[ext] != "immagine":
            continue                         # it is a resource, not a link
        testo = (_pulisci(a.testo_completo()) or a.attrs.get("aria-label")
                 or a.attrs.get("title") or url)
        visti.add(url)
        n += 1
        link.append(LinkNavigabile(n=n, testo=_tronca(testo, 200), url=url,
                                   interno=_stesso_host(url, url_base)))
    return link


def _estrai_risorse(radice: _Nodo, url_base: str, massimo: int) -> list[Risorsa]:
    risorse: list[Risorsa] = []
    visti: set[str] = set()
    stato = {"id": 0}

    def aggiungi(url_rel: str, descrizione: str, tag_media: str | None = None):
        if stato["id"] >= massimo:
            return
        url = _assoluto(url_rel, url_base)
        if not url or url in visti:
            return
        visti.add(url)
        stato["id"] += 1
        risorse.append(Risorsa(
            id=stato["id"], natura=_natura(url, tag_media), url=url,
            descrizione=_tronca(_pulisci(descrizione) or "(no description)", 200),
            formato=_estensione(url)))

    for n in _discendenti(radice):
        if n.tag == "img" and "src" in n.attrs:
            aggiungi(n.attrs["src"], n.attrs.get("alt") or "image", "immagine")
    # video/audio: direct src or <source>
    for v in _discendenti(radice):
        if v.tag == "video" and "src" in v.attrs:
            aggiungi(v.attrs["src"], "video", "video")
        elif v.tag == "audio" and "src" in v.attrs:
            aggiungi(v.attrs["src"], "audio", "audio")
        elif v.tag == "source" and "src" in v.attrs:
            natura = "video" if v.antenato("video") else ("audio" if v.antenato("audio") else None)
            if natura:
                aggiungi(v.attrs["src"], natura, natura)
    # Links to downloadable files (pdf/doc/zip…): resources, not navigation links.
    for a in _discendenti(radice):
        if a.tag != "a" or "href" not in a.attrs:
            continue
        url = _assoluto(a.attrs["href"], url_base)
        if not url:
            continue
        ext = _estensione(url)
        ha_download = "download" in a.attrs
        if ha_download or (ext and ext in _PER_ESTENSIONE and _PER_ESTENSIONE[ext] != "immagine"):
            aggiungi(a.attrs["href"], _pulisci(a.testo_completo()) or f"file {ext}".strip())
    return risorse


# Input types that are not filled in / not shown as a useful field.
_INPUT_TECNICI = {"hidden", "submit", "button", "image", "reset", "file"}


def _etichette_per_id(radice: _Nodo) -> dict[str, str]:
    """Maps field id -> text of the <label for=id>, to give fields a readable name
    (guides the model on what to fill in)."""
    mappa: dict[str, str] = {}
    for lab in _discendenti(radice):
        if lab.tag == "label" and lab.attrs.get("for"):
            t = _pulisci(lab.testo_completo())
            if t:
                mappa[lab.attrs["for"]] = _tronca(t, 120)
    return mappa


def _campo(el: _Nodo, etichette: dict[str, str]) -> CampoModulo | None:
    """A CampoModulo from an input/select/textarea, or None if it has no name."""
    tag = el.tag
    if tag == "input":
        tipo = (el.attrs.get("type") or "text").lower()
    elif tag == "textarea":
        tipo = "textarea"
    elif tag == "select":
        tipo = "select"
    else:
        return None
    nome = el.attrs.get("name") or ""
    if not nome and tipo not in _INPUT_TECNICI:
        return None                           # without a name nothing useful is submitted
    etichetta = (el.attrs.get("aria-label") or el.attrs.get("placeholder")
                 or etichette.get(el.attrs.get("id", "")) or "")
    valore = ""
    opzioni: list[str] = []
    if tag == "input":
        valore = el.attrs.get("value", "")
    elif tag == "textarea":
        valore = _pulisci(el.testo_completo())
    elif tag == "select":
        for opt in el.trova_tutti({"option"}):
            v = opt.attrs.get("value", _pulisci(opt.testo_completo()))
            if v:
                opzioni.append(v)
            if "selected" in opt.attrs:
                valore = v
    return CampoModulo(
        nome=nome, tipo=tipo, valore=valore, etichetta=_tronca(_pulisci(etichetta), 120),
        opzioni=opzioni[:40], obbligatorio="required" in el.attrs)


def _estrai_moduli(radice: _Nodo, url_base: str, massimo: int) -> list[Modulo]:
    """The page's forms, numbered and submittable. A form without an action uses
    the current URL (HTML behavior). Technical fields (hidden/submit) are kept for
    submission, but the navigator fills in the fields that have a useful name."""
    moduli: list[Modulo] = []
    etichette = _etichette_per_id(radice)
    n = 0
    for form in _discendenti(radice):
        if form.tag != "form" or n >= massimo:
            if n >= massimo:
                break
            continue
        azione = _assoluto(form.attrs.get("action", ""), url_base) or url_base
        metodo = (form.attrs.get("method") or "get").lower()
        metodo = metodo if metodo in ("get", "post") else "get"
        campi: list[CampoModulo] = []
        for el in _discendenti(form):
            if el.tag in ("input", "textarea", "select"):
                c = _campo(el, etichette)
                if c is not None:
                    campi.append(c)
        if not campi:
            continue                          # a form with no fields is not interactive
        n += 1
        moduli.append(Modulo(
            n=n, azione=azione, metodo=metodo,
            nome=form.attrs.get("name") or form.attrs.get("id") or "", campi=campi))
    return moduli


def _componi_descrizione(titolo: str, blocchi: list[BloccoContenuto]) -> str:
    """A concise description from the content, when the meta tags are missing: the
    first paragraphs/quotes up to ~300 characters, without repeating the title."""
    MAX = 300
    pezzi: list[str] = []
    lung = 0

    def aggiungi(t: str | None) -> bool:
        nonlocal lung
        testo = (t or "").strip()
        if not testo:
            return True
        if not pezzi and testo.lower() == titolo.lower():
            return True
        pezzi.append(testo)
        lung += len(testo)
        return lung < MAX

    for b in blocchi:
        if b.tipo in ("paragrafo", "citazione"):
            if not aggiungi(b.testo):
                break
    if not pezzi:
        for b in blocchi:
            if b.tipo == "elenco" and b.voci:
                if not aggiungi(" · ".join(b.voci[:3])):
                    break
            elif b.tipo == "titolo":
                if not aggiungi(b.testo):
                    break
    testo = re.sub(r"\s+", " ", " ".join(pezzi)).strip()
    return testo[:MAX].rstrip() + " […]" if len(testo) > MAX else testo


def _dentro_rumore(el: _Nodo) -> bool:
    n: _Nodo | None = el
    while n is not None:
        if n.tag in TAG_RUMORE:
            return True
        n = n.genitore
    return False
