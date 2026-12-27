"""Greenhouse API tier and the shared salary / work-mode guesses (fictional postings)."""

import json

from backend.scraper.greenhouse import greenhouse_ids, scrape_greenhouse
from backend.scraper.text_fields import find_salary, find_work_mode


def test_greenhouse_ids():
    assert greenhouse_ids("https://job-boards.greenhouse.io/examplecorp/jobs/1234567") == ("examplecorp", "1234567", False)
    assert greenhouse_ids("https://boards.greenhouse.io/examplecorp/jobs/42?gh_src=x") == ("examplecorp", "42", False)
    assert greenhouse_ids("https://job-boards.eu.greenhouse.io/examplecorp/jobs/42") == ("examplecorp", "42", True)
    assert greenhouse_ids("https://boards.greenhouse.io/embed/job_app?for=examplecorp&token=42") == ("examplecorp", "42", False)
    assert greenhouse_ids("https://examplecorp.com/careers?gh_jid=42") is None
    assert greenhouse_ids("https://jobs.lever.co/examplecorp/abc") is None


POSTING = {
    "title": "Platform Engineer",
    "company_name": "Example Corp",
    "location": {"name": "Denver, Colorado"},
    "first_published": "2026-12-01T09:00:00-05:00",
    "pay_input_ranges": [],
    "content": "&lt;p&gt;Example Corp passed $50M in revenue.&lt;/p&gt;&lt;p&gt;We work in-office four days a week.&lt;/p&gt;"
               "&lt;p&gt;The base salary range for this role is $120K &amp;ndash; $150K annually.&lt;/p&gt;",
}


def test_scrape_greenhouse_uses_the_api():
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps(POSTING)

    d = scrape_greenhouse("https://job-boards.greenhouse.io/examplecorp/jobs/42", fetch)
    assert calls == ["https://boards-api.greenhouse.io/v1/boards/examplecorp/jobs/42?pay_transparency=true"]
    assert d["company"] == "Example Corp"
    assert d["location"] == "Denver, Colorado"
    assert d["work_mode"] == "Onsite"
    assert d["salary"] == "$120K – $150K annually"
    assert d["date_posted"] == "2026-12-01"
    assert "four days a week" in d["description"] and "&lt;" not in d["description"]


def test_scrape_greenhouse_prefers_pay_ranges():
    posting = {**POSTING, "pay_input_ranges": [{"min_cents": 9000000, "max_cents": 11000000, "currency_type": "USD"}]}
    d = scrape_greenhouse("https://boards.greenhouse.io/examplecorp/jobs/42", lambda u: json.dumps(posting))
    assert d["salary"] == "$90,000 – $110,000"


def test_scrape_greenhouse_falls_through():
    assert scrape_greenhouse("https://example.com/job/1", lambda u: "{}") is None
    assert scrape_greenhouse("https://boards.greenhouse.io/examplecorp/jobs/42", lambda u: None) is None
    assert scrape_greenhouse("https://boards.greenhouse.io/examplecorp/jobs/42", lambda u: "not json") is None


def test_find_salary():
    assert find_salary("We raised $80M. Salary: $100,000 - $130,000 per year.") == "$100,000 - $130,000 per year"
    assert find_salary("Reached $200M in ARR and a $1.5B valuation.") == ""
    assert find_salary("Includes a $50 stipend.") == ""
    assert find_salary("Pay rate: $28/hr") == "$28/hr"
    assert find_salary("") == ""


def test_find_work_mode():
    assert find_work_mode("Remote - US", "") == "Remote"
    assert find_work_mode("", "This is a hybrid role, three days in office.") == "Hybrid"
    assert find_work_mode("", "We have an in-office work environment.") == "Onsite"
    assert find_work_mode("", "This is a fully remote position.") == "Remote"
    assert find_work_mode("Austin, TX", "Great benefits.") == ""


# ── UltiPro ──────────────────────────────────────────────────────────────────

from backend.scraper.ultipro import is_ultipro, parse_ultipro  # noqa: E402


def _ultipro_page(**over):
    opp = {
        "Title": "Data Engineer",
        "Locations": [{"LocalizedName": "Madison, WI", "Address": {"City": "Madison", "State": {"Code": "WI"}}}],
        "PostedDate": "2026-12-10T15:00:00Z",
        "Description": "<p>Lakeview College, a private college, seeks a Data Engineer.</p>"
                       "<p>Lakeview offers a hybrid schedule.</p><p>Salary range: $70,000 - $85,000 annually.</p>",
        "CompensationAnnualMinimum": None, "CompensationAnnualMaximum": None,
        "PayRangeVisible": False, "PayRange": {"PayRangeMinimum": None, "PayRangeMaximum": None},
        **over,
    }
    return ("<html><script>var x = { logoHref: 'https://www.lakeview.edu/', };"
            f"opportunity = new US.Opportunity.CandidateOpportunityDetail({json.dumps(opp)});</script></html>")


def test_is_ultipro():
    assert is_ultipro("https://recruiting.ultipro.com/abc123/JobBoard/x/OpportunityDetail?opportunityId=y")
    assert is_ultipro("https://recruiting2.ultipro.com/abc123/JobBoard/x")
    assert not is_ultipro("https://example.com/jobs/1")


def test_parse_ultipro():
    d = parse_ultipro(_ultipro_page())
    assert d["title"] == "Data Engineer"
    assert d["company"] == "Lakeview College"
    assert d["location"] == "Madison, WI"
    assert d["work_mode"] == "Hybrid"
    assert d["salary"] == "$70,000 - $85,000 annually"
    assert d["date_posted"] == "2026-12-10"


def test_parse_ultipro_pay_fields_and_fallbacks():
    d = parse_ultipro(_ultipro_page(CompensationAnnualMinimum=60000, CompensationAnnualMaximum=75000,
                                    Description="<p>Join our team.</p>"))
    assert d["salary"] == "$60,000 – $75,000 a year"
    assert d["company"] == "Lakeview"  # no full name in the text: the domain's name
    assert parse_ultipro("<html>no posting</html>") is None
