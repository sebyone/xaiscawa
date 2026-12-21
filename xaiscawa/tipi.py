"""The scawa domain types.

The «page model» (`PaginaEstratta`) is the intermediate, rendering-independent
representation from which the renderer (`metatesto`) produces the textual «vus»
metalanguage. It separates extraction (`estrattore`) from presentation. Mirrors
the types of the original scawa (`core/tipi.ts`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit


def host_di(url: str) -> str:
    """The host of a URL, lowercase and without a leading dot ('' if the URL is
    malformed). Single helper: it used to be copied in fonti/contesti/browser
    (`_host`/`_dominio`)."""
    try:
        return (urlsplit(url).hostname or "").lower().lstrip(".")
    except ValueError:
        return ""


@dataclass
class BloccoContenuto:
    """A block of readable content, in reading order.

    `tipo`: titolo | paragrafo | elenco | citazione | codice | tabella | separatore.
    `livello` only for titles (1..6); `voci` for lists; `righe` for tables (lists
    of cells)."""

    tipo: str
    livello: int | None = None
    testo: str | None = None
    voci: list[str] = field(default_factory=list)
    righe: list[list[str]] = field(default_factory=list)


@dataclass
class LinkNavigabile:
    """A navigable link, numbered and dereferenceable with `vai <n>`."""

    n: int
    testo: str
    url: str
    interno: bool


@dataclass
class Risorsa:
    """A downloadable media or file: listed with an id, not transferred during
    extraction (command `scarica <id>`)."""

    id: int
    natura: str
    url: str
    descrizione: str
    formato: str


@dataclass
class CampoModulo:
    """A field of a form (input/select/textarea), fillable by the navigator.

    `nome`: the name attribute (the key submitted). `tipo`: text|search|email|
    number|checkbox|radio|select|textarea|hidden|submit|… `valore`: the current
    value (prefilled or chosen). `etichetta`: the label, if found (guides the
    model). `opzioni`: for select/radio, the allowed values. `obbligatorio`:
    required."""

    nome: str
    tipo: str = "text"
    valore: str = ""
    etichetta: str = ""
    opzioni: list[str] = field(default_factory=list)
    obbligatorio: bool = False


@dataclass
class Modulo:
    """A form of the page, numbered and submittable with `invia <n>`.

    `n`: number in the metalanguage. `azione`: the destination URL (resolved).
    `metodo`: get|post. `campi`: the fillable fields. The presentation-only fields
    (submit/hidden) remain, but the navigator fills in the useful fields (e.g. the
    search box) with `compila <n> nome=valore` before `invia <n>`."""

    n: int
    azione: str
    metodo: str = "get"
    nome: str = ""
    campi: list[CampoModulo] = field(default_factory=list)


@dataclass
class PaginaEstratta:
    """The complete model of an extracted page, ready for rendering."""

    url: str
    titolo: str
    stato: int
    lingua: str | None = None
    descrizione: str | None = None
    descrizione_composta: bool = False
    blocchi: list[BloccoContenuto] = field(default_factory=list)
    link: list[LinkNavigabile] = field(default_factory=list)
    risorse: list[Risorsa] = field(default_factory=list)
    moduli: list[Modulo] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    # Structured data a site exposes (JSON-LD / microdata / Open Graph), each a plain
    # dict. Empty by default; populated by the optional `structured` extra
    # (`xaiscawa.extra.structured`). The core never fills it.
    dati_strutturati: list[dict] = field(default_factory=list)
