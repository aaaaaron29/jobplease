# Features and internals

Detailed behaviour behind the summary in the [README](../README.md).

## Time zones

Datetimes are stored and sent by the API in UTC (with a `Z` suffix). Calendar days are computed in `APP_TIMEZONE` (default `America/New_York`, i.e. EST/EDT): the date applied taken from an email, "today" and week boundaries on the Goals tab, and new jobs' default date. The browser shows every date and time in that zone, whatever the device's own setting, and the header shows the zone (e.g. "EST").

## Login and sessions

Every API route except `/api/health` and `/api/auth/*` requires a signed-in session. Set the password once, then restart the server:

```bash
python -m backend.cli set-password      # prompts; minimum 12 characters
```

This stores only an Argon2 hash (`APP_PASSWORD_HASH` in `.env`) and signs out every existing session. Running it again changes the password.

- **Sessions:** a random token in an `HttpOnly`, `SameSite=Lax` cookie, valid for `SESSION_DAYS`. The database stores only its SHA-256.
- **Lockout:** after 5 consecutive failed logins, login locks for 1, then 5, then 15 minutes.
- **Cross-site requests:** write requests must come from an origin in `ALLOWED_ORIGINS` and send JSON.
- **Production:** set `APP_ENV=production` (secure cookies, no `/docs`) and `ALLOWED_ORIGINS` to the public frontend URL.

## Features

- **Paste-to-scrape:** drop a job URL, the scraper tries the Greenhouse Job Board API (Greenhouse links) or the posting JSON embedded in UltiPro pages → JSON-LD → HTML parsing → headless Chromium → LLM extraction. Whatever it gets pre-fills an editable form.
- **One job per application:** a pasted URL and the application's emails feed the same job.
  - Jobs and emails are linked by posting or requisition ID (e.g. a Greenhouse job number, "Req. ID: 4821", Workday `R0456789`), Gmail thread, and company plus title.
  - A confirmation email moves a Saved job to Applied instead of creating a duplicate.
  - Pasting the URL of a job that already exists, for example one created from an email, offers to fill in its missing details without overwriting anything.
  - Creating a job by hand runs the same check first and offers **Merge into this job** or **Create a separate job anyway**. Matching works even when the scraped company name differs from the email's, e.g. a careers subdomain.
  - **Merging duplicates:** when an email created a second copy of a job, the job panel shows **Possible duplicate** with a **Merge** button (or search any job via **Merge with another job…**). The job added by hand is kept and its blank fields are filled; emails, contacts, and IDs move over; the status moves forward if the duplicate got further (e.g. a rejection); the duplicate is deleted. Each moved email can still be undone from the Inbox.
  - **Company-name cleanup:** when an email links to a job added from a URL, a scraped company name such as a legal entity ("0012 Acme Holdings, L.L.C."), a domain, a careers subdomain, an internal unit ("Acme Corp. (US-East)"), or odd casing is replaced with the email's name.
    - This happens only on high confidence: the classifier is ≥ 90% sure, and the names are related, or the email matched by job ID, by thread, or by hand.
    - Names typed by hand are never changed, and undoing the email restores the old name.
    - `python -m backend.cli clean-company-names [--apply]` does the same for existing jobs.
  - The **Tracking** column (and the job panel) shows, for each job:
    - Who added it: **Added by you**, **Email confirmed** (created from a confirmation email), or **You + email** (both).
    - **No confirmation yet** when a job you marked Applied never received a confirmation email.
    - The latest email update, e.g. **Rejected · Nov 24** or **Interview · Nov 26**, plus **N to review** when matching emails wait in the Inbox.
  - The job panel lists every email about the job, and its status history names the email behind each change.
- **Upcoming (deadlines and interviews):** the **Upcoming** button in the header opens a drawer with a month calendar and a list grouped into No date, Overdue, Today, Next 7 days, and Later.
  - Dates come from emails: Claude reads deadlines and booked times ("submit by Jan 11, 11:59 PM CST", "within 48 hours", "Tuesday at 2:00 PM ET"), converting the stated timezone to `APP_TIMEZONE`. The Inbox shows the date, and approving the email adds it to Upcoming; undoing the email removes it.
  - An email that asks for something (an assessment, booking an interview) without a date, or with a date that can't be read, is listed first under **No date, do soon**. Reminder emails don't add a second item, and a dated email for the same job replaces it. Leaving the date blank when adding by hand does the same.
  - Items can also be added by hand, edited, marked done, opened in Gmail, or added to Google Calendar (an event for interviews, an all-day entry for deadlines).
  - The header badge counts what's due within a week (red when something is overdue), and the Tracker page shows a banner for anything due within 48 hours.
  - `python -m backend.cli backfill-deadlines` finds dates in assessment, interview, and offer emails stored before this existed.
