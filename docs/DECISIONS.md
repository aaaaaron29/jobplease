# decisions

running log of the bigger choices in this project, what i picked, what else was on the table, and why. new stuff goes at the bottom. if i change my mind on something i'll mark it superseded and link the new one instead of deleting it

setup is in the [README](../README.md) and the details in [FEATURES.md](FEATURES.md), this is more the why behind it

---

## 1. fastapi + sqlite + react, all local, one process

it's one person's job search, like tens to a few hundred jobs. didn't need anything big

- **options:** hosted db (postgres / supabase type thing) w/ a separate api, next.js full stack, or fastapi + sqlite w/ the react build served by fastapi
- **went with:** fastapi + sqlite + react (vite), runs w/ one command (`invoke run`)
- **why:** sqlite is one file, easy to back up and poke at. python made sense bc the scraping, gmail client and anthropic sdk are all python anyway. serving the frontend from the api means one process one port locally
- **downside:** sqlite only does one writer at a time. fine for me + the poller, would need rethinking if this ever became multi user

## 2. hand written migrations instead of alembic

- **options:** alembic, nuking the db on schema changes, or a small list of migration functions numbered w/ sqlite's `PRAGMA user_version`
- **went with:** `backend/migrations.py`, append only, each one safe to rerun. new tables come from `create_all`, migrations only change existing ones
- **why:** schema is small and barely changes. alembic is a lot of setup + its autogenerate is kinda janky w/ sqlite's limited `ALTER TABLE`. nuking the db loses real data. `user_version` is just built into sqlite
- **downside:** no downgrades, rollback = restore a backup (`deploy/restore.sh`)

## 3. vercel frontend + vps backend, joined by a rewrite

wanted to use it from my phone / any device w/ a login

- **options:** everything on vercel (serverless), everything on the vps, a managed host (render, fly, railway), or split it
- **went with:** static frontend on vercel, api + poller + db on a vps i already had, vercel forwards `/api/*` to the vps
- **why:** serverless can't hold a sqlite file or run a poller that sits there checking email. i already pay for the vps so a managed host is extra money for one user. the rewrite makes the api same origin for the browser so cookies just work and no cors stuff
- **downside:** two places to deploy. the vps address lives in a vercel env var (`BACKEND_URL`) and a tiny middleware (`frontend/middleware.ts`) does the forwarding, so it never has to be in the repo

## 4. sharing the vps w/ another project, fenced off

the vps already runs another project in prod and that can't break

- **went with:** its own user under systemd, bound to `127.0.0.1:8010` behind the existing reverse proxy, `MemoryMax=1G`, `CPUQuota=100%`, `Nice=10`, plus sandboxing. install script only touches `/opt/jobtracker`, its user and its own units. back up the other project first b4 installing anything
- **why:** if this app spikes memory (chromium was the big risk, see 14) it shouldn't take the other thing down. localhost binding means nothing's exposed except thru the proxy
- **didn't do:** second vps (more money) or docker (more moving parts on a server that isn't set up that way)

## 5. one password + server side sessions

- **options:** google sign in / some oauth provider, jwts, or one password w/ server side sessions
- **went with:** argon2 hash of one password in the env, random session token in an `HttpOnly` `SameSite=Lax` cookie, only the token's sha-256 gets stored. plus lockout after failed logins and a csrf check (writes have to come from an allowed origin and send json)
- **why:** it's just me, don't need an identity provider. server side sessions can actually be revoked, changing the password logs every device out, jwts can't do that w/o extra stuff. storing only the hash means a leaked db doesn't leak live sessions. also no `SESSION_SECRET` to deal w/

## 6. gmail api, read only, separate careers inbox

- **options:** imap w/ an app password, forwarding to some parsing service, gmail api w/ bigger scopes, or gmail api read only on a dedicated inbox
- **went with:** `gmail.readonly` only, on an inbox i only use for applications. oauth client is a desktop app, sign in happens once on my computer and the server only refreshes `token.json`. signing into the wrong account gets rejected
- **why:** least access possible, it can never send or delete anything. separate inbox keeps personal mail out of it completely, better for privacy and way less noise for the classifier. app passwords = full mailbox access and are getting phased out anyway, forwarding services see every email
- **note:** consent screen is set to *in production* bc *testing* mode kills refresh tokens after 7 days

