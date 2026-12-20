"""Version of the «vus» metalanguage.

The textual metalanguage produced by the renderer is a protocol with its own
version, independent of the rest. A consumer (human or agent) bases its parsing
on this version: incompatible markers raise the MAJOR, backward-compatible
additions the MINOR. The version is in the header of every view
(`PROTO : VUS/x.y`). It is kept aligned with the original scawa.
"""

from __future__ import annotations

# Current version of the «vus» metalanguage (SemVer major.minor).
# 1.1: added the FORMS as numbered interactive elements `((n))`, with their
#      fillable fields, and the commands `compila <n> campo=valore` and `invia <n>`
#      (backward-compatible addition: a 1.0 consumer ignores the forms section).
PROTO_VERSIONE = "1.1"

# Protocol identifier in the header (e.g. `VUS/1.0`).
PROTO_ID = f"VUS/{PROTO_VERSIONE}"
