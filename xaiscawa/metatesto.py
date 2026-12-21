"""Renderer of the textual «vus» surface (Python reconstruction of scawa).

VUS is the **Virtual User Service** (see `docs/vus-protocol-draft.md`); this is its
textual rendering. It turns a `PaginaEstratta` into the document a Virtual User (an
agent) receives: only information (readable content), the numbered navigable links,
the list of media and downloadable files, and the available admissible actions
(commands) at the end — a bounded, self-describing surface, not the whole human page.
Stable, parsable format, versioned (VUS/x.y). Mirrors `render/metatesto.ts`.

  #, ##, ###   headings          - voce   list          > testo   quote
  ``` … ```    code              | a | b |  table
  [n] testo → url     navigable link n (command: vai n)
  {id} natura descr → url   downloadable resource id (command: scarica id)
"""

from __future__ import annotations

from xaiscawa.protocollo import PROTO_ID
from xaiscawa.tipi import PaginaEstratta

_RIGA = "─" * 72

_ETICHETTA_NATURA = {
    "immagine": "IMAGE", "video": "VIDEO", "audio": "AUDIO",
    "documento": "DOCUMENT", "archivio": "ARCHIVE", "file": "FILE",
}


def rendi(pagina: PaginaEstratta, *, posizione: int | None = None,
          totale: int | None = None, sessione: str | None = None) -> str:
    """The page's «vus» metalanguage. `posizione`/`totale`/`sessione` add the
    NAVIG line with the navigation state."""
    out: list[str] = []

    # Header
    out.append(_RIGA)
    out.append("SCAWA · Virtual User Service — textual rendering (VUS)")
    out.append(f"PROTO  : {PROTO_ID}")
    out.append(f"TITOLO : {pagina.titolo}")
    out.append(f"URL    : {pagina.url}")
    meta = [f"stato {pagina.stato}"]
    if pagina.lingua:
        meta.append(f"lingua {pagina.lingua}")
    meta += [f"{len(pagina.blocchi)} blocchi", f"{len(pagina.link)} link",
             f"{len(pagina.risorse)} risorse"]
    if pagina.moduli:
        meta.append(f"{len(pagina.moduli)} moduli")
    out.append(f"META   : {' · '.join(meta)}")
    if pagina.descrizione:
        marca = "* " if pagina.descrizione_composta else "  "
        out.append(f"DESCR{marca}: {pagina.descrizione}")
        if pagina.descrizione_composta:
            out.append("       (* description composed from the content: meta tags absent)")
    if posizione is not None and totale is not None:
        riga = f"NAVIG  : page {posizione + 1}/{totale}"
        if sessione:
            riga += f" · session {sessione}"
        out.append(riga)
    if pagina.avvisi:
        out.append(_RIGA)
        for a in pagina.avvisi:
            out.append(f"! {a}")

    # Content
    out.append(_RIGA)
    out.append("CONTENUTO")
    out.append("")
    if not pagina.blocchi:
        out.append("(no textual content)")
    else:
        for b in pagina.blocchi:
            if b.tipo == "titolo":
                out.append(f"{'#' * (b.livello or 1)} {b.testo}")
            elif b.tipo == "paragrafo":
                out.append(b.testo or "")
            elif b.tipo == "elenco":
                for v in b.voci:
                    out.append(f"- {v}")
            elif b.tipo == "citazione":
                for r in (b.testo or "").split("\n"):
                    out.append(f"> {r}")
            elif b.tipo == "codice":
                out.append("```")
                out.append(b.testo or "")
                out.append("```")
            elif b.tipo == "tabella":
                for riga in b.righe:
                    out.append(f"| {' | '.join(riga)} |")
            elif b.tipo == "separatore":
                out.append("— — —")
            out.append("")

    # Navigable links
    out.append(_RIGA)
    out.append(f"LINK NAVIGABILI ({len(pagina.link)}) — use: vai <n>")
    out.append("")
    if not pagina.link:
        out.append("(no links)")
    else:
        for l in pagina.link:
            marca = " " if l.interno else "↗"
            out.append(f"[{l.n}]{marca} {l.testo}")
            out.append(f"      → {l.url}")

    # Resources
    out.append("")
    out.append(_RIGA)
    out.append(f"MEDIA E FILE SCARICABILI ({len(pagina.risorse)}) — use: scarica <id>")
    out.append("")
    if not pagina.risorse:
        out.append("(no media or files)")
    else:
        for r in pagina.risorse:
            et = _ETICHETTA_NATURA.get(r.natura, "FILE")
            fmt = f" .{r.formato}" if r.formato else ""
            out.append(f"{{{r.id}}} {et}{fmt} — {r.descrizione}")
            out.append(f"      → {r.url}")

    # Forms: interactive elements, fillable and submittable (VUS/1.1).
    out.append("")
    out.append(_RIGA)
    out.append(f"MODULI ({len(pagina.moduli)}) — use: compila <n> campo=valore · invia <n>")
    out.append("")
    if not pagina.moduli:
        out.append("(no forms)")
    else:
        for m in pagina.moduli:
            nome = f" «{m.nome}»" if m.nome else ""
            out.append(f"(({m.n})){nome} {m.metodo.upper()} → {m.azione}")
            for c in m.campi:
                et = f" [{c.etichetta}]" if c.etichetta else ""
                ob = " *required" if c.obbligatorio else ""
                val = f" = {c.valore!r}" if c.valore else ""
                op = f" options: {', '.join(c.opzioni[:12])}" if c.opzioni else ""
                out.append(f"     · {c.nome} ({c.tipo}){et}{val}{ob}{op}")

    out.append("")
    out.append(_elenco_comandi())
    return "\n".join(out)


def _elenco_comandi() -> str:
    return "\n".join([
        _RIGA,
        "AVAILABLE NAVIGATION COMMANDS (vus API)",
        "",
        "  apri <url>       open a page",
        "  vai <n>          follow the navigable link number n",
        "  cerca <testo>    search the web for <testo> (default engine)",
        "  compila <n> c=v  set field c of form n to value v",
        "  invia <n>        submit form n (submit: GET with query or POST)",
        "  indietro         go back to the previous page",
        "  ricarica         reload the current page",
        "  scarica <id>     download the media/file with that id",
        "  stato            show the current page and the history",
        _RIGA,
    ])
