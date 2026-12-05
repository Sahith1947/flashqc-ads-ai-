"""Check that what the dashboard shows matches what the provider reports.

    python -m app.flashqc.reconcile <workspace_id> [days]

For each connected account it pulls fresh totals straight from Meta/Google
for the same dates (account timezone) and compares them with the numbers the
Overview endpoint returns. Exit code 1 if anything differs by more than one
cent / one unit. Read-only: it doesn't write synced rows.
"""
import asyncio
import sys
from datetime import timedelta
from decimal import Decimal

from app.database import SessionLocal
from app.flashqc.models import AdConnection, Workspace
from app.flashqc.service import account_today, creds_for, overview, provider_for

FIELDS = ("spend", "impressions", "clicks", "leads", "purchases", "purchase_value")


async def reconcile(ws_id: str, days: int = 7) -> bool:
    ok = True
    with SessionLocal() as db:
        ws = db.get(Workspace, ws_id)
        for c in db.query(AdConnection).filter(AdConnection.workspace_id == ws_id, AdConnection.status == "connected"):
            until = account_today(c) - timedelta(days=1)
            since = until - timedelta(days=days - 1)
            rows = [r for r in await provider_for(c).fetch_insights(creds_for(c), since, until) if r["level"] == "ad"]
            live = {f: sum(Decimal(str(r[f])) for r in rows) for f in FIELDS}
            shown = overview(db, ws, since, until, provider=c.provider)["summary"]
            print(f"{c.provider} {c.account_name} ({c.currency}, {c.timezone}) {since}..{until}")
            for f in FIELDS:
                diff = abs(Decimal(str(shown[f])) - live[f])
                flag = "OK " if diff <= Decimal("0.01") else "DIFF"
                ok &= flag == "OK "
                print(f"  {flag} {f:15} provider={live[f]:>14} dashboard={shown[f]:>14}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(reconcile(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)) else 1)
