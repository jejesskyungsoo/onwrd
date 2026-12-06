"""Store supporting documents for assignments and competencies."""

from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "supporting_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("assignment_id", sa.Integer(), sa.ForeignKey("assignments.id", ondelete="RESTRICT")),
        sa.Column("competency_id", sa.Integer(), sa.ForeignKey("competencies.id", ondelete="RESTRICT")),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(assignment_id IS NULL) <> (competency_id IS NULL)", name="supporting_file_parent",
        ),
    )
    op.create_index("ix_supporting_files_assignment_id", "supporting_files", ["assignment_id"])
    op.create_index("ix_supporting_files_competency_id", "supporting_files", ["competency_id"])


def downgrade():
    op.drop_table("supporting_files")
