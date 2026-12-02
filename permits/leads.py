"""Which permits are jobs a dumpster company wants: work that fills a roll-off.

`dumpster_job` reads a permit's type, description and name and returns the kind of job (Demolition,
New construction, Roofing, Tenant build-out / interior, Addition / remodel), or None for work that
leaves little debris: trade-only permits (electrical, HVAC, plumbing ...), signs, fences, solar,
licenses, tree cases and fee records.
"""

from __future__ import annotations

import re

DEMOLITION = "Demolition"
NEW_CONSTRUCTION = "New construction"
ROOFING = "Roofing"
INTERIOR = "Tenant build-out / interior"
REMODEL = "Addition / remodel"
KINDS = (DEMOLITION, NEW_CONSTRUCTION, ROOFING, INTERIOR, REMODEL)

# Work that fills a dumpster.
_YES = re.compile(
    r"demo|new (construction|building|home|dwelling|single|commercial|residence)|addition|alteration|remodel|"
    r"renovat|roof|tenant|build[- ]?out|white box|interior|finish|gut|repair|rebuild|NSFR|\bSFR\b|"
    r"single family|multi ?family|townho|duplex|shell|retaining wall|pool|complete building|"
    r"residential new|commercial new",
    re.I,
)
# Permit types that are trades or paperwork, whatever the description says (demolition types excepted).
_NO_TYPE = re.compile(
    r"electrical|hvac|mechanical|plumbing|low voltage|fire sprinkler|fire alarm|temporary power|\bgas\b|"
    r"sign|license|arborist|tree|open record|zoning verification|complaint|garage sale|solar|photovoltaic|"
    r"water heater|irrigation|fence|generator|elevator|backflow|\btent\b|impact fee|\bfees?\b|right[- ]of[- ]way|"
    r"special event|food|alarm",
    re.I,
)
# Descriptions of trade-only work ("Electrical Only; Use: ...").
_TRADE_ONLY = re.compile(r"^(electrical|plumbing|hvac|mechanical|gas|low voltage)[^;]*only", re.I)
_NEW = re.compile(
    r"new (construction|building|home|dwelling|single|commercial|residence)|complete building|NSFR|\bshell\b|"
    r"townho(me|use)|single family - (detatched|detached|attached)|multi ?family new|residential new|"
    r"commercial new",
    re.I,
)
_DEMO = re.compile(r"\bdemo(lish|lition|s)?\b", re.I)


def dumpster_job(record_type: str | None, description: str | None = None, name: str | None = None) -> str | None:
    rtype = record_type or ""
    desc = " ".join(x for x in (description, name) if x)
    text = f"{rtype} {desc}"
    if _NO_TYPE.search(rtype) and "demolition" not in rtype.lower():
        return None
    if _TRADE_ONLY.search(desc.strip()):
        return None
    if not _YES.search(text):
        return None
    if "demolition" in rtype.lower() or (_DEMO.search(desc) and not _NEW.search(text)):
        return DEMOLITION
    if _NEW.search(text):
        return NEW_CONSTRUCTION
    if re.search(r"roof", text, re.I):
        return ROOFING
    if re.search(r"tenant|build[- ]?out|white box|interior|finish", text, re.I):
        return INTERIOR
    return REMODEL
