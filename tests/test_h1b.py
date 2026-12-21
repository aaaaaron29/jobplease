"""H-1B Data Hub import, employer matching, and the posting's sponsorship wording.

Employers and counts are fictional; the CSV layout matches the USCIS export.
"""

from datetime import date

import pytest

from backend import crud, h1b
from backend.db import SessionLocal
from backend.models import H1BEmployer, Job, Setting
from backend.schemas import JobCreate

HEADER = ("Employer (Petitioner) Name,Fiscal Year   ,Industry (NAICS) Code,Measure Names,Petitioner City,"
          "Petitioner State,Petitioner Zip Code,Tax ID,Line by line,Measure Values\n")


def export(year: int, rows: list[tuple[str, str, int, str]]) -> list[str]:
    """CSV lines: (employer, measure, value, state)."""
    lines = [HEADER]
    for name, measure, value, state in rows:
        lines.append(f'{name},{year},,{measure},SPRINGFIELD,{state},00000,1234,1,"{value:,}"\n')
    return lines


def year_rows(new: int, other: int = 0, name="GLOBEX SOLUTIONS LLC", state="IL"):
    return [(name, "New Employment Approval", new, state), (name, "New Employment Denial", 1, state),
            (name, "Continuation Approval", other, state), (name, "Change of Employer Approval", 2, state),
            (name, "Continuation Denial", 0, state)]


@pytest.fixture()
def db(anon_client):
    with SessionLocal() as session:
        session.query(H1BEmployer).delete()
        h1b._years_cache = None
        session.query(Setting).filter_by(key="h1b_imported_at").delete()
        session.query(Job).delete()
        session.commit()
        yield session


def load(db, data: dict[int, list]):
    h1b.import_years(db, list(data), open_lines=lambda y: export(y, data[y]), echo=lambda *_: None)


def test_default_years_are_the_last_five_complete_fiscal_years():
    assert h1b.default_years(date(2026, 11, 28)) == [2022, 2023, 2024, 2025, 2026]
    assert h1b.default_years(date(2026, 9, 30)) == [2021, 2022, 2023, 2024, 2025]


def test_import_adds_up_measures_and_locations(db):
    rows = year_rows(30, 10) + [("GLOBEX SOLUTIONS LLC", "New Employment Approval", 5, "TX")]
    load(db, {2025: rows})
    r = db.query(H1BEmployer).one()
    assert (r.name, r.norm, r.new_approved, r.new_denied, r.other_approved, r.state) == \
        ("GLOBEX SOLUTIONS LLC", "globex solutions", 35, 1, 12, "IL")
    # Re-importing a year replaces it.
    load(db, {2025: year_rows(7)})
    assert db.query(H1BEmployer).one().new_approved == 7


def test_summary_matches_company_and_shows_trend(db):
    load(db, {2022: year_rows(2), 2023: year_rows(3), 2024: year_rows(4), 2025: year_rows(20), 2026: year_rows(25)})
    job = crud.create_job(db, JobCreate(company="Globex Solutions", title="Data Analyst"))
    s = h1b.summary_for(db, job)
    assert s["state"] == "found" and s["employers"] == ["GLOBEX SOLUTIONS LLC"]
    assert s["new_approved"] == 54 and s["trend"] == "up" and [y["fy"] for y in s["years"]] == list(range(2022, 2027))
    # Shorter name on the job: prefix match.
    job.company = "Globex"
    assert h1b.summary_for(db, job)["employers"] == ["GLOBEX SOLUTIONS LLC"]


def test_exact_name_wins_over_prefix_matches(db):
    load(db, {2025: year_rows(40, name="INITECH INC") + year_rows(3, name="INITECH HOSPITALITY GROUP LLC")})
    job = crud.create_job(db, JobCreate(company="Initech", title="Software Engineer I"))
    assert h1b.summary_for(db, job)["employers"] == ["INITECH INC"]


