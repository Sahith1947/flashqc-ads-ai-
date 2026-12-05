from fastapi import APIRouter

from app.flashqc.api import automation, campaigns, connections, integrations, reports, workspaces

router = APIRouter()
for m in (workspaces, connections, reports, campaigns, automation, integrations):
    router.include_router(m.router)
