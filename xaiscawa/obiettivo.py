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