## 7. polling gmail every 10 min w/ history ids

- **options:** gmail push notifications thru pub/sub, a cron job relisting recent mail, or a background thread using the history api
- **went with:** background thread every `EMAIL_POLL_MINUTES` (10), only grabs what changed since the last history id. if that id expires it falls back to the last 7 days
- **why:** push needs a public https endpoint + a pub/sub topic, more setup and more attack surface just to save a few minutes. history ids make each check cheap and exact. lists use `in:anywhere` bc ats emails actually land in spam/promotions sometimes and early on it missed real confirmations bc of that
- **downside:** up to 10 min delay. theres also a cap per poll (`EMAIL_MAX_PER_POLL`) so a big backlog can't run up the llm bill all at once, the history id only moves forward once everything's done

## 8. cheap prefilter b4 the llm

- **went with:** an email has to match a known ats / assessment platform sender, an application looking subject, or an application phrase in the subject or preview b4 it ever hits the llm. linkedin and indeed only pass w/ application related subjects
- **why:** most of the inbox is newsletters, job alerts and marketing. rules are free and cut most of it so the llm bill stays near zero
- **downside:** rules miss stuff. e.g. a rejection from a generic no-reply address, or a screening invite from an employer's own job alert domain. every miss turned into a test case + a wider rule, and `poll-email --rescan-days N` rechecks mail an older filter skipped. b4 widening a rule i check it against recent mail to make sure it doesn't let junk in

## 9. one llm call per email, no tools

- **options:** an agent w/ tools that looks up jobs and updates statuses itself, or one call that fills a fixed form and code decides what happens
- **went with:** one `messages.parse` call per email that returns a fixed schema (is it about an application, event type, company, role, job id, confidence, summary, due date). the model gets no tools
- **why:**
  - prompt injection. email text is untrusted, with no tools the worst a sketchy email can do is fill in wrong fields, which the matching rules then check. it can't actually do anything
  - every change to the tracker comes from code i can read, test and undo (11, 12)
  - cheap, one short call per relevant email
- scraper's llm fallback works the same way. refusals / cut off outputs don't get retried so one bad email can't jam the queue

## 10. haiku on low effort instead of a bigger model

- **options:** opus or haiku (the scraper used openai b4 this)
- **went with:** `claude-haiku-5-5` w/ `LLM_EFFORT=low`, changeable w/ `LLM_MODEL` / `LLM_EFFORT`. one provider for email + scraping
- **why:** it's narrow extraction into a fixed form. ran both on 24 real emails and haiku agreed w/ opus on 23, way cheaper and faster. one provider = one key one sdk
- **revisit if** the inbox starts showing wrong classifications more than once in a while

## 11. matching + status rules are code, not the model

code decides which job an email belongs to, in this order:

1. same posting / req id. ids 8+ chars match even if company names differ, shorter ones need the same company
2. same gmail thread
3. a saved job w/ a similar title (≥ 0.6)
4. company + role

other rules:

- a confirmation for a role under 0.9 similar at the same company = a **new** application. two roles at one company are two apps
- a specific title (4+ words, ≥ 0.95 similar) under a different company name only gets *suggested* in review, never auto applied. scraped pages show legal entities or careers subdomains instead of the actual employer all the time
- statuses only move forward (saved → applied → assessment → phone screen → interview → offer). nothing leaves rejected on its own

**why:** these can be unit tested w/ fake cases, explained in the inbox ("same job ID", "only job at this company") and tweaked when something real goes wrong. pretty much every threshold here came from an actual mistake, like two roles getting merged into one job or a dupe getting created bc the scraped company name didn't match the email

## 12. review first, auto apply only the safe stuff, undo everything

- **went with:** every email shows up in the inbox as a proposal (approve, edit, dismiss). auto apply is off by default, when on it only does confirmations and rejections at ≥ 0.85 that are clearly matched. interviews, offers and assessments always need me to approve. every applied change saves enough to undo it (old status, old company name, whether the email made the job)
- **why:** build trust b4 automating. the stuff worth automating is frequent and low stakes, the rare important ones (interview, offer) are worth a quick look. undo makes mistakes cheap which is what makes automating ok in the first place

