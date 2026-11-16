"""exchange bucket ledger: one row per upload URL issued to a model worker

The backend enforces the bucket's storage, daily and monthly operation limits from these rows and
deletes the objects after the retention period.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exchange_objects",
        sa.Column("key", sa.String(length=300), nullable=False),
        sa.Column("worker", sa.String(length=16), nullable=False),
        sa.Column("task_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bytes", sa.BigInteger(), nullable=True),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_reason", sa.String(length=20), nullable=True),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_exchange_objects")),
    )
    op.create_index(op.f("ix_exchange_objects_task_id"), "exchange_objects", ["task_id"])
    op.create_index(op.f("ix_exchange_objects_issued_at"), "exchange_objects", ["issued_at"])
    op.create_index(op.f("ix_exchange_objects_deleted_at"), "exchange_objects", ["deleted_at"])


def downgrade() -> None:
    op.drop_table("exchange_objects")
