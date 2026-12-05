from fastapi import APIRouter

from app.flashqc.api import automation, billing, campaigns, connections, integrations, profile, reports, signup, workspaces

router = APIRouter()
for m in (workspaces, connections, reports, campaigns, automation, integrations, profile, billing, signup):
    router.include_router(m.router)
