"""H-1B sponsorship history per employer, from the USCIS H-1B Employer Data Hub.

The Data Hub counts USCIS's first decisions on H-1B petitions per employer and fiscal
year (FY = Oct 1 to Sep 30). Two numbers matter for a job seeker:

- New employment approvals: new H-1B hires, i.e. people who went through the lottery
  (or were cap-exempt). This is the "do they actually sponsor new grads" signal.
- Everything else (continuations, changes of employer, amendments): existing H-1B
  workers being extended or transferred in. An employer with these but no new
  approvals takes transfers but rarely sponsors from scratch.

It does not show lottery registrations or win rates, only approved and denied petitions.

`import_years` downloads the public CSV exports (about 100 MB per year), adds them up per
employer and year as they stream in, and keeps only the totals (about 40 MB). Matching a
job's company to employers is done in code: the normalised name, a prefix match for
legal-entity suffixes ("Globex" -> "GLOBEX SOLUTIONS"), a few known abbreviations, or a
name picked by hand on the job (`Job.h1b_name`).
"""

import csv
import io
import logging
import html
import re
import time
import urllib.request
from collections import defaultdict
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend import timeutil
from backend.email_ingest import norm_company
from backend.models import H1BEmployer, Job, Setting

log = logging.getLogger(__name__)

EXPORT_URL = ("https://bigdataanalyticspub-sb.uscis.dhs.gov/views/H1BEmployerDataHub-Final/H1BPublic.csv"
              "?Fiscal%20Year%20%20%20={year}")  # the filter field's name has trailing spaces
SOURCE_PAGE = "https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub"
YEARS = 5

# Measure Names in the export; every other measure counts as "other" (continuing workers).
NEW_APPROVAL = "New Employment Approval"
NEW_DENIAL = "New Employment Denial"

# Job.h1b_name values: "" = match automatically; IGNORE = don't show H-1B info for this job.
IGNORE = "-"

# Common short names whose USCIS legal name doesn't start with them.
ALIASES = {
    "ibm": "international business machines",
    "meta": "meta platforms",
    "facebook": "meta platforms",
    "jpmorgan": "jpmorgan chase",
    "jp morgan": "jpmorgan chase",
    "jpmorgan chase": "jpmorgan chase",
    "pwc": "pricewaterhousecoopers",
    "bcg": "boston consulting",
    "tcs": "tata consultancy services",
    "ge": "general electric",
    "gm": "general motors",
}

# Words that can follow a company's name in its legal entity name without making it a
# different business ("Globex US LP", "Globex Technologies and Solutions").
GENERIC_TAIL = {
    "us", "usa", "america", "americas", "north", "na", "international", "global", "services", "service",
    "solutions", "technologies", "technology", "tech", "labs", "software", "systems", "enterprises", "com",
    "digital", "ventures", "corporate", "bank", "financial", "management", "operations", "and", "of",
    "lp", "llp", "pllc", "pc", "dba", "holdings", "group", "the", "inc", "llc", "corp", "co",
}

# Universities and their affiliated nonprofits are exempt from the cap: no lottery.
_CAP_EXEMPT = re.compile(r"\b(university|college|univ)\b", re.I)

# What a posting says about sponsorship. Checked in this order; the first hit wins.
_NO_SPONSOR = re.compile(
    r"(?:unable|not able|cannot|can ?not|will not|won'?t|do(?:es)? not|are not|is not)\s+(?:to\s+)?"
    r"(?:provide\s+|offer\s+)?sponsor"
    r"|no\s+(?:visa\s+)?sponsorship"
    r"|without\s+(?:the\s+need\s+for\s+)?(?:current\s+or\s+future\s+)?(?:visa\s+|employer\s+|company\s+)?sponsorship"
    r"|sponsorship\s+(?:is\s+)?not\s+(?:available|offered|provided)"
    r"|not\s+eligible\s+for\s+(?:visa\s+)?sponsorship"
    r"|u\.?s\.?\s+citizenship\s+(?:is\s+)?required|must\s+be\s+a\s+u\.?s\.?\s+citizen"
    r"|(?:active|current)\s+(?:security\s+)?clearance\s+(?:is\s+)?required",
    re.I,
)
_SPONSORS = re.compile(
    r"(?:visa|h-?1b)\s+sponsorship\s+(?:is\s+)?(?:available|offered|provided)"
    r"|(?:will|can|may)\s+(?:provide\s+|offer\s+)?sponsor"
    r"|sponsorship\s+(?:is\s+)?available",
    re.I,
)


def norm_employer(name: str) -> str:
    return norm_company(name)


def default_years(today: date | None = None) -> list[int]:
    """The last YEARS complete fiscal years (FY starts Oct 1; USCIS publishes each after it ends)."""
    today = today or timeutil.today()
    last_complete = today.year if today.month >= 10 else today.year - 1
    return list(range(last_complete - YEARS + 1, last_complete + 1))


