"""Cross-platform task runner. Usage: `invoke <task>`."""

from invoke import task


@task
def install(c):
    """Install Python + Node deps + Playwright browsers."""
    c.run("pip install -r requirements.txt")
    c.run("python -m playwright install chromium")
    with c.cd("frontend"):
        c.run("npm install")


@task
def dev(c):
    """Run backend + Vite dev server with hot reload (in two processes)."""
    print("Starting backend on http://127.0.0.1:8000")
    print("Starting Vite on   http://127.0.0.1:5173")
    print("Open http://127.0.0.1:5173 in your browser.")
    print("Press Ctrl+C to stop.\n")
    # Use uvicorn --reload for backend; spawn Vite in parallel via shell
    import platform, subprocess, sys
    from backend import config
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--reload",
         "--host", config.HOST, "--port", str(config.PORT)],
    )
    try:
        with c.cd("frontend"):
            c.run("npm run dev", pty=platform.system() != "Windows")
    finally:
        backend.terminate()


@task
def build(c):
    """Build the React frontend into frontend/dist."""
    with c.cd("frontend"):
        c.run("npm run build")


@task(pre=[build])
def run(c):
    """Production launch: build frontend, then serve everything from FastAPI."""
    c.run("python app.py")


@task
def test(c):
    """Run the backend test suite (needs requirements-dev.txt)."""
    c.run("python -m pytest -q")
