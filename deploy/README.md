# Deploying: VPS (API) + Vercel (frontend)

A runbook for hosting the tracker for use from any device: the API, email poller, and database on a small Linux VPS, and the static frontend on Vercel. Run it from a machine with SSH access to the VPS.

```
Browser ──https──► Vercel (static React build)
                     │ middleware forwards /api/* to BACKEND_URL (same origin: cookies work, no CORS)
                     ▼
            VPS: nginx or Caddy (HTTPS) ──► 127.0.0.1:8010  jobtracker.service
                                                       ├─ FastAPI + email poller thread
                                                       └─ /opt/jobtracker/data/jobs.db
                                                    jobtracker-backup.timer (nightly)
```

The steps are written to coexist with other services already on the VPS. Every step either only reads, or touches only `/opt/jobtracker`, the `jobtracker` user, the three `jobtracker*` systemd units, and a separate web server site.

## Files

| File | Purpose |
|---|---|
| `install.sh` | Install or update (idempotent). Creates the user, directories, venv, `.env` from the template, `cli.sh`, and the units. Starts the service only once settings are complete. |
| `env.production.example` | Template for `/opt/jobtracker/.env`. |
| `jobtracker.service` | The API on `127.0.0.1:8010`, one worker, sandboxed, `MemoryMax=1G`, `CPUQuota=100%`, `Nice=10`. |
| `jobtracker-backup.service` / `.timer` | Nightly `backup.sh` at 08:30 UTC (3:30 AM Eastern). |
| `backup.sh` | SQLite online backup → integrity check → gzip → prune after 14 days → optional rclone copy. |
| `restore.sh` | Verify (`--check`) or restore an archive; keeps the current database aside. |
| `../frontend/vercel.json` | Vercel build settings, SPA fallback, and security headers. |
| `../frontend/middleware.ts` | Forwards `/api/*` to the `BACKEND_URL` environment variable set in Vercel. |

Layout on the server:

```
/opt/jobtracker/
  app/        git checkout (root-owned, read-only to the service)
  venv/       Python environment
  data/       jobs.db, token.json          (jobtracker, 700)
  backups/    jobs-YYYYMMDDTHHMMSSZ.db.gz  (jobtracker, 700)
  .env        settings and secrets         (jobtracker, 600)
  cli.sh      runs backend.cli as the jobtracker user
```

## 1. Inspect (read-only)

```bash
ssh root@<vps-ip>
nproc; free -h; df -h /
ss -tlnp                          # who listens where; 8010 must be free
systemctl list-units --type=service --state=running
docker ps 2>/dev/null; docker stats --no-stream 2>/dev/null
ls /etc/nginx/sites-enabled/ 2>/dev/null; ls /etc/caddy/ 2>/dev/null
python3 --version                 # needs 3.11+
```

If other services already run there, record their ports, memory use, and web server (nginx, Caddy, or something in Docker), and how they get HTTPS. Step 5 reuses that web server.

## 2. Back up existing services first

If the VPS already hosts something you care about and the provider takes no backups, copy that data off the server and test-restore it before installing anything. For example:

```bash
sqlite3 /path/to/app.db ".backup '/root/app-$(date +%F).db'"                                   # SQLite
docker exec <container> pg_dump -U <user> <db> | gzip > /root/app-$(date +%F).sql.gz            # Postgres in Docker
```

## 3. Access

Use SSH keys, never passwords. To maintain the server from a second machine, add that machine's **public** key (`~/.ssh/id_ed25519.pub`) to `authorized_keys`. Optionally create a non-root sudo user and use that from here on.

## 4. Install the backend

The pinned packages (lxml 5.3, pydantic 2.9) have no builds for Python 3.14, which is what Ubuntu 26.04 ships. `install.sh` keeps an existing venv, so create one on Python 3.12 first with a standalone `uv`, kept under `/opt/jobtracker`:

