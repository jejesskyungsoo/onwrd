"""Classify employees using the verified Semarang BIU roster."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("biu_roster", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("employees", sa.Column("staff_portfolio", sa.String(255)))
    op.add_column("employees", sa.Column("service_area", sa.String(255)))


def downgrade():
    with op.batch_alter_table("employees") as table:
        table.drop_column("service_area")
        table.drop_column("staff_portfolio")
        table.drop_column("biu_roster")
