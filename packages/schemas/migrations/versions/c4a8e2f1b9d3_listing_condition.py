"""listing condition: new, used, refurbished or open box, on listings and products

A listing's condition (makhzan_schemas.condition) keeps used stock out of new
products: the regroup never puts two conditions in one product, and search
shows new products unless asked for the others
(docs/decisions/0007-listing-condition.md). A product's condition is its
offers' one, copied by the regroup.

Additive, with a default: every existing row is new, which is what every
listing was taken to be until now. The next sweep of each shop sets the
listings its configuration or titles say are not; the regroup after it moves
them to products of their own. A worker of the previous version still running
while this migrates never reads or writes these columns, and its inserts take
the default.

Revision ID: c4a8e2f1b9d3
Revises: b7e3c91d4a2f
Create Date: 2026-12-14 23:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a8e2f1b9d3"
down_revision: str | Sequence[str] | None = "b7e3c91d4a2f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECK = "condition IN ('new', 'used', 'refurbished', 'open_box')"


def upgrade() -> None:
    for table, name in (("listings", "ck_listing_condition"), ("products", "ck_product_condition")):
        op.add_column(
            table,
            sa.Column("condition", sa.String(length=16), server_default="new", nullable=False),
        )
        op.create_check_constraint(name, table, CHECK)


def downgrade() -> None:
    for table, name in (("products", "ck_product_condition"), ("listings", "ck_listing_condition")):
        op.drop_constraint(name, table, type_="check")
        op.drop_column(table, "condition")