def test_one_word_names_only_take_generic_continuations(db):
    load(db, {2025: year_rows(9, name="VANDELAY US LP") + year_rows(4, name="VANDELAY TECHNOLOGIES AND SOLUTIONS INC")
              + year_rows(30, name="VANDELAY CONSULTING GROUP INC") + year_rows(2, name="VANDELAY LOGIX INC")
              + year_rows(5, name="BLUE RIVER HEALTH PARTNERS LLC")})
    job = crud.create_job(db, JobCreate(company="Vandelay, Inc.US", title="Data Analyst"))
    assert sorted(h1b.summary_for(db, job)["employers"]) == ["VANDELAY TECHNOLOGIES AND SOLUTIONS INC", "VANDELAY US LP"]
    # Two-word names are distinctive enough to take any continuation.
    job.company = "Blue River"
    assert h1b.summary_for(db, job)["employers"] == ["BLUE RIVER HEALTH PARTNERS LLC"]


def test_not_found_alias_hand_pick_and_ignore(db):
    load(db, {2025: year_rows(12, name="INTERNATIONAL BUSINESS MACHINES CORPORATION")
              + year_rows(4, name="UMBRELLA LABS INC") + year_rows(2, name="UMBRELLA.LABS INC")
              + year_rows(1, name="IBM CONSULTING PARTNERS INC")})
    job = crud.create_job(db, JobCreate(company="IBM", title="Data Analyst"))
    assert h1b.summary_for(db, job)["employers"] == ["INTERNATIONAL BUSINESS MACHINES CORPORATION"]

    job.company = "Vandelay Industries"
    assert h1b.summary_for(db, job)["state"] == "not_found"
    job.h1b_name = "UMBRELLA LABS INC"  # picked by hand; covers every spelling of it
    assert h1b.summary_for(db, job)["new_approved"] == 6
    job.h1b_name = h1b.IGNORE
    assert h1b.summary_for(db, job)["state"] == "ignored"


def test_no_data_until_imported(db):
    job = crud.create_job(db, JobCreate(company="Globex", title="Data Analyst"))
    assert h1b.summary_for(db, job)["state"] == "no_data"


@pytest.mark.parametrize("text,kind", [
    ("We are unable to sponsor visas for this role.", "no_sponsorship"),
    ("This company does not sponsor H-1B.", "no_sponsorship"),
    ("Must be authorized to work in the US without current or future sponsorship.", "no_sponsorship"),
    ("Candidates must be authorized to work without visa sponsorship.", "no_sponsorship"),
    ("Sponsorship is not available.", "no_sponsorship"),
    ("U.S. citizenship required.", "no_sponsorship"),
    ("Visa sponsorship is available for this position.", "sponsors"),
    ("We will sponsor qualified candidates.", "sponsors"),
    ("Great benefits and a hybrid schedule.", ""),
])
def test_posting_says(text, kind):
    assert h1b.posting_says(text)[0] == kind


def test_posting_quote_drops_html():
    kind, quote = h1b.posting_says("<p>Globex is not sponsoring for work authorization at this time.</p><p></p>"
                                   "<p>The wage range is $60,000&nbsp;&ndash; $70,000.</p>")
    assert kind == "no_sponsorship" and "<" not in quote and "&" not in quote and "not sponsoring" in quote


def test_api_job_summary_search_and_pick(client, db):
    load(db, {2026: year_rows(9, name="GLOBEX SOLUTIONS LLC") + year_rows(1, name="GLOBEX FREIGHT INC")})
    job = crud.create_job(db, JobCreate(company="Globex Solutions", title="Data Analyst",
                                        description="Unable to sponsor at this time."))
    body = client.get(f"/api/jobs/{job.id}").json()
    assert body["h1b"]["state"] == "found" and body["h1b"]["posting"] == "no_sponsorship"
    assert client.get("/api/h1b/status").json()["years"] == [2026]

    found = client.get("/api/h1b/search", params={"q": "globex"}).json()
    assert [f["name"] for f in found] == ["GLOBEX SOLUTIONS LLC", "GLOBEX FREIGHT INC"]  # busiest first
    picked = client.patch(f"/api/jobs/{job.id}", json={"h1b_name": "GLOBEX FREIGHT INC"}).json()
    assert picked["h1b"]["employers"] == ["GLOBEX FREIGHT INC"] and picked["h1b"]["chosen"] == "GLOBEX FREIGHT INC"
