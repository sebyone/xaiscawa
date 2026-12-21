"""Construction of the navigation objective for scawa.

The «objective» is the natural-language brief with which scawa steers the
navigation: starting from a listing or billboard, the LLM reads the objective
and chooses which link to follow all the way to the target detail page (see
`scawa_actor._decide`). It is set by the caller (the agenda, the explorations,
the free search) via `scawa_actor.imposta_obiettivo`, because `Actor.fetch(url)`
does not carry it.

This module is the **single source** of that text: it used to be an f-string
buried in `agenda.py`, specific to the events agenda. Centralizing it here keeps
the wording together (so every caller navigates with the same brief) and allows
objectives for different content types without duplicating the text.

Deterministic: no call to the model. The model receives the objective, it does
not write it — its generation stays code, predictable and free of LLM cost.

**The builders are optional helpers.** A goal is just a string: the caller can pass
any text to `Navigatore.naviga`/`schede`/`naviga_multi`, use one of the builders
here, or copy and adapt them. xaiscawa stays **agnostic** — it owns no card schema
and imposes none; the builders only compose readable briefs from data the host app
already holds.
"""
from __future__ import annotations

from datetime import date


def _quando(periodo: str | None, da: date | None, a: date | None) -> str:
    """The temporal part of the objective: the period label if present
    ("this weekend"), otherwise the explicit date window, otherwise empty. It is
    always in parentheses in the final text, so no parentheses here."""
    if periodo:
        return periodo.strip()
    if da is not None and a is not None:
        # LLM-facing text kept in Italian: steers navigation on Italian sites.
        return f"dal {da.isoformat()} al {a.isoformat()}"
    return ""


def per_eventi(place: str, periodo: str | None = None,
               da: date | None = None, a: date | None = None) -> str:
    """Objective for the agenda/events card: find the detail page of an event IN
    the searched municipality, within the period. It is the historical case (the
    agenda) and it is the default.

    `place` is the municipality; `periodo` is the readable label ("today", "this
    weekend"…) if present, otherwise the `da`–`a` window is used."""
    quando = _quando(periodo, da, a)
    coda = f" ({quando})" if quando else ""
    # LLM prompt kept in Italian: drives navigation on Italian sites (functional).
    return (f"Trova la scheda di un evento, sagra o manifestazione che si svolge "
            f"a {place}{coda}. Partendo da elenchi e cartelloni, segui i link "
            f"verso la pagina del singolo evento di {place}; ignora gli eventi "
            f"chiaramente di altri comuni. Fermati sulla pagina che riporta data, "
            f"luogo e descrizione dell'evento a {place}.")


def per_scheda(place: str, soggetto: str,
               periodo: str | None = None,
               da: date | None = None, a: date | None = None) -> str:
    """Objective for the event-detail card: find the detail page of ONE specific
    event (`soggetto`) in the municipality. More targeted than `per_eventi`: it
    looks for a named event, not the billboard."""
    soggetto = (soggetto or "").strip()
    if not soggetto:
        return per_eventi(place, periodo, da, a)
    quando = _quando(periodo, da, a)
    coda = f" ({quando})" if quando else ""
    # LLM prompt kept in Italian: drives navigation on Italian sites (functional).
    return (f"Trova la scheda dell'evento «{soggetto}» a {place}{coda}. Partendo "
            f"da elenchi, cartelloni o risultati di ricerca, segui i link verso la "
            f"pagina di quell'evento; ignora gli altri eventi e gli altri comuni. "
            f"Fermati sulla pagina che riporta data, luogo e descrizione "
            f"dell'evento «{soggetto}».")


def per_campi(richiesta: str, campi: str, *, place: str | None = None,
              periodo: str | None = None, da: date | None = None,
              a: date | None = None) -> str:
    """Objective for the «cards» mode: find the detail page and **extract the
    listed fields** from it. `campi` is the text (one line per field) of what must
    be looked for; the app composes it from its own schema — xaiscawa stays
    agnostic about the shape.

    Fields missing from the detail page must be left empty (not invented): the
    detail page is still a valid result if it reports at least the key field.
    `richiesta` is the brief of what to look for; `place`/`periodo`/`da`/`a` narrow
    it if given."""
    richiesta = (richiesta or "").strip()
    dove = f" a {place}" if place else ""
    quando = _quando(periodo, da, a)
    coda = f" ({quando})" if quando else ""
    # LLM prompt kept in Italian: drives navigation on Italian sites (functional).
    testa = (f"Trova la pagina-scheda più pertinente per: {richiesta}{dove}{coda}."
             if richiesta else
             f"Trova la pagina-scheda più pertinente{dove}{coda}.")
    return (f"{testa} Partendo da elenchi o risultati di ricerca, segui i link "
            f"verso la pagina del singolo contenuto e fermati lì. Dalla scheda "
            f"estrai questi campi (lascia vuoto ciò che la pagina non riporta, non "
            f"inventare):\n{campi}")


