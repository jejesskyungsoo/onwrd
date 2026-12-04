"""BIU project milestones, source workload, and annual RKAP."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def lifecycle(archive=False):
    columns = [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
               sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
               sa.Column("version", sa.Integer(), nullable=False)]
    if archive:
        columns.append(sa.Column("archived", sa.Boolean(), nullable=False))
    return columns


def upgrade():
    op.add_column("orders", sa.Column("source_seen_on", sa.Date()))
    op.create_index(op.f("ix_orders_source_seen_on"), "orders", ["source_seen_on"])
    op.add_column("workflow_steps", sa.Column("optional", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("workflow_steps", sa.Column("milestone", sa.String(80), nullable=False, server_default="umum"))
    op.add_column("project_stages", sa.Column("optional", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "annual_revenue_targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("portfolio_id", sa.Integer(), sa.ForeignKey("portfolios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(24, 4), nullable=False),
        sa.Column("source_reference", sa.String(255), nullable=False),
        *lifecycle(archive=True),
        sa.UniqueConstraint("portfolio_id", "year"),
    )
    op.create_index(op.f("ix_annual_revenue_targets_year"), "annual_revenue_targets", ["year"])
    op.create_table(
        "fte_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_key", sa.String(255), unique=True, nullable=False),
        sa.Column("import_id", sa.Integer(), sa.ForeignKey("import_runs.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("source_person", sa.String(255), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="RESTRICT")),
        sa.Column("month", sa.Date()),
        sa.Column("source_orders", sa.Text()),
        sa.Column("source_customer", sa.String(255)),
        sa.Column("work", sa.Text()),
        sa.Column("work_type", sa.String(255)),
        sa.Column("quantity", sa.Numeric(24, 6)),
        sa.Column("basis", sa.String(80), nullable=False),
        sa.Column("person_days", sa.Numeric(24, 6)),
        sa.Column("effective_days", sa.Numeric(24, 6)),
        sa.Column("hours", sa.Numeric(24, 6)),
        sa.Column("fte", sa.Numeric(24, 6)),
        *lifecycle(),
    )
    op.create_index(op.f("ix_fte_observations_import_id"), "fte_observations", ["import_id"])
    op.create_index(op.f("ix_fte_observations_employee_id"), "fte_observations", ["employee_id"])
    op.create_index(op.f("ix_fte_observations_month"), "fte_observations", ["month"])
    op.create_table(
        "fte_order_links",
        sa.Column("observation_id", sa.Integer(), sa.ForeignKey("fte_observations.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), primary_key=True),
    )
    op.create_index(op.f("ix_fte_order_links_order_id"), "fte_order_links", ["order_id"])


def downgrade():
    op.drop_table("fte_order_links")
    op.drop_table("fte_observations")
    op.drop_table("annual_revenue_targets")
    with op.batch_alter_table("project_stages") as batch:
        batch.drop_column("optional")
    with op.batch_alter_table("workflow_steps") as batch:
        batch.drop_column("milestone")
        batch.drop_column("optional")
    with op.batch_alter_table("orders") as batch:
        batch.drop_index(op.f("ix_orders_source_seen_on"))
        batch.drop_column("source_seen_on")