- **H-1B sponsorship:** each job shows the employer's H-1B record from the [USCIS H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub) for the last 5 complete fiscal years.
  - The table and kanban show a badge: **H-1B 142 new** (new-employment approvals, i.e. lottery or cap-exempt hires; green from 25), **H-1B transfers only** (extensions and transfers but no new hires), **No H-1B record**, or **No sponsorship** when the posting says so ("unable to sponsor", "without sponsorship", "U.S. citizenship required").
  - The job panel shows approvals per year, the matched USCIS employer names, and the posting's wording. If the match is wrong, search the Data Hub names and pick one, or hide it for that job.
  - Matching is done in code (no LLM): the normalised company name, then names that start with it ("Globex" → "GLOBEX SOLUTIONS LLC"), plus a few abbreviations ("IBM"). After a one-word name only generic words may follow ("Globex US LP" yes, "Globex Hospitality Group" no), since one-word names are often shared by unrelated businesses.
  - The data shows approved and denied petitions per employer, not lottery registrations or odds. Universities and their nonprofits are cap-exempt (no lottery).
  - `python -m backend.cli import-h1b` downloads the data (about 100 MB per year, streamed and added up; only per-employer totals are kept, about 40 MB in `jobs.db`). Re-run it once a year after a fiscal year closes (Sep 30).
- **Tracking fields:** title, company, location, work mode, salary, status, date applied, notes, resume version, priority (1–5 stars), URL, full description + summary.
- **Statuses:** Saved → Applied → Assessment → Phone Screen → Interview → Offer → Rejected → Ghosted. Assessment covers online or virtual assessments, coding tests, and take-homes.
- **Three views:**
  - **Table:** sortable, filterable, full-text search, bulk status update + bulk delete.
  - **Kanban:** drag-and-drop cards between status columns (`@dnd-kit`).
  - **Flow:** a chart of where applications went: Applied, Heard back (assessment, phone screen or later), Interview, Offer, with the jobs that stopped at each stage split into Rejected, Ghosted and Waiting. Each job counts once, at the furthest stage in its status history. It follows the current filters; clicking a block lists its jobs, and a table below gives the same numbers.
- **Stats bar:** totals per status, response rate, average days in current status.
- **Follow-up reminders:** jobs in "Applied" with no update for *N* days are flagged with an icon and surfaced in a banner. Threshold is configurable in **Settings** (gear icon, top right).
- **Status history:** every status change is logged with a timestamp (used for accurate avg-time-in-status).
- **Export:** "Export CSV" button downloads everything.
- **Import:** "Import CSV" adds jobs from a CSV whose first row names the columns (the Export CSV names, plus common ones like `job_title` or `applied_date`). It previews the rows, skips jobs already tracked under the same company and title, and asks what to record for statuses the app does not have, keeping the original in the notes. Columns such as `interview_date` and `rejected_date` become lines in the notes. It runs in the browser through the existing API, so the backend needs no change.
- **Toasts** for every save, delete, status change, and scrape outcome.
- **Email capture (Inbox tab):** with Gmail connected and an Anthropic key set, the app checks the inbox every `EMAIL_POLL_MINUTES` (default 10). **Check now** runs a check immediately, and `python -m backend.cli poll-email` runs one from the command line.
  - A prefilter keeps only likely application emails: ATS senders such as Greenhouse, Lever, and Workday; subjects mentioning an application or interview; and phrases like "thank you for applying". `poll-email --rescan-days N` re-checks mail skipped by an earlier prefilter. Claude extracts company, role, and event type: confirmation, rejection, assessment, interview, offer.
  - Each email is matched to a job by company, role, and Gmail thread, and becomes a proposal: add a job, move a status forward, or needs a decision.
  - Proposals wait in the Inbox for **Approve**, **Edit**, or **Dismiss**. Every applied change is logged in status history and can be undone.
  - **Auto-apply** (off by default) applies confirmations and rejections that are at least 85% certain and clearly matched. Interviews and offers always need approval, and statuses never move backwards automatically.
  - Only metadata and extracted fields are stored, never email bodies. See [PRIVACY.md](PRIVACY.md).

