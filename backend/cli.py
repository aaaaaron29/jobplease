"""Admin commands.

    python -m backend.cli set-password            # prompts twice
    echo "$PW" | python -m backend.cli set-password --stdin
    python -m backend.cli gmail-auth              # opens a browser, saves token.json
    python -m backend.cli gmail-auth --check      # verifies the saved token
    python -m backend.cli poll-email              # checks Gmail once (for a systemd timer)
    python -m backend.cli poll-email --rescan-days 30   # re-checks mail an older prefilter skipped

`set-password` writes an Argon2 hash to the .env file (ENV_FILE) and signs out
every existing session. Restart the server afterwards so it reads the new hash.

`gmail-auth` runs Google's Desktop OAuth flow for gmail.readonly and saves the
token to GMAIL_TOKEN. Copy that file to the server; the server never signs in.
"""

import argparse
import getpass
import sys
from pathlib import Path

MIN_PASSWORD_LENGTH = 12


def write_env_var(path: Path, key: str, value: str) -> None:
    """Set KEY=value in a .env file, replacing an existing line or appending one."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    new_line = f"{key}={value}"
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[i] = new_line
            break
    else:
        lines.append(new_line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("New password: ")
    if getpass.getpass("Confirm password: ") != first:
        sys.exit("Passwords don't match.")
    return first


def set_password(args: argparse.Namespace) -> None:
    from backend import config
    from backend.auth import delete_all_sessions, hash_password
    from backend.db import SessionLocal, init_db

    password = _read_password(args.stdin)
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")

    # Single quotes stop python-dotenv from interpreting the `$` characters in the hash.
    write_env_var(config.ENV_FILE, "APP_PASSWORD_HASH", f"'{hash_password(password)}'")

    init_db()
    with SessionLocal() as db:
        signed_out = delete_all_sessions(db)

    print(f"Password saved to {config.ENV_FILE}. Signed out {signed_out} session(s).")
    print("Restart the server to apply it.")


def gmail_auth(args: argparse.Namespace) -> None:
    from backend import config, gmail

    try:
        if args.check:
            service = gmail.build_service()
            print(f"Gmail connected: {gmail.mailbox_address(service)} (read-only). Token: {config.GMAIL_TOKEN}")
            return

        creds = gmail.run_auth_flow(config.GMAIL_CLIENT_SECRET, open_browser=not args.no_browser)
        address = gmail.mailbox_address(gmail.build_service(creds))
        if config.GMAIL_ACCOUNT and address != config.GMAIL_ACCOUNT:
            sys.exit(f"Signed in as {address}, but GMAIL_ACCOUNT is {config.GMAIL_ACCOUNT}. Token not saved.")
        gmail.save_token(creds, config.GMAIL_TOKEN)
    except gmail.GmailNotConnected as e:
        sys.exit(str(e))

    print(f"Gmail connected: {address} (read-only). Token saved to {config.GMAIL_TOKEN}")


def poll_email(args: argparse.Namespace) -> None:
    from backend import email_poller, gmail, llm
    from backend.db import SessionLocal, init_db

    init_db()
    try:
        with SessionLocal() as db:
            print(email_poller.poll(db, rescan_days=args.rescan_days))
    except (gmail.GmailNotConnected, llm.LLMUnavailable) as e:
        sys.exit(str(e))


def backfill_refs(args: argparse.Namespace) -> None:
    from backend import email_poller, gmail
    from backend.db import SessionLocal, init_db

    init_db()
    try:
        with SessionLocal() as db:
            print(email_poller.backfill_refs(db))
    except gmail.GmailNotConnected as e:
        sys.exit(str(e))


def backfill_deadlines(args: argparse.Namespace) -> None:
    from backend import email_poller, gmail, llm
    from backend.db import SessionLocal, init_db

    init_db()
    try:
        with SessionLocal() as db:
            print(email_poller.backfill_deadlines(db))
    except (gmail.GmailNotConnected, llm.LLMUnavailable) as e:
        sys.exit(str(e))


def import_h1b(args: argparse.Namespace) -> None:
    from backend import h1b
    from backend.db import SessionLocal, init_db

    init_db()
    years = h1b.default_years()
    if args.years:
        start, _, end = args.years.partition("-")
        years = list(range(int(start), int(end or start) + 1))
    with SessionLocal() as db:
        h1b.import_years(db, years)


def clean_company_names(args: argparse.Namespace) -> None:
    from backend import email_ingest
    from backend.db import SessionLocal, init_db

    init_db()
    with SessionLocal() as db:
        changes = email_ingest.clean_existing_company_names(db, apply=args.apply)
    for job_id, old, new, _subject in changes:
        print(f"#{job_id}: {old!r} -> {new!r}")
    if not changes:
        print("No high-confidence company-name improvements found.")
    elif not args.apply:
        print(f"\n{len(changes)} change(s) previewed. Run again with --apply to save them.")
    else:
        print(f"\nSaved {len(changes)} change(s). Undoing the email in the Inbox restores a name.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m backend.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("set-password", help="Set the login password")
    p.add_argument("--stdin", action="store_true", help="Read the password from stdin (no prompt)")
    p.set_defaults(func=set_password)

    p = commands.add_parser("gmail-auth", help="Connect the careers Gmail (read-only) and save token.json")
    p.add_argument("--no-browser", action="store_true", help="Print the sign-in URL instead of opening a browser")
    p.add_argument("--check", action="store_true", help="Verify the saved token works; don't sign in again")
    p.set_defaults(func=gmail_auth)

    p = commands.add_parser("poll-email", help="Check Gmail once for application emails")
    p.add_argument("--rescan-days", type=int, default=0, metavar="N",
                   help="Re-list the last N days (e.g. after a prefilter change); stored emails are skipped")
    p.set_defaults(func=poll_email)

    p = commands.add_parser("clean-company-names",
                            help="Replace scraped company names with the cleaner name from their emails")
    p.add_argument("--apply", action="store_true", help="Save the changes (default: preview only)")
    p.set_defaults(func=clean_company_names)

    p = commands.add_parser("import-h1b",
                            help="Download H-1B approvals per employer from the USCIS Data Hub (last 5 fiscal years)")
    p.add_argument("--years", metavar="FROM-TO", help="Fiscal years to import, e.g. 2022-2026 (default: last 5)")
    p.set_defaults(func=import_h1b)

    p = commands.add_parser("backfill-refs", help="Add job IDs and source tags to data stored before step 1.6")
    p.set_defaults(func=backfill_refs)

    p = commands.add_parser("backfill-deadlines",
                            help="Find due dates in assessment/interview/offer emails stored before Upcoming existed")
    p.set_defaults(func=backfill_deadlines)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
