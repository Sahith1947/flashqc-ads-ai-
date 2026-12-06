"""FlashQC: subscriptions, payments, billing events, AI usage

Revision ID: f3c8d1e6a2b7
Revises: e7b2c9d4f1a3
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f3c8d1e6a2b7"
down_revision: Union[str, Sequence[str], None] = "e7b2c9d4f1a3"
branch_labels = None
depends_on = None

TABLES = ["fq_subscriptions", "fq_payments", "fq_billing_events", "fq_ai_usage"]


def upgrade() -> None:
    from app.database import Base
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables[t] for t in TABLES], checkfirst=True)


def downgrade() -> None:
    from app.database import Base
    import app.models  # noqa: F401
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables[t] for t in reversed(TABLES)], checkfirst=True)
