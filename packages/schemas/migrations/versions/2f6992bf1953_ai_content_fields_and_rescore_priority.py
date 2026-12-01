"""ai content fields and the "not same" re-score priority (D30, owner 2026-12-01)

- `ai_content_fields`: per-field fingerprints of a listing text, by its content hash
  (`makhzan_schemas.ai.fields`), so the re-score trigger can tell a change that only
  added information from any other. Filled by the next producer run (every current
  text) and by every decision written; nothing to backfill here.
- Data: queued re-score jobs of standing "not same" decisions that were offered at 60
  (a text change, or a judge-switch job raised by one) go to 55, the new
  `triggers.RESCORE_CHANGED`, so they no longer share the new candidates' priority
  and, being older, lease ahead of them. Idempotent: it only moves 60 to 55. Leased
  jobs are left alone (a worker holds them).

Revision ID: 2f6992bf1953
Revises: c3f1a7d2b8e4
Create Date: 2026-12-01 19:02:09.127062

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "2f6992bf1953"
down_revision: str | Sequence[str] | None = "c3f1a7d2b8e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NOT_SAME_RESCORES = """
    UPDATE ai_jobs j SET priority = {to}
     WHERE j.status = 'queued' AND j.reason = 'rescore' AND j.priority = {frm}
       AND EXISTS (
           SELECT 1 FROM ai_decisions d
            WHERE d.pipeline = j.pipeline AND d.listing_a = j.listing_a
              AND d.listing_b = j.listing_b
              AND d.state = 'standing' AND d.outcome = 'not_same'
       )
"""


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "ai_content_fields",
        sa.Column("content_sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column("fields_version", sa.SmallInteger(), nullable=False),
        sa.Column("fields", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("content_sha256"),
    )  # fmt: skip
    op.execute(_NOT_SAME_RESCORES.format(to=55, frm=60))


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(_NOT_SAME_RESCORES.format(to=60, frm=55))
    op.drop_table("ai_content_fields")
