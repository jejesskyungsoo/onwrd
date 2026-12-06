"""Record additional competency requirements on individual orders."""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "order_competency_requirements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("assignment_role", sa.String(80), nullable=False),
        sa.Column("certificate_required", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("order_id", "name", "assignment_role"),
        sa.CheckConstraint("assignment_role IN ('semua', 'PIC', 'Assessor')", name="assignment_role"),
    )


def downgrade():
    raise RuntimeError("Gunakan cadangan terverifikasi untuk memulihkan skema sebelum 0013.")
