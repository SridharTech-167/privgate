"""Indirect-identifier handling: role & site generalisation, consistent date shifting."""
import re
from datetime import date, timedelta

ROLES = {  # specific -> generalised hint (extend freely)
    "chief financial officer": "senior executive", "chief executive officer": "senior executive",
    "cfo": "senior executive", "ceo": "senior executive", "cto": "senior executive",
    "hr lead": "department lead", "hr head": "department head", "hr manager": "department manager",
    "hr executive": "staff member", "finance manager": "department manager",
    "plant manager": "site manager", "branch manager": "site manager", "software engineer": "technical staff",
    "data scientist": "technical staff", "nurse": "clinical staff", "doctor": "clinical staff",
    "accountant": "finance staff", "sales executive": "staff member", "team lead": "team lead",
    "chief operating officer": "senior executive", "chief technology officer": "senior executive", "coo": "senior executive",
    "managing director": "senior executive", "vice president": "senior executive", "general manager": "senior manager",
    "senior manager": "senior manager", "project manager": "department manager", "product manager": "department manager",
}
_ROLE_RX = re.compile(r"\b(" + "|".join(sorted(map(re.escape, ROLES), key=len, reverse=True)) + r")\b", re.I)

SITE_TYPES = {"plant": "manufacturing site", "factory": "manufacturing site", "branch": "regional office",
              "office": "regional office", "campus": "campus", "hospital": "healthcare facility",
              "clinic": "healthcare facility", "warehouse": "logistics site", "unit": "business unit"}
_SITE_RX = re.compile(r"\b([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)\s+((?i:(?:head |regional |branch |corporate )?(?:" + "|".join(SITE_TYPES) + r")))\b")
_STOP = {"The", "A", "An", "Our", "This", "That", "Each", "Main", "Every", "Any", "Your", "Their"}

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
_MON = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON}\b(?:,?\s+(\d{{4}}))?", re.I)
MDY = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
NUM = re.compile(r"\b(\d{1,2})([/.\-])(\d{1,2})\2(\d{4})\b")  # day first: 12/03/2026


def _month(s: str) -> int:
    return [m[:3].lower() for m in MONTHS].index(s[:3].lower()) + 1


def find_roles(text):
    return [(m.start(), m.end(), "ROLE") for m in _ROLE_RX.finditer(text)]


def find_sites(text):
    return [(m.start(), m.end(), "SITE") for m in _SITE_RX.finditer(text) if m.group(1).split()[0] not in _STOP]


def hint_for(label: str, original: str) -> str:
    if label == "ROLE":
        return ROLES.get(original.lower(), "staff member")
    if label == "SITE":
        return SITE_TYPES.get(original.split()[-1].lower(), "site")
    if label == "DATE":  # coarse mode: keep only the month
        if m := DMY.fullmatch(original):
            return MONTHS[_month(m[2]) - 1]
        if m := MDY.fullmatch(original):
            return MONTHS[_month(m[1]) - 1]
        if m := ISO.fullmatch(original):
            return MONTHS[int(m[2]) - 1]
        if m := NUM.fullmatch(original):
            return MONTHS[int(m[3]) - 1]
    return ""


def _fmt(d: date, style: str, year: str | None) -> str:
    y = f" {d.year}" if year else ""
    if style == "iso":
        return d.isoformat()
    if style == "dmy":
        return f"{d.day} {MONTHS[d.month - 1]}{y}"
    return f"{MONTHS[d.month - 1]} {d.day}{y}"


def find_dates(text):
    out = []
    for rx in (DMY, MDY, ISO):
        out += [(m.start(), m.end(), "DATE") for m in rx.finditer(text)]
    out += [(m.start(), m.end(), "DATE") for m in NUM.finditer(text) if 1 <= int(m[1]) <= 31 and 1 <= int(m[3]) <= 12]
    return out


def shift_date_text(original: str, offset_days: int) -> str | None:
    """Shift one date string by a session-wide offset; preserves ordering and intervals."""
    try:
        if m := ISO.fullmatch(original):
            d = date(int(m[1]), int(m[2]), int(m[3]))
            return _fmt(d + timedelta(days=offset_days), "iso", "y")
        if m := NUM.fullmatch(original):
            d = date(int(m[4]), int(m[3]), int(m[1])) + timedelta(days=offset_days)
            return f"{d.day:0{len(m[1])}d}{m[2]}{d.month:0{len(m[3])}d}{m[2]}{d.year}"
        if m := DMY.fullmatch(original):
            d = date(int(m[3]) if m[3] else 2024, _month(m[2]), int(m[1]))
            return _fmt(d + timedelta(days=offset_days), "dmy", m[3])
        if m := MDY.fullmatch(original):
            d = date(int(m[3]) if m[3] else 2024, _month(m[1]), int(m[2]))
            return _fmt(d + timedelta(days=offset_days), "mdy", m[3])
    except ValueError:
        return None
    return None
