"""Entrypoint with a file-backed SQLite database and environment-driven config."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn

from munshi.config import Settings
from munshi.db import Database
from munshi.service import create_app

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings.from_env()
    var = Path(__file__).resolve().parent / "var"
    var.mkdir(exist_ok=True)
    db_path = settings.db_path or os.environ.get("MUNSHI_DB", str(var / "munshi.db"))
    db = Database(db_path)
    if os.environ.get("MUNSHI_SEED_DEMO", "1") == "1" and not db.family("fam_devi"):
        db.seed_demo()
    app = create_app(db=db, settings=settings)
    # Managed hosts (Render, Railway, Docker) set PORT and need 0.0.0.0.
    port = os.environ.get("MUNSHI_PORT") or os.environ.get("PORT") or "8000"
    host = os.environ.get("MUNSHI_HOST") or ("0.0.0.0" if os.environ.get("PORT") else "127.0.0.1")
    uvicorn.run(app, host=host, port=int(port))
