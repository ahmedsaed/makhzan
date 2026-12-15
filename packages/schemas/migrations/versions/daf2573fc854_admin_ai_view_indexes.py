"""admin AI view indexes

Two indexes for the admin dashboard's AI view (apps/ingestion/admin), measured
with EXPLAIN ANALYZE against a production backup:

- `ai_scores(scored_at)`: the AI status (`makhzan_schemas.ai.status.collect`,
  also `./makhzan ai status` and the broker's status) counts the scores of the
  last 24 hours and 7 days, three times a view. Without it each reads the whole
  score history, which grows with every night's work (17 ms each at 300k rows,
  under 1 ms with it).
- `listings(matched_ai_decision_id) WHERE matched_ai_decision_id IS NOT NULL`:
  the AI merges in effect (`admin.data.ai_merges`) are the few listings an AI
  decision linked; without it, every listing is read to find them (38 ms, 7 ms
  with it). `ck_listing_matched_ai_decision` makes it the same set as
  `matched_via = 'ai'` with a decision.

Both are small (about 5 MB and 100 kB at the backup's size) and built in well
under a second there. Built CONCURRENTLY so the workers' writes to these tables
are never blocked during a deploy; that cannot run inside a transaction, hence
the autocommit block.

Revision ID: daf2573fc854
Revises: c4a8e2f1b9d3
Create Date: 2026-12-15 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "daf2573fc854"
down_revision: str | Sequence[str] | None = "c4a8e2f1b9d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = [
    ("ix_ai_score_scored_at", "ai_scores", ["scored_at"], None),
    (
        "ix_listing_matched_ai_decision",
        "listings",
        ["matched_ai_decision_id"],
        sa.text("matched_ai_decision_id IS NOT NULL"),
    ),
]


def upgrade() -> None:
    """Upgrade schema."""
    with op.get_context().autocommit_block():
        for name, table, columns, where in INDEXES:
            op.create_index(
                name,
                table,
                columns,
                postgresql_where=where,
                postgresql_concurrently=True,
                if_not_exists=True,
            )


def downgrade() -> None:
    """Downgrade schema."""
    with op.get_context().autocommit_block():
        for name, table, _, _ in reversed(INDEXES):
            op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
