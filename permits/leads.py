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
# Descriptions of trade-only work ("Electrical Only; Use: ...", "Plumbing and Gas; Use: ...").
_TRADES = r"(electrical|plumbing|hvac|mechanical|gas|low voltage)"
_TRADE_ONLY = re.compile(rf"^{_TRADES}((,| and| &) {_TRADES})*( only)?\s*(;|$)", re.I)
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


# --- Targets: which buyers a permit is a lead for ------------------------------------------------------
#
# Each target is a slice of permits one kind of buyer wants (a drywall sub wants new homes, an internet
# provider wants commercial build-outs, a supply house wants trade permits). `targets_for` tags a permit
# with every target it fits; a subscriber picks targets and gets only those permits.

_COMMERCIAL = re.compile(
    r"commercial|non-?res|tenant|office|retail|restaurant|warehouse|white box|\bsuite\b|\bstore\b|industrial|"
    r"business|church|school|hotel|medical|clinic|bank|\bshell\b|spec space",
    re.I,
)
_MULTIFAMILY = re.compile(r"multi ?-?family|apartment|condo|mixed[- ]use", re.I)


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


def _trade_only(desc: str, trade: str) -> bool:
    """The description is trade-only work that includes this trade ("Plumbing and Gas; Use: ...")."""
    head = desc.strip().split(";", 1)[0]
    return bool(_TRADE_ONLY.search(desc.strip())) and _has(trade, head)


TARGETS: dict[str, tuple[str, str]] = {
    # key: (label, who it's for)
    "job_site": ("Job-site services", "Dumpsters, portable toilets, temporary fencing, site security, cleanup"),
    "new_homes": ("New homes", "Subs and suppliers selling to homebuilders: framing, drywall, cabinets, flooring"),
    "new_commercial": ("New commercial and multifamily", "Commercial subs, suppliers, equipment rental"),
    "commercial_buildouts": (
        "Commercial build-outs",
        "New tenants moving in: IT and internet, furniture, security, signage, janitorial",
    ),
    "residential_remodels": ("Home remodels and additions", "Remodeling suppliers, cabinets, countertops, windows"),
    "demolition": ("Demolition and redevelopment", "Dumpsters, haulers, investors and brokers watching teardowns"),
    "roofing": ("Roofing", "Roofing supply, gutters, dumpsters"),
    "pools": ("Pools", "Pool supply, fencing, landscaping, pool service"),
    "hvac": ("HVAC permits", "HVAC distributors and equipment reps"),
    "electrical": ("Electrical permits", "Electrical supply houses, lighting"),
    "plumbing": ("Plumbing and gas permits", "Plumbing supply, water heaters, fixtures"),
    "fire_safety": ("Fire sprinkler and alarm", "Fire protection inspection, monitoring and service"),
    "low_voltage": ("Low voltage, security and AV", "Security, access control, AV and cabling"),
    "solar": ("Solar and batteries", "Solar installers' suppliers, battery and EV charger vendors"),
    "signs": ("Signs", "Sign shops, new business signals"),
    "site_work": ("Site work and grading", "Erosion control, grading, surveying, utility locating"),
    "temp_power": ("Temporary power", "A job about to start: equipment and generator rental, job-site services"),
}


# How each target reads in a sentence: "12 new home and demolition permits".
SHORT = {
    "job_site": "job-site",
    "new_homes": "new home",
    "new_commercial": "new commercial",
    "commercial_buildouts": "commercial build-out",
    "residential_remodels": "remodel",
    "demolition": "demolition",
    "roofing": "roofing",
    "pools": "pool",
    "hvac": "HVAC",
    "electrical": "electrical",
    "plumbing": "plumbing",
    "fire_safety": "fire sprinkler and alarm",
    "low_voltage": "low-voltage",
    "solar": "solar",
    "signs": "sign",
    "site_work": "site work",
    "temp_power": "temporary power",
}


def short_kinds(targets, limit: int = 2) -> str:
    """'new home and demolition' for a list of target keys (or 'building' for none)."""
    words = [SHORT[t] for t in targets if t in SHORT][:limit]
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 2 else words) or "building"


# Catch-all permit types that name several kinds of work (Gwinnett: "Fire Repair, Sign, Above Ground Pool,
# Mech"); the description says which one it is.
_CATCH_ALL = re.compile(r"fire repair,? sign", re.I)


def work_label(record_type: str | None, description: str | None = None) -> str:
    """The permit type to show people: for catch-all types, the description's first clause instead."""
    if (not record_type or _CATCH_ALL.search(record_type)) and description:
        return description.split(";", 1)[0].strip() or (record_type or "")
    return record_type or ""


def work_and_detail(record_type: str | None, description: str | None) -> tuple[str, str]:
    """(label, the rest of the description) without repeating the label taken from it."""
    label = work_label(record_type, description)
    detail = description or ""
    if label and detail.startswith(label):
        detail = detail[len(label) :].lstrip(" ;,")
    return label, detail


def targets_for(record_type: str | None, description: str | None = None, name: str | None = None) -> list[str]:
    """Every target this permit is a lead for, in TARGETS order."""
    rtype = "" if _CATCH_ALL.search(record_type or "") else (record_type or "")
    desc = " ".join(x for x in (description, name) if x)
    text = f"{rtype} {desc}"
    job = dumpster_job(rtype, description, name)
    commercial = bool(_COMMERCIAL.search(text)) and not _has(r"\bresidential\b|single family", rtype)
    multifamily = bool(_MULTIFAMILY.search(text))
    hit: set[str] = set()
    if job:
        hit.add("job_site")
    if job == NEW_CONSTRUCTION:
        hit.add("new_commercial" if commercial or multifamily else "new_homes")
    if job in (INTERIOR, REMODEL):
        hit.add("commercial_buildouts" if commercial or multifamily else "residential_remodels")
    if job == DEMOLITION:
        hit.add("demolition")
    if _has(r"roof", text) and not _has(r"\broof ?top (unit|hvac|solar)|\bRTU\b", text):
        hit.add("roofing")
    if _has(r"\bpools?\b|swimming|\bspas?\b", f"{rtype} {desc}"):
        hit.add("pools")
    if _has(r"hvac|mechanical|heating|air condition", rtype) or _trade_only(desc, "(hvac|mechanical)"):
        hit.add("hvac")
    if (_has(r"electric", rtype) and not _has(r"low voltage", rtype)) or _trade_only(desc, "electrical"):
        hit.add("electrical")
    if _has(r"plumbing|\bgas\b|water heater|backflow", rtype) or _trade_only(desc, "(plumbing|gas)"):
        hit.add("plumbing")
    if _has(r"fire sprinkler|sprinkler|fire alarm|fire protection|fire suppression|\bhood\b", rtype):
        hit.add("fire_safety")
    if _has(r"low voltage|security|access control|\bav\b|data|telecom|cabling", rtype):
        hit.add("low_voltage")
    if _has(r"solar|photovoltaic|\bPV\b|battery|energy storage|EV charg", text):
        hit.add("solar")
    if _has(r"\bsigns?\b", rtype) or _has(r"^signs?\b", desc.strip()):
        hit.add("signs")
    if _has(
        r"land disturb|\bgrading\b|site dev|retaining wall|development permit|erosion control|land clearing|excavat",
        text,
    ):
        hit.add("site_work")
    if _has(r"temp(orary)? (power|pole)|construction pole|t-?pole", text):
        hit.update(("temp_power", "job_site"))
    return [key for key in TARGETS if key in hit]