## 13. merged url capture w/ email instead of building an extension

original plan had a browser extension for one click saving

- **options:** chrome/firefox extension, or keep the paste a url scraper and make it feed the same job as the emails
- **went with:** merging the two. pasting a url fills the job's details, later emails update that same job (matched per 11). extension's pushed to later
- **why:** an extension would duplicate something that already works and add store review, permissions and cross browser upkeep. the actual problem was url jobs and email jobs not knowing about each other. merging them fixed dupes, gave email created jobs their posting details, and nothing new to install
- **later:** a small extension is still worth it for one click saving + logging which resume i used. full form autofill is out of scope, every ats needs its own fragile adapter and simplify already does that

## 14. tiered scraper, no playwright on the server

- **went with:** json-ld `JobPosting` data first, then html parsing, then headless chromium (playwright), then the llm, each only if the last one came back incomplete. playwright is off on the vps (`SCRAPE_PLAYWRIGHT=0`)
- **why:** most ats pages have json-ld which is exact and free. chromium is slow and eats memory, which is the main risk to the shared server (4). datacenter ips also get blocked by the exact sites that need it. partial results still prefill the form so a failed tier never loses anything

## 15. store email metadata + extracted fields, never bodies

- **went with:** db keeps sender, subject, gmail's ~200 char preview, the extracted fields and a link back to gmail. bodies are only read while classifying, cut to `EMAIL_BODY_CHARS`, never stored or logged
- **why:** gmail is the source of truth for the actual content. not storing bodies means a copied db or backup can't expose much, and keeps [PRIVACY.md](../PRIVACY.md) simple and actually true

## 16. utc storage, one timezone for calendar days

apps i sent late at night eastern were counting as the next day in utc, 14 dates were off by one

- **went with:** everything's stored in utc and the api sends it w/ a `Z`. anything that's a *calendar day* is worked out in `APP_TIMEZONE` (default `America/New_York`): date applied, "today", week boundaries, deadlines. the browser shows everything in that zone no matter what the device is set to
- **why:** utc storage is unambiguous and doesn't care where the server is. one display zone means my phone and laptop always show the same days. it's single user so one zone is just correct, not a shortcut

## 17. only fix scraped company names on high confidence

scraped company names are often a legal entity ("0012 Acme Holdings, L.L.C."), a domain, a careers subdomain or weird casing, while the email just says the normal name

- **went with:** when an email links to a job added from a url, the email's company name replaces the scraped one only if:
  - the classifier is ≥ 90% sure, and
  - the names are related (shared words, one contains the other, initials) or the email matched by job id, thread, or by hand
- names i typed myself never get touched, undoing the email puts the old name back, and `clean-company-names` previews b4 applying
- **why:** clean names make the table readable and help future matching, but a wrong rename is worse than an ugly name so the bar is high and it's reversible

## 18. dupes: check b4 creating, merge after

if the confirmation email shows up b4 i add the job myself, both paths make a job

- **went with:**
  - b4 creating a job by hand or from a url, it checks for likely matches and offers **merge into this job** (only fills blanks, keeps status + history), **open it**, or **create a separate job anyway**
  - for dupes that slip thru, the job panel suggests matches w/ a **merge** button. the job i added by hand is kept, emails / contacts / deadlines / ids move over, status only moves forward if it's progress (11), and moved emails can still be undone w/o ever deleting the kept job
- **didn't do:** auto merging on a match (too risky w/ similar roles at one company, see 11), or the old way of undoing the email in the inbox and reapplying it to the right job (works but it's a bunch of steps)

## 19. assessment status between applied and phone screen

- **went with:** an **assessment** status (rank 2) for online / virtual assessments, coding tests, voice screens and take homes. a one time migration bumped applied jobs that already had an assessment email
- **why:** assessments were getting shoved into applied (losing info) or phone screen (overstating progress). they're their own common stage w/ their own deadlines (20)

## 20. deadlines come from the same llm call, calendar thru links

assessment and interview emails have dates in them ("submit by Jan 11, 11:59 PM CST", "within 48 hours") that were easy to lose track of

