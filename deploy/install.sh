#!/usr/bin/env bash
# Install or update the job tracker on a Debian/Ubuntu server. Idempotent: run again to update.
#
#   sudo bash install.sh [--repo URL] [--branch main]
#
# Touches only:
#   - the "jobtracker" system user
#   - /opt/jobtracker (app, venv, data, backups, .env, cli.sh)
#   - /etc/systemd/system/jobtracker.service, jobtracker-backup.service, jobtracker-backup.timer
# It does not change the firewall, the web server, or anything belonging to other services.
set -euo pipefail

REPO="https://github.com/aaaaaron29/jobplease.git"
BRANCH="main"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --branch) BRANCH="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

JT_HOME=/opt/jobtracker
APP="$JT_HOME/app"
VENV="$JT_HOME/venv"
UNIT_DIR=/etc/systemd/system
say() { printf '\n==> %s\n' "$*"; }

[[ $EUID -eq 0 ]] || { echo "Run as root (sudo)." >&2; exit 1; }
command -v apt-get >/dev/null || { echo "This script expects Debian/Ubuntu (apt-get)." >&2; exit 1; }

say "Packages"
need=()
command -v git >/dev/null || need+=(git)
command -v python3 >/dev/null || need+=(python3)
python3 -c 'import venv, ensurepip' 2>/dev/null || need+=(python3-venv)
if ((${#need[@]})); then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need[@]}"
fi
python3 - <<'PY' || { echo "Python 3.11+ is required (found $(python3 --version))." >&2; exit 1; }
import sys
sys.exit(0 if sys.version_info >= (3, 11) else 1)
PY

say "User and directories"
if ! id jobtracker >/dev/null 2>&1; then
  useradd --system --home-dir "$JT_HOME" --shell /usr/sbin/nologin jobtracker
fi
install -d -m 755 -o root -g root "$JT_HOME"
install -d -m 700 -o jobtracker -g jobtracker "$JT_HOME/data" "$JT_HOME/backups"

say "Code ($REPO, $BRANCH)"
if [[ -d "$APP/.git" ]]; then
  git -C "$APP" fetch --quiet origin "$BRANCH"
  git -C "$APP" checkout --quiet "$BRANCH"
  git -C "$APP" merge --ff-only --quiet "origin/$BRANCH"
else
  git clone --quiet --branch "$BRANCH" "$REPO" "$APP"
fi
chown -R root:root "$APP"
chmod -R go-w "$APP"
echo "at $(git -C "$APP" log --oneline -1)"

say "Python environment"
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$APP/requirements.txt"

say "Settings"
if [[ ! -f "$JT_HOME/.env" ]]; then
  install -m 600 -o jobtracker -g jobtracker "$APP/deploy/env.production.example" "$JT_HOME/.env"
  echo "created $JT_HOME/.env from the template; fill it in (see deploy/README.md)"
else
  chown jobtracker:jobtracker "$JT_HOME/.env"
  chmod 600 "$JT_HOME/.env"
  echo "kept existing $JT_HOME/.env"
fi

cat > "$JT_HOME/cli.sh" <<EOF
#!/usr/bin/env bash
# Run a job tracker admin command as the jobtracker user, e.g.:
#   sudo $JT_HOME/cli.sh set-password      (then: sudo systemctl restart jobtracker)
#   sudo $JT_HOME/cli.sh gmail-auth --check
#   sudo $JT_HOME/cli.sh poll-email
cd "$APP"
exec runuser -u jobtracker -- env ENV_FILE="$JT_HOME/.env" "$VENV/bin/python" -m backend.cli "\$@"
EOF
chmod 755 "$JT_HOME/cli.sh"

say "Database"
(cd "$APP" && runuser -u jobtracker -- env ENV_FILE="$JT_HOME/.env" "$VENV/bin/python" -c 'from backend.db import init_db; init_db()')
echo "database ready at $JT_HOME/data/jobs.db"

say "systemd units"
for unit in jobtracker.service jobtracker-backup.service jobtracker-backup.timer; do
  install -m 644 "$APP/deploy/$unit" "$UNIT_DIR/$unit"
done
systemctl daemon-reload
systemctl enable --quiet jobtracker.service jobtracker-backup.timer
systemctl start jobtracker-backup.timer

missing=()
grep -qE '^APP_PASSWORD_HASH=.+' "$JT_HOME/.env" || missing+=(APP_PASSWORD_HASH)
grep -qE '^ANTHROPIC_API_KEY=.+' "$JT_HOME/.env" || missing+=(ANTHROPIC_API_KEY)
grep -q 'YOUR-PROJECT' "$JT_HOME/.env" && missing+=(ALLOWED_ORIGINS)
grep -q 'your.careers.address' "$JT_HOME/.env" && missing+=(GMAIL_ACCOUNT)
[[ -f "$JT_HOME/data/token.json" ]] || missing+=(token.json)

if ((${#missing[@]})); then
  say "Not started yet. Still needed: ${missing[*]}"
  echo "Follow deploy/README.md steps 4-5, then: sudo systemctl restart jobtracker"
else
  say "Starting"
  systemctl restart jobtracker
  sleep 3
  if command -v curl >/dev/null; then
    curl -fsS http://127.0.0.1:8010/api/health && echo
  else
    systemctl --no-pager --lines=5 status jobtracker
  fi
fi
