from fastapi import APIRouter

from app.flashqc.api import automation, campaigns, connections, integrations, profile, reports, workspaces

router = APIRouter()
for m in (workspaces, connections, reports, campaigns, automation, integrations, profile):
    router.include_router(m.router)
