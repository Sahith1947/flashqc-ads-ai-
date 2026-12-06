"""Vercel serverless entry point for the FastAPI backend.

Vercel routes /api/* and /uploads/* here (see vercel.json); the React
frontend is served as static files from frontend/dist.
"""
import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

# Vercel's filesystem is read-only except /tmp. Files saved here are temporary;
# configure Cloudflare R2 (R2_* env vars) for uploads that must persist.
os.environ.setdefault("UPLOAD_DIR", "/tmp/uploads")
# Vercel's edge overwrites X-Forwarded-For, so it is safe to trust it here.
os.environ.setdefault("TRUSTED_PROXIES", "*")

from fastapi import HTTPException, Request  # noqa: E402

from app.main import app  # noqa: E402

log = logging.getLogger("vercel")


def _add_missing_columns() -> None:
    """create_all() makes new tables but never alters existing ones.

    Databases created before FlashQC lack users.external_auth_id (added by
    alembic d5f1a7c3e902), so add it here. Idempotent on Postgres.
    """
    from sqlalchemy import text

    from app.database import engine

    with engine.begin() as conn:
        conn.execute(text(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS external_auth_id VARCHAR"))
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_external_auth_id "
            "ON users (external_auth_id)"))


def _bootstrap_database() -> None:
    """Create tables, default roles, and the first admin on a fresh database.

    Runs on each cold start; every step is idempotent.
    """
    try:
        import init_db

        init_db.init_db()
        _add_missing_columns()
        init_db.seed_roles_and_permissions()
        email, password = os.getenv("ADMIN_EMAIL"), os.getenv("ADMIN_PASSWORD")
        if email and password:
            init_db.create_superuser(email, password)
    except Exception:  # keep /health reachable so the problem can be diagnosed
        log.exception("Database bootstrap failed")


_bootstrap_database()


@app.get("/api/v1/cron/daily", include_in_schema=False)
async def daily_sync(request: Request):
    """Daily job triggered by Vercel Cron (schedule in vercel.json)."""
    secret = os.getenv("CRON_SECRET")
    if not secret or request.headers.get("authorization") != f"Bearer {secret}":
        raise HTTPException(status_code=401, detail="Unauthorized")

    from app.database import SessionLocal
    from app.services.optimization_scheduler import OptimizationSchedulerService
    from app.services.scheduler_service import SchedulerService

    results = {}
    db = SessionLocal()
    try:
        try:
            await SchedulerService(db).run_scheduled_searches()
            results["scheduled_searches"] = "ok"
        except Exception as exc:
            log.exception("Scheduled searches failed")
            results["scheduled_searches"] = f"error: {type(exc).__name__}"
        try:
            OptimizationSchedulerService(db).run_optimization_scan()
            results["optimization_scan"] = "ok"
        except Exception as exc:
            log.exception("Optimization scan failed")
            results["optimization_scan"] = f"error: {type(exc).__name__}"
    finally:
        db.close()
    # FlashQC: sync every connected client ad account, then analysis/alerts.
    try:
        from app.flashqc.worker import run_once

        results["flashqc_sync"] = await run_once()
    except Exception as exc:
        log.exception("FlashQC sync failed")
        results["flashqc_sync"] = f"error: {type(exc).__name__}"
    return results