```bash
mkdir -p /opt/jobtracker/tools
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/opt/jobtracker/tools UV_NO_MODIFY_PATH=1 sh
export UV_PYTHON_INSTALL_DIR=/opt/jobtracker/python
/opt/jobtracker/tools/uv python install 3.12
/opt/jobtracker/tools/uv venv --seed --python 3.12 /opt/jobtracker/venv
chmod -R a+rX /opt/jobtracker/python /opt/jobtracker/venv
```

Then run the installer from a local checkout (read it first):

```bash
ssh root@<vps-ip> 'bash -s' < deploy/install.sh          # add -- --repo <url> to install from a fork
```

It reports what's still missing, and leaves the service stopped until then. Fill those in:

```bash
sudo nano /opt/jobtracker/.env    # ANTHROPIC_API_KEY, ALLOWED_ORIGINS (step 7's URL; can be set later)
sudo /opt/jobtracker/cli.sh set-password
```

Copy the Gmail token from the machine where `gmail-auth` ran. The server never signs in itself:

```bash
# from that machine
scp token.json root@<vps-ip>:/tmp/token.json
# on the server
sudo install -m 600 -o jobtracker -g jobtracker /tmp/token.json /opt/jobtracker/data/token.json && rm /tmp/token.json
sudo /opt/jobtracker/cli.sh gmail-auth --check
```

Start it and check locally:

```bash
sudo systemctl restart jobtracker
curl -s http://127.0.0.1:8010/api/health       # {"status":"ok","db":true}
journalctl -u jobtracker -n 50 --no-pager
```

The database starts empty. The first email check backfills `EMAIL_BACKFILL_DAYS` (30) of mail, so application emails from that window appear in the Inbox. To carry over a local `jobs.db` instead, copy it over before starting:

```bash
scp jobs.db root@<vps-ip>:/tmp/jobs.db
sudo systemctl stop jobtracker
sudo install -m 600 -o jobtracker -g jobtracker /tmp/jobs.db /opt/jobtracker/data/jobs.db && rm /tmp/jobs.db
sudo systemctl start jobtracker
```

## 5. HTTPS