def libero(richiesta: str) -> str:
    """Objective for a free search: the user's request becomes the brief, without
    assuming a municipality or a content type. Fallback when there is no structured
    card."""
    richiesta = (richiesta or "").strip()
    # LLM prompt kept in Italian: drives navigation on Italian sites (functional).
    if not richiesta:
        return ("Trova la pagina-scheda più pertinente. Partendo da elenchi o "
                "risultati di ricerca, segui i link verso la pagina del singolo "
                "contenuto e fermati lì.")
    return (f"Trova la pagina-scheda più pertinente per: {richiesta}. Partendo da "
            f"elenchi o risultati di ricerca, segui i link verso la pagina del "
            f"singolo contenuto; fermati sulla pagina che riporta i dettagli.")


# --- Card-set objectives: the two perimeters -----------------------------------
#
# These are **optional convenience helpers**, not a schema xaiscawa imposes. The
# caller may use them, pass any hand-written goal string instead, or copy and adapt
# them to its own needs — a goal is just text and xaiscawa stays **agnostic** about
# how it is built. xaiscawa never defines, stores or validates a card: the **host
# app owns the card prototypes**; these helpers only read a few keys, *best effort*,
# off whatever dicts the app already has, to compose a readable brief.
#
# The shape they look for (every key optional; unknown keys ignored, aliases
# accepted, e.g. name/fields/key/filters):
#
#     {"nome": "evento.card",            # the prototype's name / id
#      "campi": ["titolo", "data", ...], # the fields to fill (str, or {"nome","desc"})
#      "chiave": "titolo",               # the key field that makes a page a valid result
#      "filtri": {"comune": "Lecce"}}    # <cardfieldkey> = <keyfiltervalue> perimeter filters
#
# `campi` may also be a single pre-formatted string (one field per line), so an app
# that already composes the text can pass it straight through. None of these keys is
# required: a dict xaiscawa cannot read simply contributes less text to the brief.


def _nome_prototipo(proto: dict) -> str:
    """Best-effort human name/id of a card prototype, for the brief."""
    for chiave in ("nome", "name", "id", "tipo", "card"):
        v = proto.get(chiave)
        if v:
            return str(v).strip()
    return "scheda"


def _campi_prototipo(proto: dict) -> str:
    """The fields of one prototype as `nome: descrizione` lines (desc optional).

    Accepts `campi` as a pre-formatted string (returned as-is), a list of field
    names, or a list of `{"nome"/"name", "desc"/"descrizione"}` dicts."""
    campi = proto.get("campi", proto.get("fields", proto.get("campo")))
    if isinstance(campi, str):
        return campi.strip()
    righe: list[str] = []
    for c in campi or []:
        if isinstance(c, dict):
            nome = str(c.get("nome") or c.get("name") or "").strip()
            desc = str(c.get("desc") or c.get("descrizione") or "").strip()
            if nome:
                righe.append(f"{nome}: {desc}" if desc else f"{nome}:")
        else:
            nome = str(c).strip()
            if nome:
                righe.append(f"{nome}:")
    return "\n".join(righe)


def _filtri_prototipo(proto: dict) -> str:
    """The `<cardfieldkey>=<keyfiltervalue>` filters of one prototype, as readable
    text ("comune = Lecce; anno = 2026"). Empty when there are none."""
    filtri = proto.get("filtri", proto.get("filtri_campi", proto.get("filters"))) or {}
    if not isinstance(filtri, dict):
        return ""
    parti = [f"{k} = {v}" for k, v in filtri.items() if str(v).strip() != ""]
    return "; ".join(parti)


def _blocco_prototipo(proto: dict) -> str:
    """One prototype rendered as a labelled block for the brief: its name, its key
    field, its field list and any field-value filters."""
    nome = _nome_prototipo(proto)
    campi = _campi_prototipo(proto)
    chiave = str(proto.get("chiave") or proto.get("key") or "").strip()
    filtri = _filtri_prototipo(proto)
    testa = f"Scheda «{nome}»"
    if filtri:
        testa += f" (solo per: {filtri})"
    if chiave:
        testa += f" — campo chiave: {chiave}"
    corpo = f"\n{campi}" if campi else ""
    return f"{testa}:{corpo}"


