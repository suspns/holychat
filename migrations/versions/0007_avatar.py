"""Small built-in profile emblems, no photo uploads."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    op.add_column(
        "profiles",
        sa.Column("avatar", sa.String(16), nullable=False, server_default="initial"),
    )


def downgrade():
    op.drop_column("profiles", "avatar")
