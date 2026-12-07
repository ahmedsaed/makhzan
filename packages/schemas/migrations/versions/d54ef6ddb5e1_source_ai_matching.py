"""sources.ai_matching: keep a shop's listings out of AI matching

Expand-only. `sources.ai_matching` is sources.toml's `ai_matching` (default
true), rewritten by every sync. False: the source's listings take no part in AI
matching (no producer offers them, the broker cancels a job naming one, the
regroup reads no AI decision involving one); nothing is hidden. Every existing
row stays in.

Revision ID: d54ef6ddb5e1
Revises: 2f6992bf1953
Create Date: 2026-12-06 23:21:59.740110

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "d54ef6ddb5e1"
down_revision: Union[str, Sequence[str], None] = "2f6992bf1953"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "sources",
        sa.Column("ai_matching", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("sources", "ai_matching")
