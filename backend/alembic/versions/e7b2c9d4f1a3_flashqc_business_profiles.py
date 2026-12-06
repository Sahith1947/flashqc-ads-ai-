"""FlashQC: business profiles and category benchmarks

Revision ID: e7b2c9d4f1a3
Revises: d5f1a7c3e902
"""
from typing import Sequence, Union

from alembic import op

revision: str = "e7b2c9d4f1a3"
down_revision: Union[str, Sequence[str], None] = "d5f1a7c3e902"
branch_labels = None
depends_on = None

TABLES = ["fq_business_profiles", "fq_category_benchmarks"]


def upgrade() -> None:
    from app.database import Base
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables[t] for t in TABLES], checkfirst=True)


def downgrade() -> None:
    from app.database import Base
    import app.models  # noqa: F401
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables[t] for t in TABLES], checkfirst=True)
