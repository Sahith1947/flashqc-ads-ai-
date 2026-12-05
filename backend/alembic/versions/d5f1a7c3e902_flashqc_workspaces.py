"""FlashQC: client workspaces and everything scoped to them

Revision ID: d5f1a7c3e902
Revises: a1d2e3f4b5c6
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d5f1a7c3e902"
down_revision: Union[str, Sequence[str], None] = "a1d2e3f4b5c6"
branch_labels = None
depends_on = None

FQ_TABLES = [
    "fq_workspaces", "fq_workspace_members", "fq_workspace_invites", "fq_ad_connections", "fq_daily_insights",
    "fq_leads", "fq_campaign_drafts", "fq_audit_events", "fq_automation_settings", "fq_recommendations",
    "fq_approval_requests", "fq_sync_runs", "fq_integrations",
]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "external_auth_id" not in {c["name"] for c in insp.get_columns("users")}:
        op.add_column("users", sa.Column("external_auth_id", sa.String(), nullable=True))
        op.create_unique_constraint("uq_users_external_auth_id", "users", ["external_auth_id"])
    # The FlashQC tables are new and self-contained; create them from their
    # model definitions (checkfirst, so a fresh DB built by the baseline is fine).
    from app.database import Base
    import app.models  # noqa: F401
    tables = [Base.metadata.tables[t] for t in FQ_TABLES]
    Base.metadata.create_all(bind=bind, tables=tables, checkfirst=True)


def downgrade() -> None:
    from app.database import Base
    import app.models  # noqa: F401
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables[t] for t in reversed(FQ_TABLES)], checkfirst=True)
    op.drop_constraint("uq_users_external_auth_id", "users", type_="unique")
    op.drop_column("users", "external_auth_id")
