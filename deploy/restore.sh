#!/usr/bin/env bash
# Restore the job tracker database from a backup archive.
#
#   sudo bash /opt/jobtracker/app/deploy/restore.sh /opt/jobtracker/backups/jobs-20261205T083000Z.db.gz
#   sudo bash restore.sh --check <archive>     # verify an archive without touching anything
#
# Stops the service, keeps the current database as jobs.db.before-restore-<time>, restores,
# and starts the service again. Run as root.
set -euo pipefail

JT_HOME="${JT_HOME:-/opt/jobtracker}"
JT_PYTHON="${JT_PYTHON:-$JT_HOME/venv/bin/python}"
DB_PATH="${DB_PATH:-$JT_HOME/data/jobs.db}"
SERVICE="${SERVICE:-jobtracker}"

check_only=0
if [[ "${1:-}" == "--check" ]]; then check_only=1; shift; fi
archive="${1:?usage: restore.sh [--check] <jobs-*.db.gz>}"
[[ -f "$archive" ]] || { echo "restore: no such file: $archive" >&2; exit 1; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
gzip -dc "$archive" > "$tmp/jobs.db"
"$JT_PYTHON" - "$tmp/jobs.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
result = db.execute("PRAGMA integrity_check").fetchone()[0]
if result != "ok":
    sys.exit(f"restore: integrity check failed: {result}")
jobs = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
emails = db.execute("SELECT COUNT(*) FROM email_events").fetchone()[0]
version = db.execute("PRAGMA user_version").fetchone()[0]
print(f"restore: archive ok ({jobs} jobs, {emails} emails, schema {version})")
PY
[[ $check_only == 1 ]] && exit 0

[[ $EUID -eq 0 ]] || { echo "restore: run as root" >&2; exit 1; }
systemctl stop "$SERVICE"
if [[ -f "$DB_PATH" ]]; then
  keep="$DB_PATH.before-restore-$(date -u +%Y%m%dT%H%M%SZ)"
  mv "$DB_PATH" "$keep"
  echo "restore: previous database kept at $keep"
fi
rm -f "$DB_PATH-wal" "$DB_PATH-shm"
install -m 600 -o jobtracker -g jobtracker "$tmp/jobs.db" "$DB_PATH"
systemctl start "$SERVICE"
echo "restore: done; check with: curl -s http://127.0.0.1:8010/api/health"
