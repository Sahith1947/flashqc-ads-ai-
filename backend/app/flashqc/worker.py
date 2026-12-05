"""Scheduled worker: sync every connected account, then run analysis.

Run as a cron job (e.g. hourly):  python -m app.flashqc.worker
It processes each workspace in its own DB session, so one client's failure
never blocks another's; failures are stored as SyncRun rows that agency
admins see on the Clients screen.
"""
import asyncio
import logging
import sys

from app.database import SessionLocal
from app.flashqc.automation import analyze
from app.flashqc.billing.service import plan_for
from app.flashqc.insights import refresh_benchmarks
from app.flashqc.audit import RedactingFilter
from app.flashqc.models import AdConnection, Workspace
from app.flashqc.service import settings_for, sync_connection

log = logging.getLogger("flashqc.worker")


async def run_once(days: int = 30) -> dict:
    summary = {"workspaces": 0, "synced": 0, "failed": 0}
    with SessionLocal() as db:
        ws_ids = [w.id for w in db.query(Workspace.id).all()]
    for ws_id in ws_ids:
        with SessionLocal() as db:
            ws = db.get(Workspace, ws_id)
            s = settings_for(db, ws_id)
            db.commit()
            if s.reporting_sync_enabled:
                for c in db.query(AdConnection).filter(AdConnection.workspace_id == ws_id,
                                                       AdConnection.status.in_(["connected", "error"])).all():
                    run = await sync_connection(db, c, days=days)
                    summary["synced" if run.status == "ok" else "failed"] += 1
            try:
                if "alerts" in plan_for(db, ws_id).features:
                    await analyze(db, ws)
            except Exception:  # noqa: BLE001
                log.exception("analysis failed for workspace %s", ws_id)
            summary["workspaces"] += 1
    with SessionLocal() as db:
        try:
            summary["benchmarks"] = refresh_benchmarks(db)
        except Exception:  # noqa: BLE001
            log.exception("benchmark refresh failed")
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    for h in logging.getLogger().handlers:
        h.addFilter(RedactingFilter())
    result = asyncio.run(run_once())
    log.info("worker finished: %s", result)
    sys.exit(0)
