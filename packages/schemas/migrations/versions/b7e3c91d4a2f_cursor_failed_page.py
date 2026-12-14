"""cursor failed page: remember a page that keeps failing, and pages passed over

A partition whose page the shop answers with an error every run used to stop
there for good: the cursor stays on the failing page, so the next run asks for
it first, and a long `Retry-After` on that answer held the shop's host until
the run after. `failed_page` and `failed_runs` count the runs in a row a page
failed; after `pipeline.STUCK_PAGE_RUNS` the sweep moves past it and records it
in `skipped_pages`, which keeps that cycle from archiving anything.

Additive, with defaults: a worker of the previous version still running while
this migrates never reads or writes these columns.

Revision ID: b7e3c91d4a2f
Revises: 4c2d7a542167
Create Date: 2026-12-14 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b7e3c91d4a2f"
down_revision: str | Sequence[str] | None = "4c2d7a542167"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("source_cursors", sa.Column("failed_page", sa.Integer(), nullable=True))
    op.add_column(
        "source_cursors",
        sa.Column("failed_runs", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "source_cursors",
        sa.Column(
            "skipped_pages",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("source_cursors", "skipped_pages")
    op.drop_column("source_cursors", "failed_runs")
    op.drop_column("source_cursors", "failed_page")
