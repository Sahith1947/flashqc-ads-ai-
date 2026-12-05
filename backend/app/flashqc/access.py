"""Workspace access checks. Every FlashQC route that touches workspace data
depends on ``workspace_member(min_role)``; there is no other path to those
rows. Agency admins (superusers or users with the ``agency_admin`` role) can
open any workspace; everyone else needs a membership row."""
from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_active_user
from app.database import get_db
from app.models import User
from app.flashqc.models import ROLES, Workspace, WorkspaceMember

AGENCY_ADMIN_ROLE = "agency_admin"


def is_agency_admin(user: User) -> bool:
    return bool(user.is_superuser or user.has_role(AGENCY_ADMIN_ROLE))


def role_at_least(role: str, minimum: str) -> bool:
    return ROLES.index(role) >= ROLES.index(minimum)


@dataclass
class WorkspaceContext:
    workspace: Workspace
    user: User
    role: str  # effective role; agency admins act as owner

    @property
    def id(self) -> str:
        return self.workspace.id


def workspace_member(min_role: str = "viewer") -> Callable:
    if min_role not in ROLES:
        raise ValueError(min_role)

    async def checker(
        workspace_id: str = Path(...),
        user: User = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> WorkspaceContext:
        workspace = db.get(Workspace, workspace_id)
        # Same 404 for "missing" and "not yours", so ids can't be probed.
        not_found = HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
        if workspace is None:
            raise not_found
        if is_agency_admin(user):
            return WorkspaceContext(workspace, user, "owner")
        member = (
            db.query(WorkspaceMember)
            .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id)
            .first()
        )
        if member is None:
            raise not_found
        if not role_at_least(member.role, min_role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This needs the {min_role} role in this workspace")
        return WorkspaceContext(workspace, user, member.role)

    return checker


async def require_agency_admin(user: User = Depends(get_current_active_user)) -> User:
    if not is_agency_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Agency admin access required")
    return user