Add the tracker as a **new, separate** site on the existing web server (or install Caddy if there is none), with a hostname of its own: a subdomain (`tracker.<domain>`), or without a domain `<ip-with-dashes>.sslip.io` (e.g. `203-0-113-7.sslip.io`, which resolves to that IP and works with Let's Encrypt). Only `/api/` is proxied; everything else returns 404.

**nginx** (back up first: `sudo cp -a /etc/nginx /root/nginx-backup-$(date +%F)`):

```nginx
# /etc/nginx/sites-available/jobtracker
server {
    listen 80;
    server_name TRACKER_HOST;
    location / { return 301 https://$host$request_uri; }
}
server {
    listen 443 ssl;
    http2 on;
    server_name TRACKER_HOST;
    # ssl_certificate lines are added by certbot

    client_max_body_size 1m;
    location /api/ {
        proxy_pass http://127.0.0.1:8010;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
    location / { return 404; }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/jobtracker /etc/nginx/sites-enabled/jobtracker
sudo nginx -t && sudo systemctl reload nginx          # never reload if -t fails
sudo certbot --nginx -d TRACKER_HOST                  # only touches this site's server blocks
```

**Caddy** (back up first: `sudo cp /etc/caddy/Caddyfile /root/Caddyfile-$(date +%F)`). Append, keeping any existing blocks as they are; Caddy gets the certificate itself:

```caddy
TRACKER_HOST {
    handle /api/* {
        reverse_proxy 127.0.0.1:8010
    }
    respond 404
}
```

```bash
sudo caddy validate --config /etc/caddy/Caddyfile && sudo systemctl reload caddy
```

Check from your own machine: `curl -s https://TRACKER_HOST/api/health`.

**If an existing web server runs inside Docker**, don't edit its config from the host. Add the site through that container's own config, or install a host Caddy only if ports 80/443 are free (step 1's `ss -tlnp`).

## 6. Firewall

Port 8010 listens on `127.0.0.1` only, so it's unreachable from outside regardless. If `ufw` is active, allow 80 and 443 (`ufw allow 80,443/tcp`); add nothing else.

## 7. Frontend on Vercel

1. Vercel → Add New → Project → import the repo (or your fork). **Root Directory: `frontend`**. Build settings come from `vercel.json` (Vite, `npm run build`, output `dist`).
2. Under Settings → Environment Variables, set `BACKEND_URL=https://TRACKER_HOST`. `frontend/middleware.ts` forwards `/api/*` there, so the server's address never goes in the repo.
3. Deploy, note the URL (e.g. `https://jobplease-xyz.vercel.app`), and put it in `ALLOWED_ORIGINS` on the server:

```bash
sudo sed -i 's|^ALLOWED_ORIGINS=.*|ALLOWED_ORIGINS=https://jobplease-xyz.vercel.app|' /opt/jobtracker/.env
sudo systemctl restart jobtracker
```

Notes:
- Sessions are cookies on the Vercel domain; the middleware makes the API same-origin, so `SameSite=Lax` + `Secure` work.
- **Check now** in the Inbox waits for classification; if Vercel cuts off a long check, the background poll still finishes it.

## 8. Acceptance checks

```bash
# Other services unaffected: they respond, memory similar to step 1
free -h; systemctl status jobtracker --no-pager | head -5
# Port 8010 is localhost-only
ss -tlnp | grep 8010                      # 127.0.0.1:8010, not 0.0.0.0
# Unauthenticated API is closed (from your machine)
curl -s -o /dev/null -w '%{http_code}\n' https://TRACKER_HOST/api/jobs                    # 401
curl -s -o /dev/null -w '%{http_code}\n' https://jobplease-xyz.vercel.app/api/jobs        # 401
# Backups
sudo systemctl start jobtracker-backup && ls -l /opt/jobtracker/backups
sudo bash /opt/jobtracker/app/deploy/restore.sh --check /opt/jobtracker/backups/<newest>.db.gz
systemctl list-timers jobtracker-backup.timer
# Reboot survival (when convenient)
sudo reboot   # then: curl -s http://127.0.0.1:8010/api/health
```

In the browser: the Vercel URL shows the login; after login the tracker works on phone and laptop; 6 wrong passwords trigger the lockout; a test application email to the connected inbox appears in the Inbox within about 10 minutes; a pasted URL and its confirmation email end up as one job.

## Off-server copies

`backup.sh` keeps 14 days on the VPS. Copies elsewhere protect against losing the VPS itself:

- **Pull (simplest):** from your own machine, periodically or via a scheduled task:
  `scp 'root@<vps-ip>:/opt/jobtracker/backups/jobs-*.db.gz' <local-backup-folder>/`
- **Push with rclone:** install rclone, configure a remote for the `jobtracker` user (`sudo -u jobtracker rclone config`), then set it in `/opt/jobtracker/backup.env`:
  `RCLONE_REMOTE=remote:jobtracker-backups`. Because the backup unit is sandboxed with `ProtectHome=read-only`, rclone's config must live under `/opt/jobtracker` (`RCLONE_CONFIG=/opt/jobtracker/rclone.conf` in `backup.env`).

## Updating

```bash
sudo bash /opt/jobtracker/app/deploy/install.sh   # pulls main, updates packages and units, keeps .env
sudo systemctl restart jobtracker
```

Schema migrations run automatically at startup. Take a backup first (`sudo systemctl start jobtracker-backup`).

## Rolling back / removing

```bash
sudo systemctl disable --now jobtracker jobtracker-backup.timer
sudo rm /etc/systemd/system/jobtracker*.{service,timer} && sudo systemctl daemon-reload
sudo rm /etc/nginx/sites-enabled/jobtracker && sudo nginx -t && sudo systemctl reload nginx   # or remove the Caddy block
# /opt/jobtracker (data, backups) stays until deleted deliberately.
```
