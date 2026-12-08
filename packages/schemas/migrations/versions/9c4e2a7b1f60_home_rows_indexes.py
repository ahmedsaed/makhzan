"""home rows indexes

Indexes for the homepage's product rows (apps/api/app/home.py), measured with
EXPLAIN ANALYZE against a production backup:

- `price_observations(observed_at)`: "Lower prices this week" and "Back in
  stock" read every change in a seven-day window across all listings, and the
  window ends at `max(observed_at)`. Without it both scan the whole history,
  which grows with every crawl.
- `listings(first_seen_at)`: "Newly listed" starts from the listings first
  seen in the window instead of sorting every listing.
- `listings(source, first_seen_at)`: each shop's first crawl, a `min()` per
  shop, read from the index.
- `listings(supplier_id, source_url)` and `listings(supplier_id,
  lower(title_en))`: whether the shop listed the same page or title before (a
  re-keyed listing, not a new product). This check was most of the row's time.

Built CONCURRENTLY so the crawl's writes to these tables are never blocked
during a deploy; that cannot run inside a transaction, hence the autocommit
block.

Revision ID: 9c4e2a7b1f60
Revises: 5b7e0c1d9a42
Create Date: 2026-12-08 15:20:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9c4e2a7b1f60"
down_revision: str | Sequence[str] | None = "5b7e0c1d9a42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = [
    ("ix_price_observation_time", "price_observations", ["observed_at"]),
    ("ix_listing_first_seen", "listings", ["first_seen_at"]),
    ("ix_listing_source_first_seen", "listings", ["source", "first_seen_at"]),
    ("ix_listing_supplier_url", "listings", ["supplier_id", "source_url"]),
    ("ix_listing_supplier_title", "listings", ["supplier_id", sa.text("lower(title_en)")]),
]


def upgrade() -> None:
    """Upgrade schema."""
    with op.get_context().autocommit_block():
        for name, table, columns in INDEXES:
            op.create_index(name, table, columns, postgresql_concurrently=True, if_not_exists=True)


def downgrade() -> None:
    """Downgrade schema."""
    with op.get_context().autocommit_block():
        for name, table, _ in reversed(INDEXES):
            op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