def per_set_schede(prototipi: list[dict], *, domini: list[str] | None = None,
                   place: str | None = None, periodo: str | None = None,
                   da: date | None = None, a: date | None = None) -> str:
    """Objective for the **card-set over a domain perimeter**: fill **every** card
    that can be filled from the given set of prototype definitions, while staying
    inside a navigation perimeter.

    This is the "compila tutte le schede compilabili rispetto al set delle
    definizioni card disponibili per un perimetro di domini" case. `prototipi` is
    the set of card definitions (see the module note for the dict shape); `domini`
    names the domain perimeter in the brief (the start points + blacklist are the
    real enforcement — this only tells the LLM to stay within it). `place`/`periodo`/
    `da`/`a` add a shared temporal/territorial narrowing on top of per-card filters.

    The LLM should harvest as many distinct, valid detail pages as it can for any of
    the prototypes, not stop at the first — the collection is in `Risultato.extra`."""
    protos = [p for p in (prototipi or []) if isinstance(p, dict)]
    if not protos:
        return libero("")
    quando = _quando(periodo, da, a)
    dove = f" a {place}" if place else ""
    coda = f" ({quando})" if quando else ""
    perimetro = ""
    if domini:
        elenco = ", ".join(d.strip() for d in domini if str(d).strip())
        if elenco:
            perimetro = (f" Resta entro il perimetro di navigazione: {elenco}; "
                         f"non seguire link fuori da questi domini.")
    blocchi = "\n\n".join(_blocco_prototipo(p) for p in protos)
    return (f"Compila TUTTE le schede che riesci a compilare{dove}{coda} rispetto a "
            f"questo insieme di definizioni di scheda. Partendo da elenchi, "
            f"cartelloni o risultati di ricerca, segui i link verso la pagina del "
            f"singolo contenuto e raccogline quante più possibile, una per ogni "
            f"contenuto pertinente.{perimetro} Per ciascuna scheda compila i campi "
            f"elencati (lascia vuoto ciò che la pagina non riporta, non inventare); "
            f"una pagina è un risultato valido se riporta almeno il campo chiave "
            f"della sua scheda.\n\n{blocchi}")


def per_scoperta_fonti(prototipi: list[dict], *, place: str | None = None,
                       periodo: str | None = None, da: date | None = None,
                       a: date | None = None, semi: list[str] | None = None) -> str:
    """Objective for the **reverse** case: **discover the navigation domains**
    (portals, listings, directories) useful to obtain the data the cards expect,
    instead of filling the cards.

    This is the "viceversa: individua domini di navigazione utili per ottenere i
    dati previsti dalle card" case. It is still a plain LLM-guided navigation — no
    new engine: starting from a few seed pages (`semi`, e.g. a search engine or a
    hub), the LLM should follow links toward pages that **list or aggregate** the
    kind of content the prototypes describe, and report the useful entry URLs /
    domains (which the host app can then register as `Entry` sources for a later
    `per_set_schede` run)."""
    protos = [p for p in (prototipi or []) if isinstance(p, dict)]
    if not protos:
        return libero("individua i portali ed elenchi utili a reperire i contenuti cercati")
    quando = _quando(periodo, da, a)
    dove = f" per {place}" if place else ""
    coda = f" ({quando})" if quando else ""
    nomi = ", ".join(f"«{_nome_prototipo(p)}»" for p in protos)
    campi_tutti = "; ".join(
        c for c in (_campi_prototipo(p).replace("\n", ", ") for p in protos) if c
    )
    semina = ""
    if semi:
        elenco = ", ".join(s.strip() for s in semi if str(s).strip())
        if elenco:
            semina = f" Parti da: {elenco}."
    dettaglio = f" I dati cercati sono: {campi_tutti}." if campi_tutti else ""
    return (f"Individua i portali, gli elenchi e le directory utili a reperire i "
            f"contenuti delle schede {nomi}{dove}{coda}.{semina} Segui i link verso "
            f"le pagine che ELENCANO o aggregano questo tipo di contenuto (non la "
            f"singola scheda) e fermati su una pagina-elenco pertinente.{dettaglio} "
            f"Lo scopo è trovare buoni punti di partenza di navigazione (domini ed "
            f"URL di elenco), non compilare le schede.")
