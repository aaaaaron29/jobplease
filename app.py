"""Single-command launcher: python app.py (host and port come from .env)."""

import uvicorn

from backend import config

if __name__ == "__main__":
    uvicorn.run("backend.main:app", host=config.HOST, port=config.PORT, reload=False)
