"""Keep private individuals' details out of what we store.

Permit records are public, but many name the property owner or a homeowner-applicant, with their mailing
address, phone or email. We never show those, so we don't keep them either: `scrub` removes such columns
from a record's raw data before it is saved. Columns about the contractor, a business, architect or
engineer stay (the useful values are also copied to the normalized fields before scrubbing).
"""

from __future__ import annotations

import re
from typing import Any

# Column names about owners, applicants, permit holders and contact details.
_PERSONAL = re.compile(
    r"owner|applicant|holder|homeowner|occupant|tenant_?name|first_?name|last_?name|full_?name|"
    r"e-?mail|phone|mailing|mail_?addr|party|signature",
    re.I,
)
# Column names that are about a business or licensed professional, kept even if they match above
# (applicant_business_name, contractor_phone, architect_firm, licensed_name ...).
_BUSINESS = re.compile(
    r"contractor|contr_|cont[_ ]?phone|company|business|_bus_|bus_name|firm|dba|licen|architect|engineer", re.I
)
# Chicago-style numbered contacts: contact_3_type / contact_3_name / contact_3_city ...
_CONTACT = re.compile(r"^contact_(\d+)_(\w+)$", re.I)
_PRIVATE_CONTACT_TYPES = re.compile(r"owner|applicant|homeowner|tenant|occupant", re.I)


def _is_flag(value: Any) -> bool:
    return isinstance(value, bool) or value is None


def scrub(raw: dict[str, Any] | None) -> dict[str, Any]:
    if not raw:
        return {}
    private_contacts = {
        m.group(1)
        for key, value in raw.items()
        if (m := _CONTACT.match(str(key)))
        and m.group(2).lower() == "type"
        and _PRIVATE_CONTACT_TYPES.search(str(value))
    }
    out = {}
    for key, value in raw.items():
        name = str(key)
        if (m := _CONTACT.match(name)) and m.group(1) in private_contacts and m.group(2).lower() != "type":
            continue
        if _PERSONAL.search(name) and not _BUSINESS.search(name) and not _is_flag(value):
            continue  # owner_occupied: True stays; owner_name: "JANE DOE" goes
        out[key] = value
    return out
