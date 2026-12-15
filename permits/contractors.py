"""Contractor names as permits report them, cleaned up so one company becomes one record.

Permits spell the same company many ways ("ACME BUILDERS, LLC", "Acme Builders LLC", "ACME BUILDERS INC.").
`match_key` reduces a name to a comparison key; `display_name` tidies it for showing. Values that mean
"no contractor" (owner-builders, "N/A", "TBD") give None.
"""

from __future__ import annotations

import re

# Legal-form words dropped from the comparison key (only at the end of the name, repeatedly).
SUFFIXES = {
    "LLC",
    "L L C",
    "INC",
    "INCORPORATED",
    "CORP",
    "CORPORATION",
    "CO",
    "COMPANY",
    "LTD",
    "LIMITED",
    "LP",
    "LLP",
    "PLLC",
    "PC",
    "PA",
    "DBA",
}
# Whole values that mean nobody or the owner.
NOT_A_CONTRACTOR = {
    "",
    "OWNER",
    "OWNERS",
    "OWNER BUILDER",
    "OWNER/BUILDER",
    "OWNER-BUILDER",
    "OWNER AS BUILDER",
    "OWNER CONTRACTOR",
    "OWNER/CONTRACTOR",
    "HOMEOWNER",
    "HOME OWNER",
    "HOMEOWNER PERMIT",
    "PROPERTY OWNER",
    "SELF",
    "NONE",
    "N/A",
    "NA",
    "TBD",
    "TBA",
    "UNKNOWN",
    "NOT APPLICABLE",
    "NO CONTRACTOR",
    "NOT LISTED",
    "NO NAME",
    "0",
    "-",
}
_PUNCT = re.compile(r"[^\w& ]+")
_SPACES = re.compile(r"\s+")


def _clean(name: str) -> str:
    return _SPACES.sub(" ", name).strip()


_PLACE = re.compile(r"^([A-Za-z .'-]+,\s*)?[A-Z]{2}(,\s*(United States|USA|US))?$|^(United States|USA)$", re.I)


def display_name(name: str | None) -> str | None:
    """The name as given, with spacing and stray punctuation tidied; None for owner-builders, blanks and
    values that are only a place ("GA, United States")."""
    if not name:
        return None
    text = _clean(str(name)).strip(" ,.;-")
    if text.upper() in NOT_A_CONTRACTOR or _PLACE.match(text):
        return None
    return text or None


def match_key(name: str | None) -> str | None:
    """Comparison key: upper case, '&' as AND, no punctuation, no leading THE, no trailing legal form."""
    text = display_name(name)
    if not text:
        return None
    key = text.upper().replace("&", " AND ")
    key = _clean(_PUNCT.sub(" ", key))
    if key.startswith("THE "):
        key = key[4:]
    words = key.split(" ")
    while len(words) > 1 and (words[-1] in SUFFIXES or " ".join(words[-3:]) in SUFFIXES):
        words = words[:-3] if " ".join(words[-3:]) in SUFFIXES else words[:-1]
    key = " ".join(words)
    return None if key in NOT_A_CONTRACTOR else key or None


_DIGITS = re.compile(r"\D+")


def clean_phone(phone: str | None) -> str | None:
    """US numbers as (404) 555-0123; anything else as given."""
    if not phone:
        return None
    digits = _DIGITS.sub("", str(phone))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10 or digits == "0" * 10:
        return None
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