# ── Import ───────────────────────────────────────────────────────────────────

def _count(value: str) -> int:
    try:
        return int((value or "0").replace(",", "").strip() or 0)
    except ValueError:
        return 0


def aggregate(lines, year: int) -> dict[str, dict]:
    """Per-employer totals for one fiscal year from the export's CSV lines."""
    reader = csv.reader(lines)
    header = [h.strip() for h in next(reader)]
    col = {name: header.index(name) for name in
           ("Employer (Petitioner) Name", "Fiscal Year", "Measure Names", "Petitioner City",
            "Petitioner State", "Measure Values")}
    totals: dict[str, dict] = defaultdict(lambda: {"new_approved": 0, "new_denied": 0, "other_approved": 0,
                                                    "other_denied": 0, "city": "", "state": "", "_loc": 0})
    for row in reader:
        if len(row) < len(header):
            continue
        name = " ".join(row[col["Employer (Petitioner) Name"]].split()).upper()
        if not name or _count(row[col["Fiscal Year"]]) != year:
            continue
        n = _count(row[col["Measure Values"]])
        if not n:
            continue
        measure = row[col["Measure Names"]].strip()
        t = totals[name]
        if measure == NEW_APPROVAL:
            t["new_approved"] += n
        elif measure == NEW_DENIAL:
            t["new_denied"] += n
        elif measure.endswith("Denial"):
            t["other_denied"] += n
        else:
            t["other_approved"] += n
        if n > t["_loc"]:  # the location with the most petitions, for display
            t["_loc"], t["city"], t["state"] = n, row[col["Petitioner City"]].strip().title(), row[col["Petitioner State"]].strip()
    return totals


def store_year(db: Session, year: int, totals: dict[str, dict]) -> int:
    db.query(H1BEmployer).filter(H1BEmployer.fiscal_year == year).delete()
    db.bulk_insert_mappings(H1BEmployer, [
        {"name": name, "norm": norm_employer(name), "fiscal_year": year, "city": t["city"], "state": t["state"],
         "new_approved": t["new_approved"], "new_denied": t["new_denied"],
         "other_approved": t["other_approved"], "other_denied": t["other_denied"]}
        for name, t in totals.items()
    ])
    _set(db, "h1b_imported_at", timeutil.utcnow().isoformat())
    db.commit()
    global _years_cache
    _years_cache = None
    return len(totals)


def download_lines(year: int):
    """Stream one fiscal year's export as text lines (nothing is written to disk)."""
    request = urllib.request.Request(EXPORT_URL.format(year=year), headers={"User-Agent": "jobplease-h1b-import"})
    response = urllib.request.urlopen(request, timeout=600)
    return io.TextIOWrapper(response, encoding="utf-8-sig", newline="")


def import_years(db: Session, years: list[int] | None = None, open_lines=download_lines, echo=print) -> dict[int, int]:
    result = {}
    for year in years or default_years():
        echo(f"FY{year}: downloading and adding up ...")
        lines = open_lines(year)
        try:
            totals = aggregate(lines, year)
        finally:
            close = getattr(lines, "close", None)
            if close:
                close()
        result[year] = store_year(db, year, totals)
        echo(f"FY{year}: {result[year]:,} employers")
    return result


def _set(db: Session, key: str, value: str) -> None:
    row = db.query(Setting).filter_by(key=key).first()
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


# ── Lookup ───────────────────────────────────────────────────────────────────

_years_cache: tuple[float, list[int]] | None = None
YEARS_CACHE_SECONDS = 300  # an import from the CLI shows up within 5 minutes


def imported_years(db: Session) -> list[int]:
    """Fiscal years in the table (cached: the job list asks once per job)."""
    global _years_cache
    now = time.monotonic()
    if _years_cache is None or now - _years_cache[0] > YEARS_CACHE_SECONDS:
        years = [y for (y,) in db.query(H1BEmployer.fiscal_year).distinct().order_by(H1BEmployer.fiscal_year)]
        _years_cache = (now, years)
    return _years_cache[1]


def _rows_for_norm(db: Session, key: str):
    # Exact name, or the name followed by more words ("globex" -> "globex solutions").
    # A range on the indexed column: " " < "!" so [key + " ", key + "!") is every "key ...".
    q = db.query(H1BEmployer).filter(
        (H1BEmployer.norm == key) | ((H1BEmployer.norm >= key + " ") & (H1BEmployer.norm < key + "!")))
    return q.all()


def _base(key: str) -> str:
    """The name without trailing words that don't identify the business ("magnite us" -> "magnite")."""
    words = key.split()
    while len(words) > 1 and words[-1] in GENERIC_TAIL:
        words.pop()
    return " ".join(words)


