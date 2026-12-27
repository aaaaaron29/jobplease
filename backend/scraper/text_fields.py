"""Salary and work-mode guesses from a posting's plain text, shared by the scraper tiers."""

import re

_AMOUNT = r"\$\s?\d[\d,]*(?:\.\d+)?\s?[kK]?"
# "$100K – $140K", "$120,000 to 150,000", "$45/hr". Amounts followed by M/B/million are company
# figures ("$200M in ARR"), not pay, and are skipped.
_MONEY = re.compile(
    rf"(?P<m>{_AMOUNT}(?:\s?(?:-|–|—|to)\s?\$?\s?\d[\d,]*(?:\.\d+)?\s?[kK]?)?)"
    r"(?P<after>\s?(?:[MmBb]\b|million|billion|mm\b))?"
    r"(?P<unit>\s?(?:/\s?(?:yr|year|hr|hour)|per (?:year|hour)|annually|an hour|a year))?"
)
_PAY_WORDS = re.compile(r"salary|compensation|pay (?:range|rate)|base pay|pay:|hourly|annual|\bOTE\b", re.I)


def _number(s: str) -> float:
    s = s.replace("$", "").replace(",", "").strip()
    k = s[-1:] in "kK"
    try:
        return float(s.rstrip("kK ")) * (1000 if k else 1)
    except ValueError:
        return 0.0


def find_salary(text: str) -> str:
    """The most likely pay figure in the text, or "". Prefers ranges near pay words."""
    best, best_score = "", 0
    for m in _MONEY.finditer(text or ""):
        if m.group("after"):
            continue
        figure = m.group("m").strip()
        low = _number(re.split(r"\s?(?:-|–|—|to)\s?", figure)[0])
        unit = (m.group("unit") or "").strip()
        hourly = bool(re.search(r"hr|hour", unit))
        if low < (10 if hourly else 1000):
            continue  # "$50 gift card": a small amount is not a salary unless it is hourly
        score = 1
        if re.search(r"(?:-|–|—|to)", figure):
            score += 2
        if _PAY_WORDS.search(text[max(0, m.start() - 120):m.start()]):
            score += 3
        if score > best_score:
            best, best_score = (m.group("m") + (m.group("unit") or "")).strip(), score
    return best


_REMOTE = re.compile(r"fully remote|100% remote|remote[- ]first|remote (?:role|position|opportunity)|work (?:from home|remotely)", re.I)
_HYBRID = re.compile(r"\bhybrid\b", re.I)
_ONSITE = re.compile(r"in[- ]office|on[- ]?site|in the office|in[- ]person", re.I)


def find_work_mode(location: str, text: str) -> str:
    """Remote, Hybrid or Onsite from the location first, then the text; "" when nothing says."""
    loc = (location or "").lower()
    if "remote" in loc:
        return "Remote"
    if "hybrid" in loc:
        return "Hybrid"
    text = text or ""
    if _HYBRID.search(text):
        return "Hybrid"
    if _REMOTE.search(text):
        return "Remote"
    if _ONSITE.search(text):
        return "Onsite"
    if re.search(r"\bremote\b", text, re.I):
        return "Remote"
    return ""
