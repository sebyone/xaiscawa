"""Browser profiles: the identity scawa presents to the sites.

A «profile» is a User-Agent plus coherent headers (Accept-Language, client
hints), so a site recognizes scawa as a real browser. Mirrors the original's
`core/profili.ts`. The profile and the custom User-Agent are chosen from
`impostazioni` (ASCR_ACTOR_SCAWA_PROFILO, ASCR_ACTOR_SCAWA_USER_AGENT).
"""

from __future__ import annotations

from xaiscawa.config import config_attiva

# Catalog of profiles (realistic desktop User-Agents, updatable).
PROFILI = {
    "firefox": {
        "etichetta": "Mozilla Firefox (Windows)",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) "
                      "Gecko/20100101 Firefox/130.0",
        "header": {},
    },
    "chrome": {
        "etichetta": "Google Chrome (Windows)",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
        "header": {
            "sec-ch-ua": '"Google Chrome";v="129", "Not=A?Brand";v="8", '
                         '"Chromium";v="129"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Windows"',
        },
    },
    "safari": {
        "etichetta": "Apple Safari (macOS)",
        "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 "
                      "Safari/605.1.15",
        "header": {},
    },
    "opera": {
        "etichetta": "Opera (Windows)",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 OPR/114.0.0.0",
        "header": {"sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"'},
    },
    "edge": {
        "etichetta": "Microsoft Edge (Windows)",
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0",
        "header": {"sec-ch-ua-mobile": "?0", "sec-ch-ua-platform": '"Windows"'},
    },
}


def profilo_attivo() -> dict:
    """The profile in use (name, User-Agent, headers). 'personalizzato' or an
    explicit ASCR_ACTOR_SCAWA_USER_AGENT force that User-Agent."""
    cfg = config_attiva()
    nome = cfg.profilo
    if cfg.user_agent or nome == "personalizzato":
        ua = cfg.user_agent or PROFILI["firefox"]["user_agent"]
        return {"nome": "personalizzato", "etichetta": "Custom",
                "user_agent": ua, "header": {}}
    base = PROFILI.get(nome) or PROFILI["firefox"]
    return {"nome": nome if nome in PROFILI else "firefox",
            "etichetta": base["etichetta"], "user_agent": base["user_agent"],
            "header": dict(base["header"])}
