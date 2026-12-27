# jobplease

A self-hosted job application tracker. Paste a job URL and it scrapes the posting. Application emails from Gmail become jobs and status updates, waiting in an Inbox for approval. Deadlines and interviews from those emails go on a calendar, and each employer's H-1B sponsorship history is shown next to the job.

**[Live demo](https://aaaaaron29.github.io/jobplease/)**: runs entirely in the browser with fictional data, so you can click through everything. Changes reset on reload.

![Tracker table](docs/screenshots/tracker.png)

| Inbox: emails proposed as job updates | Upcoming: deadlines and interviews |
|---|---|
| ![Inbox](docs/screenshots/inbox.png) | ![Upcoming](docs/screenshots/upcoming.png) |

## Features

- **Paste-to-scrape:** the Greenhouse API and UltiPro's embedded data where they apply, JSON-LD, then HTML parsing, then headless Chromium, then an optional Claude fallback. Whatever it finds pre-fills an editable form.
- **Email capture:** reads Gmail (read-only), classifies application emails with Claude (confirmation, assessment, interview, offer, rejection), matches them to jobs, and proposes changes for **Approve / Edit / Dismiss**. Every change can be undone, and only metadata is stored, never email bodies.
- **One job per application:** URLs and emails are linked by requisition ID, Gmail thread, and company plus title. Duplicates can be merged.
- **Upcoming:** assessment deadlines and interview times read from emails, with a calendar and Google Calendar links.
- **H-1B history:** per-employer approvals from the USCIS H-1B Employer Data Hub, plus "no sponsorship" wording found in postings.
- **Views:** a sortable, filterable table; a drag-and-drop Kanban; a flow chart of where applications went; weekly goals; outreach contacts per job; CSV import and export.
- **Single user, password login:** runs locally, or as a Vercel frontend with a small VPS backend.

Details: [docs/FEATURES.md](docs/FEATURES.md). Design decisions: [docs/DECISIONS.md](docs/DECISIONS.md).

**Stack:** FastAPI, SQLAlchemy and SQLite · React, Vite, TypeScript and Tailwind · Playwright · Gmail API · Anthropic API.

## Quick start

Requires Python 3.11+ and Node 18+.

```bash
git clone https://github.com/aaaaaron29/jobplease.git
cd jobplease

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
cd frontend && npm install && cd ..

cp .env.example .env                 # Windows: copy .env.example .env
python -m backend.cli set-password   # min. 12 characters; restart the server after changing it

cd frontend && npm run build && cd ..
python app.py                        # http://127.0.0.1:8000
```

With [invoke](https://www.pyinvoke.org/) installed (`pip install invoke`), the same steps are `invoke install` and `invoke run`. For hot reload, run `invoke dev` and open http://127.0.0.1:5173.

The tracker works without anything else: add jobs by URL or by hand. The integrations below are optional.

## Optional setup

All settings are environment variables, loaded from `.env`. See [.env.example](.env.example).

**Claude (`ANTHROPIC_API_KEY`).** Needed for email classification and the scraper's last-resort tier. The default model is `claude-haiku-5-5` (`LLM_MODEL`). Setting a low monthly spend limit on the key is recommended.

**Gmail.**
1. In a Google Cloud project, enable the Gmail API, create an OAuth client of type *Desktop app*, and save it as `client_secret.json` in the repo root. The app only ever requests the `gmail.readonly` scope.
2. Set `GMAIL_ACCOUNT` to the inbox to read. Sign-ins to any other account are rejected.
3. Run:
   ```bash
   python -m backend.cli gmail-auth           # browser sign-in, saves token.json
   python -m backend.cli gmail-auth --check
   ```
4. The app checks for new mail every `EMAIL_POLL_MINUTES`. **Check now** in the Inbox runs a check immediately.

`client_secret.json`, `token.json`, `.env`, and `jobs.db` are gitignored. Never commit them.

**H-1B data.** `python -m backend.cli import-h1b` downloads five fiscal years from USCIS (about 100 MB per year, streamed; about 40 MB is kept in `jobs.db`).

## Hosting

To use it from several devices, deploy the backend to a Linux VPS (systemd, Caddy for HTTPS, nightly backups) and the frontend to Vercel. On the server, set `APP_ENV=production` and `ALLOWED_ORIGINS` to the frontend's URL. In Vercel, set `BACKEND_URL` to the server's HTTPS address. The runbook and service files are in [deploy/](deploy/README.md).

## Demo build

The demo is the normal frontend built with `VITE_DEMO=1`. API calls are answered in the browser by [frontend/src/demo/](frontend/src/demo/), which holds only fictional data. None of it is included in the normal build.

```bash
cd frontend
npm run dev:demo      # http://127.0.0.1:5173, no backend needed
npm run build:demo    # static files in frontend/dist-demo/
```

[.github/workflows/demo.yml](.github/workflows/demo.yml) publishes it to GitHub Pages on every push to `main` that changes the frontend.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use a temporary database and never touch `jobs.db`.

## Project layout

```
backend/            FastAPI app, models, CLI, email ingest, H-1B, scraper/
frontend/src/       React app; components/, lib/, demo/
deploy/             VPS install, systemd units, backup and restore
docs/               features, design decisions, screenshots
tests/              pytest suite
app.py              production launcher (serves frontend/dist)
```

## License

[MIT](LICENSE)
