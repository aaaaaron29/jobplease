"""Pre-publish check: look for secrets and personal data in the working tree and in git history.

    python scripts/prepublish_check.py            # scan files + every commit
    python scripts/prepublish_check.py --tree     # files only (skip history)

Terms come from three places, none of which are committed:
  1. Built-in secret patterns (API keys, OAuth clients/tokens, password hashes, private keys).
  2. The local jobs.db (DB_PATH): every tracked company and job reference ID, so the
     check always matches your real applications.
  3. `.publish-denylist` in the repo root (gitignored): one term per line, e.g. your full
     name or a personal email. Lines starting with "!" allow a term (e.g. "!Amazon" when a
     company name is also a generic example), "#" starts a comment.

Exit code 0 = nothing found, 1 = findings. Run it with --tree before every push.
"""

import argparse
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DENYLIST = ROOT / ".publish-denylist"

SECRET_PATTERNS = {
    "Anthropic API key": r"sk-ant-[A-Za-z0-9_-]{10,}",
    "OpenAI API key": r"sk-(?:proj-)?[A-Za-z0-9]{20,}",
    "Google OAuth client": r"\d{6,}-[a-z0-9]{20,}\.apps\.googleusercontent\.com|GOCSPX-[A-Za-z0-9_-]+",
    "Google OAuth token": r"ya29\.[A-Za-z0-9_-]{10,}|1//0[A-Za-z0-9_-]{20,}",
    "Argon2 password hash": r"\$argon2id?\$v=\d+\$[^\s'\"]+",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "GitHub/AWS token": r"ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}",
}
# Files that must never be committed, at any point in history.
FORBIDDEN_FILES = re.compile(r"(^|/)(\.env|token\.json|client_secret[^/]*\.json|[^/]*\.db(\.bak[^/]*)?)$")
ALLOWED: set[tuple[str, str]] = set()


def git(*args: str) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    return out.stdout


def personal_terms() -> dict[str, str]:
    """term -> label. From jobs.db and .publish-denylist."""
    terms: dict[str, str] = {}
    allowed: set[str] = set()
    sys.path.insert(0, str(ROOT))
    try:
        from backend import config  # loads .env

        db_path, account = config.DB_PATH, config.GMAIL_ACCOUNT
    except Exception:
        db_path, account = ROOT / "jobs.db", ""
    if account:
        terms[account.lower()] = "careers address"
    if Path(db_path).exists():
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        for company, ref_ids in con.execute("SELECT company, COALESCE(ref_ids, '') FROM jobs"):
            if company and len(company.strip()) >= 4:
                terms[company.strip().lower()] = "tracked company"
            for ref in ref_ids.split():
                if len(ref) >= 4:
                    terms[ref.lower()] = "job reference ID"
        con.close()
    if DENYLIST.exists():
        for line in DENYLIST.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("!"):
                allowed.add(line[1:].strip().lower())
            else:
                terms[line.lower()] = "denylist"
    return {t: label for t, label in terms.items() if t not in allowed}


def scan_text(path: str, text: str, terms: dict[str, str], term_res: dict[str, re.Pattern]) -> list[tuple[str, str]]:
    hits = []
    for label, pattern in SECRET_PATTERNS.items():
        if re.search(pattern, text):
            hits.append((label, "secret"))
    low = text.lower()
    for term, label in terms.items():
        if term in low and term_res[term].search(low) and (path, label) not in ALLOWED:
            hits.append((term, label))
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", action="store_true", help="scan the working tree only, not history")
    args = ap.parse_args()

    terms = personal_terms()
    term_res = {t: re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])") for t in terms}
    print(f"Checking {len(terms)} personal terms (from jobs.db and .publish-denylist) plus secret patterns.\n")
    findings = 0

    # Forbidden files anywhere in history.
    ever = set(git("log", "--all", "--name-only", "--format=").split())
    bad_files = sorted(f for f in ever if FORBIDDEN_FILES.search(f))
    if bad_files:
        findings += len(bad_files)
        print("FILES THAT SHOULD NEVER BE COMMITTED (present in history):")
        for f in bad_files:
            print("  ", f)
        print()

    # Working tree: every tracked file plus untracked-but-not-ignored files.
    files = [f for f in git("ls-files", "--cached", "--others", "--exclude-standard").splitlines() if f]
    tree_hits: dict[tuple[str, str], set[str]] = {}
    for f in files:
        p = ROOT / f
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for term, label in scan_text(f, text, terms, term_res):
            tree_hits.setdefault((label, term), set()).add(f)
    if tree_hits:
        findings += len(tree_hits)
        print("CURRENT FILES:")
        for (label, term), paths in sorted(tree_hits.items()):
            shown = term if label in ("secret",) else term
            print(f"   [{label}] {shown!r}: {', '.join(sorted(paths))}")
        print()

    if not args.tree:
        hist_hits: dict[tuple[str, str], set[str]] = {}
        for rev in git("rev-list", "--all").split():
            short = rev[:7]
            for line in git("grep", "-I", "-l", "-e", ".", rev).splitlines():
                path = line.split(":", 1)[1] if ":" in line else line
                text = git("show", f"{rev}:{path}")
                for term, label in scan_text(path, text, terms, term_res):
                    hist_hits.setdefault((label, term), set()).add(short)
        only_history = {k: v for k, v in hist_hits.items() if k not in tree_hits}
        if hist_hits:
            findings += len(only_history)
            print("GIT HISTORY (older commits still contain these; rewrite history or publish a fresh copy):")
            for (label, term), revs in sorted(hist_hits.items()):
                print(f"   [{label}] {term!r}: {len(revs)} commit(s)")
            print()

    if findings:
        print(f"{findings} finding(s). Replace them with fictional examples before pushing.")
        return 1
    print("Clean: no secrets or personal terms found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
