"""Account security columns on users: active flag, lockout, timestamps.

Revision ID: 0002_auth_security
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_auth_security"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("is_active", sa.Boolean(), nullable=False,
                                   server_default=sa.true()))
        batch.add_column(sa.Column("failed_login_attempts", sa.Integer(),
                                   nullable=False, server_default="0"))
        batch.add_column(sa.Column("locked_until", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("last_login_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("users") as batch:
        for column in ("created_at", "last_login_at", "locked_until",
                       "failed_login_attempts", "is_active"):
            batch.drop_column(column)