## Project layout

```
job-tracker/
  app.py                  # production launcher
  tasks.py                # invoke tasks
  Makefile
  requirements.txt
  .env.example
  jobs.db                 # created on first run
  backend/
    main.py               # FastAPI app, mounts frontend/dist
    db.py                 # SQLAlchemy engine + init
    config.py             # settings from environment / .env
    auth.py               # login, sessions, CSRF guard
    cli.py                # set-password, gmail-auth, poll-email, backfill-refs, backfill-deadlines, clean-company-names, import-h1b
    company_names.py      # high-confidence company-name cleanup from emails
    deadlines.py          # due dates from emails, timezones, Upcoming rows
    gmail.py              # Gmail OAuth token handling (read-only)
    h1b.py                # USCIS H-1B Data Hub import, employer matching, posting wording
    email_poller.py       # fetch new mail via Gmail history IDs
    email_ingest.py       # prefilter, matching, apply / undo
    llm.py                # Anthropic structured-output calls
    refs.py               # posting / requisition IDs from URLs and email text
    timeutil.py           # UTC storage, APP_TIMEZONE calendar days
    migrations.py         # PRAGMA user_version migrations
    models.py             # Job, StatusHistory, EmailEvent, Setting, ...
    schemas.py            # Pydantic
    crud.py               # DB operations
    routes/
      jobs.py             # CRUD + scrape + bulk
      stats.py            # dashboard metrics
      settings.py
      export.py           # CSV download
      email.py            # Inbox: list, apply, dismiss, undo, poll
      deadlines.py        # Upcoming: list, add, edit, done, delete
      h1b.py              # H-1B import status, employer search
    scraper/
      orchestrator.py     # tier dispatcher
      greenhouse.py       # Greenhouse Job Board API
      ultipro.py          # UltiPro embedded posting JSON
      text_fields.py      # salary and work-mode guesses from text
      jsonld.py           # JobPosting structured data
      html_parse.py       # BS4 fallback
      playwright_scrape.py# headless render
      llm_extract.py      # Claude fallback
  frontend/
    package.json
    vite.config.ts
    tailwind.config.js
    src/
      App.tsx
      api.ts
      types.ts
      components/
        InboxView.tsx
        MergeJobs.tsx       # merge a duplicate job
        Upcoming.tsx        # deadlines drawer, calendar, banner
        H1B.tsx             # H-1B badge and job panel section
        MatchPrompt.tsx     # "already tracked?" after a scrape
        SourceIcons.tsx
        ScrapeBar.tsx
        StatsBar.tsx
        TableView.tsx
        KanbanView.tsx
        FlowView.tsx
        JobPanel.tsx
        SettingsModal.tsx
        Stars.tsx
        Toast.tsx
      lib/utils.ts
      demo/               # static demo only: fictional data + in-browser stand-in for the API
```

## Notes on scraping

- **Greenhouse:** job pages carry no JSON-LD, so Greenhouse links go to the public Job Board API, which gives the real company name, location, posted date and any pay range.
- **UKG Pro Recruiting (UltiPro):** pages are rendered by JavaScript but embed the posting as JSON, which gives the title, location, description, posted date and pay fields. The company name is not in it, so it comes from the employer's logo link (e.g. acme.edu), expanded to the full name the description uses ("Acme University").
- **Lever, Ashby:** usually have clean JSON-LD → tier 1 succeeds.
- **Salary and work mode:** when a page does not give them as data, they are read from the description: pay ranges near words like "salary" are preferred, and company figures such as "$200M in ARR" are skipped.
- **LinkedIn:** aggressively blocks; Playwright may render but content can still be gated. The LLM tier helps, otherwise paste manually.
- **Workday:** JS-rendered → Playwright is the realistic path.
- **Indeed:** mixed; varies by listing.

If a scrape returns partial data, the form opens with whatever was extracted and you can fill in the rest before saving.

## Resetting

Delete `jobs.db` to wipe everything and start fresh. Settings (follow-up days, Gmail history position, auto-apply) live in the same file, so the next email check backfills again.

## Health check

`GET /api/health` returns `{"status": "ok", "db": true}`, or HTTP 503 when the database is unreachable.