- **extraction:** the existing classify call also returns deadline vs scheduled, the date, time, and the timezone as written. a few extra output tokens, not a second call
- **parsing happens in code, not the model:**
  - timezone abbreviations map to zones not fixed offsets, so "CST" written in july still means central time
  - offsets like "UTC+1" work
  - unknown zones fall back to `APP_TIMEZONE`
  - date w/ no time = 11:59 PM local
  - dates more than a day b4 the email or 400+ days after get tossed as misreads
- **no date given:** if an email asks me to do something (take an assessment, book an interview) but doesn't give a date, or the date can't be read, it still goes in upcoming as "no date, do soon" at the top. a reminder email doesn't make a second one, and a real date replaces it. didn't just skip those bc "do this whenever" emails are exactly the ones that slip
- **when it shows up:** a deadline row gets made when i approve the email and removed if i undo it. pending emails show their date in the inbox and the upcoming drawer says how many are waiting
- **calendar:** google calendar "add event" links, 1 hr event for interviews, all day entry for deadlines
- **didn't do:** google calendar api (needs a new oauth scope w/ write access, breaks the read only thing from 6) or an `.ics` feed (needs a public url or token). links need no access at all

## 21. fake data in the repo, checked b4 every push

i built it against my real inbox, and the repo is public

- **went with:** comments, tests, docs and commit messages use made up companies and ids in realistic formats, never real applications or my personal info. `scripts/prepublish_check.py` scans the files and git history for:
  - secrets
  - files that shouldn't be there
  - every company and job id in my local `jobs.db`
  - anything in a gitignored denylist
- the public repo started from a fresh single commit, so nothing from the private history came along
- **why:** realistic formats keep the tests meaningful (real id shapes, real email wording) w/o leaking my job search. checking against the live db catches stuff a fixed blocklist would miss
- **known issue:** company names that are also normal words (like one named the same as a css keyword) throw false positives, those need a manual look

## 22. h1b check from uscis data, no llm

wanted to know up front if a company actually sponsors h1b b4 spending time on an app

- **options:** ask claude per job (it'd be guessing from training data), scrape a third party h1b site, or use the public uscis h1b employer data hub
- **went with:** the data hub. `import-h1b` pulls the last 5 complete fiscal years as csv straight from their tableau export, adds it up per employer while it streams, and keeps only the totals in `jobs.db` (raw is ~100mb a year, what's kept is ~40mb)
- **matching is code:** same company name cleanup as email matching, then prefix ("globex" → "GLOBEX SOLUTIONS LLC"), then a few abbreviations like ibm. one word names only match w/ generic stuff after them ("globex us lp" yes, "globex hospitality group" no) bc short names collide a lot. if it's wrong i can search and pick the right uscis name on the job, or hide it
- **what it shows:** new employment approvals (people who went thru the lottery, or cap exempt) vs extensions/transfers, per year w/ a trend. a company w/ only transfers takes people who already have h1b but doesn't really sponsor fresh
- **posting check:** regex on the description for "unable to sponsor", "without sponsorship", "us citizenship required" etc. free and catches the explicit no's
- **why:** 0 tokens per job, real numbers instead of a guess, and it works offline after the import
- **downside:** it's approvals not lottery odds, data's a year behind, and subsidiaries / legal names sometimes need a manual pick. the tableau export url isn't a documented api so it could break, the old archive csvs (thru fy2023) are the fallback
- **didn't do:** dol lca data (job title + wage per filing). more useful for "do they sponsor *this* role" but the files are huge, maybe later

## 23. static demo w/ a fake api in the browser

wanted people to be able to click around w/o setting anything up or seeing my data

- **options:** a hosted copy w/ a demo login + seeded db, screenshots only, or the normal frontend w/ its api calls answered in the browser
- **went with:** `npm run build:demo` sets `VITE_DEMO=1`, and every `/api` call goes to `frontend/src/demo/` instead, which holds made up jobs, emails, deadlines and contacts in memory. github pages hosts it, a workflow rebuilds it on every frontend push
- **why:** no server to run or secure, nobody's data at risk, resets on reload, and it's the real ui so it can't drift from the app. the demo code is a dynamic import behind a build time flag so none of it ends up in the normal build
- **downside:** the fake api is a second copy of the backend's behavior, simplified. new endpoints need a demo version too or that view errors in the demo