def match_rows(db: Session, company: str, chosen: str = ""):
    """Data Hub rows for a job's employer: the hand-picked name, else an automatic match.

    The name itself, plus names that continue it. After a one-word name only generic
    words may follow ("Globex" matches GLOBEX SOLUTIONS LLC, not GLOBEX HOSPITALITY GROUP:
    one-word names are often shared by unrelated businesses). After a longer name, anything.
    """
    if chosen:  # every spelling of the picked name ("ACME.COM SERVICES LLC" / "ACME COM SERVICES LLC")
        return db.query(H1BEmployer).filter(H1BEmployer.norm == norm_employer(chosen)).all()
    key = norm_employer(company)
    key = ALIASES.get(key, key)
    base = _base(key)
    if len(base) < 2:
        return []
    one_word = len(base.split()) == 1

    def fits(norm: str) -> bool:
        if norm == base:
            return True
        extra = norm[len(base):].split()
        return not one_word or all(w in GENERIC_TAIL for w in extra)

    return [r for r in _rows_for_norm(db, base) if fits(r.norm)]


def posting_says(text: str) -> tuple[str, str]:
    """("no_sponsorship" | "sponsors" | "", the words that said so).

    Scraped descriptions are sometimes HTML, so tags are dropped and entities decoded first.
    """
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = " ".join(text.split())
    for kind, pattern in (("no_sponsorship", _NO_SPONSOR), ("sponsors", _SPONSORS)):
        if m := pattern.search(text):
            start, end = max(0, m.start() - 60), min(len(text), m.end() + 60)
            return kind, ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")
    return "", ""


def _trend(per_year: list[int]) -> str:
    if len(per_year) < 3 or sum(per_year) < 5:
        return ""
    early = sum(per_year[:-2]) / (len(per_year) - 2)
    late = sum(per_year[-2:]) / 2
    if late > early * 1.25:
        return "up"
    if late < early * 0.75:
        return "down"
    return "flat"


def summary_for(db: Session, job: Job) -> dict:
    """What the Data Hub and the posting say about H-1B for one job."""
    posting, quote = posting_says(f"{job.description or ''} {job.summary or ''}")
    base = {"state": "no_data", "employers": [], "employer_count": 0, "years": [], "new_approved": 0,
            "new_denied": 0, "other_approved": 0, "trend": "", "cap_exempt": False, "chosen": job.h1b_name or "",
            "posting": posting, "posting_quote": quote}
    if job.h1b_name == IGNORE:
        return {**base, "state": "ignored"}
    years = imported_years(db)
    if not years:
        return base
    rows = match_rows(db, job.company or "", job.h1b_name or "")
    if not rows:
        return {**base, "state": "not_found", "years": [{"fy": y, "new_approved": 0, "new_denied": 0,
                                                          "other_approved": 0} for y in years]}
    by_year = {y: {"fy": y, "new_approved": 0, "new_denied": 0, "other_approved": 0} for y in years}
    weight: dict[str, int] = defaultdict(int)
    for r in rows:
        y = by_year.setdefault(r.fiscal_year, {"fy": r.fiscal_year, "new_approved": 0, "new_denied": 0, "other_approved": 0})
        y["new_approved"] += r.new_approved or 0
        y["new_denied"] += r.new_denied or 0
        y["other_approved"] += r.other_approved or 0
        weight[r.name] += (r.new_approved or 0) + (r.other_approved or 0)
    names = sorted(weight, key=lambda n: -weight[n])
    series = [by_year[y] for y in sorted(by_year)]
    return {
        **base, "state": "found", "employers": names[:5], "employer_count": len(names), "years": series,
        "new_approved": sum(y["new_approved"] for y in series), "new_denied": sum(y["new_denied"] for y in series),
        "other_approved": sum(y["other_approved"] for y in series),
        "trend": _trend([y["new_approved"] for y in series]),
        "cap_exempt": any(_CAP_EXEMPT.search(n) for n in names[:3]),
    }


def search(db: Session, q: str, limit: int = 12) -> list[dict]:
    """Employers whose name contains every word typed, busiest first (to pick a match by hand)."""
    words = [w for w in norm_employer(q).split() if w]
    if not words:
        return []
    query = db.query(H1BEmployer.name, H1BEmployer.state,
                     func.sum(H1BEmployer.new_approved), func.sum(H1BEmployer.other_approved))
    for w in words:
        query = query.filter(H1BEmployer.norm.contains(w))
    rows = query.group_by(H1BEmployer.name).order_by(
        func.sum(H1BEmployer.new_approved + H1BEmployer.other_approved).desc()).limit(limit).all()
    return [{"name": n, "state": s or "", "new_approved": int(a or 0), "other_approved": int(o or 0)}
            for n, s, a, o in rows]
