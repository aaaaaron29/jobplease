#!/usr/bin/env bash
# Back up the job tracker database: consistent SQLite snapshot, integrity check, gzip, prune.
#
#   JT_HOME        install root (default /opt/jobtracker)
#   JT_PYTHON      python with sqlite3 (default $JT_HOME/venv/bin/python)
#   DB_PATH        database (default $JT_HOME/data/jobs.db)
#   BACKUP_DIR     where archives go (default $JT_HOME/backups)
#   KEEP_DAYS      delete local archives older than this (default 14)
#   RCLONE_REMOTE  optional off-server copy, e.g. "b2:my-bucket/jobtracker" (needs rclone configured
#                  for the jobtracker user). Without it, pull archives off the server instead
#                  (deploy/README.md, "Off-server copies").
#
# Run by jobtracker-backup.service; safe to run by hand as the jobtracker user.
set -euo pipefail

JT_HOME="${JT_HOME:-/opt/jobtracker}"
JT_PYTHON="${JT_PYTHON:-$JT_HOME/venv/bin/python}"
DB_PATH="${DB_PATH:-$JT_HOME/data/jobs.db}"
BACKUP_DIR="${BACKUP_DIR:-$JT_HOME/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

if [[ ! -f "$DB_PATH" ]]; then
  echo "backup: no database at $DB_PATH" >&2
  exit 1
fi
mkdir -p "$BACKUP_DIR"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# SQLite's online backup API copies a consistent snapshot even while the app is writing.
"$JT_PYTHON" - "$DB_PATH" "$tmp/jobs.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1], timeout=30)
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
result = dst.execute("PRAGMA integrity_check").fetchone()[0]
jobs = dst.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
src.close()
dst.close()
if result != "ok":
    sys.exit(f"backup: integrity check failed: {result}")
print(f"backup: snapshot ok ({jobs} jobs)")
PY

archive="$BACKUP_DIR/jobs-$stamp.db.gz"
gzip -9 -c "$tmp/jobs.db" > "$archive.partial"
mv "$archive.partial" "$archive"
echo "backup: wrote $archive ($(du -h "$archive" | cut -f1))"

if [[ -n "${RCLONE_REMOTE:-}" ]]; then
  rclone copy "$archive" "$RCLONE_REMOTE" && echo "backup: copied to $RCLONE_REMOTE"
fi

find "$BACKUP_DIR" -maxdepth 1 -name 'jobs-*.db.gz' -type f -mtime +"$KEEP_DAYS" -print -delete \
  | sed 's/^/backup: pruned /'
