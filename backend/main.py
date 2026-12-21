"""FastAPI app entry — serves API + the built React frontend."""

import os
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from backend import config  # loads .env before anything reads the environment
from backend import auth
from backend.db import engine, init_db
from backend import email_poller
from backend.routes import deadlines, email, h1b, jobs, stats, settings, export, outreach

docs_off = {"docs_url": None, "redoc_url": None, "openapi_url": None} if config.IS_PRODUCTION else {}
app = FastAPI(title="Job Tracker", **docs_off)

# No CORS middleware: the browser always reaches the API same-origin
# (Vite's dev proxy locally, Vercel's rewrite in production).
app.middleware("http")(auth.csrf_guard)

# Public: /api/health (below) and /api/auth/*. Everything else needs a session.
app.include_router(auth.router)
protected = [Depends(auth.require_session)]
for module in (jobs, stats, settings, export, outreach, email, deadlines, h1b):
    app.include_router(module.router, dependencies=protected)


@app.on_event("startup")
def _startup():
    init_db()
    # Checks Gmail every EMAIL_POLL_MINUTES once token.json and ANTHROPIC_API_KEY exist.
    email_poller.start_background(config.EMAIL_POLL_MINUTES)


@app.on_event("shutdown")
def _shutdown():
    email_poller.stop_background()


@app.get("/api/health")
def health():
    """Liveness and database check for service monitors. Unauthenticated by design."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse({"status": "error", "db": False}, status_code=503)
    return {"status": "ok", "db": True}


# ── Serve the built React frontend (production mode) ─────────────────────────
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "dist")

if os.path.isdir(FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        # Real API routes match first. Unknown /api paths get a JSON 404, not the SPA page.
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        index = os.path.join(FRONTEND_DIST, "index.html")
        if os.path.exists(index):
            return FileResponse(index)
        return {"detail": "frontend not built — run `invoke build`"}
else:
    @app.get("/")
    def root():
        return {
            "status": "ok",
            "note": "Frontend not built. Run `invoke build` then `invoke run`, or `invoke dev` for hot reload.",
            "docs": "/docs",
        }
