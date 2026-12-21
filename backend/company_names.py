"""Replace scraped company names with the cleaner name from an application email.

Scraped postings often name a legal entity ("0012 Acme Holdings, L.L.C."), a domain
("acmeinc.com"), a careers subdomain ("Careers-Acmehealth"), an internal unit
("Acme Corp. (US-East)"), or odd casing ("Tiktak"). The confirmation email usually
names the employer plainly. `cleaner_name` returns the email's name only when that is
a high-confidence improvement; otherwise None and the job keeps its name.
"""

import re

# Words that don't identify an employer, ignored when relating two names.
_GENERIC = {
    "inc", "incorporated", "llc", "l", "c", "ltd", "limited", "corp", "corporation", "co", "company",
    "plc", "gmbh", "ag", "sa", "bv", "pty", "group", "holdings", "the", "and", "of", "by",
    "careers", "career", "jobs", "recruiting", "recruitment", "talent", "hiring", "employment",
    "services", "stores", "us", "usa", "na", "enterprise", "global", "international",
}
MIN_CONFIDENCE = 0.9


def looks_scraped(name: str) -> bool:
    """A company string that reads like page metadata rather than an employer's name."""
    n = name.strip()
    return bool(
        re.search(r"\.(com|io|net|org|co|ai|jobs)\b", n, re.I)             # a domain
        or re.match(r"^\d", n)                                               # "0020 Acme ..."
        or re.search(r"\b(careers?|jobs|recruiting|talent)\b\s*[-–:|]|^(careers?|jobs)[-_]", n, re.I)
        or re.search(r"^recruiting by\b", n, re.I)
        or re.search(r"\bcompany\s+\d+", n, re.I)                            # "Acme Company 19"
        or "(" in n                                                          # "Acme Corp. (US-East)"
        or (n.islower() and len(n) > 3)                                      # "acme insurance"
    )


def _words(name: str) -> set[str]:
    words = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " ")).split()
    return {w for w in words if w not in _GENERIC and len(w) >= 3}


def _compact(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(careers?|jobs|recruiting)\b", "", name.lower()))


def _is_subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def related(scraped: str, email: str) -> bool:
    """Whether two names plausibly denote the same employer."""
    a, b = _words(scraped), _words(email)
    if a & b:
        return True
    ca, cb = _compact(scraped), _compact(email)
    if len(ca) >= 6 and len(cb) >= 6 and (ca in cb or cb in ca or _is_subsequence(ca, cb)):
        return True  # "Careers-Wayneent" vs "Wayne Enterprises"
    initials = "".join(w[0] for w in re.sub(r"[^a-z ]", " ", email.lower()).split() if w not in {"of", "the", "and"})
    return len(ca) >= 2 and ca == initials  # "UNC" vs "University of North Carolina"


def cleaner_name(current: str, email_name: str, confidence: float, strong_match: bool) -> str | None:
    """The email's company name if it's a high-confidence improvement on `current`, else None.

    strong_match: the email was tied to this job by a reliable signal (same job ID, same
    Gmail thread, or approved by hand), so an obviously scraped name may be replaced even
    when the two names share no words ("100 WE Holdings" -> "Wayne Enterprises").
    """
    current, email_name = (current or "").strip(), (email_name or "").strip()
    if not email_name or email_name == current or confidence < MIN_CONFIDENCE:
        return None
    if looks_scraped(email_name) or len(email_name) < 2:
        return None
    if not current:
        return email_name
    if current.lower() == email_name.lower():
        return email_name  # casing only: "Tiktak" -> "TikTak"
    if related(current, email_name):
        # Prefer the email's name when the scraped one is noisy or longer
        # ("Vandelay Employment Company LLC" -> "Vandelay").
        if looks_scraped(current) or len(email_name) < len(current):
            return email_name
        return None
    if looks_scraped(current) and strong_match:
        return email_name
    return None
