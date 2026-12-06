"""Project costs, explicit recognition assumptions, and forecast snapshots."""

from datetime import UTC, datetime
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def lifecycle(archive=True):
    return (
        *([sa.Column("archived", sa.Boolean(), nullable=False)] if archive else []),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_ref", sa.String(255)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("updated_by", sa.String(255)),
    )


def link(column, table, required=False, unique=False):
    return sa.Column(column, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="RESTRICT"),
                     nullable=not required, unique=unique)


def money(field, needed=False):
    return sa.Column(field, sa.Numeric(24, 6), nullable=not needed)


def upgrade():
    op.create_table("project_costs", sa.Column("id", sa.Integer(), primary_key=True),
        link("order_id", "orders", True), sa.Column("reference", sa.String(255), nullable=False, unique=True),
        sa.Column("incurred_on", sa.Date(), nullable=False), money("amount", True),
        sa.Column("kind", sa.String(80), nullable=False), sa.Column("status", sa.String(80), nullable=False),
        *lifecycle())
    for field in ("order_id", "incurred_on"):
        op.create_index(f"ix_project_costs_{field}", "project_costs", [field])
    op.create_table("project_cost_reviews", sa.Column("id", sa.Integer(), primary_key=True),
        link("order_id", "orders", True), sa.Column("month", sa.Date(), nullable=False),
        sa.Column("direct_complete", sa.Boolean(), nullable=False),
        sa.Column("operating_complete", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("order_id", "month", name="uq_project_cost_reviews_order_id"), *lifecycle())
    for field in ("order_id", "month"):
        op.create_index(f"ix_project_cost_reviews_{field}", "project_cost_reviews", [field])
    op.create_table("backlog_recognition", sa.Column("id", sa.Integer(), primary_key=True),
        link("order_id", "orders", True, unique=True),
        sa.Column("from_on", sa.Date(), nullable=False), sa.Column("to_on", sa.Date(), nullable=False),
        money("portion", True), sa.Column("assumption", sa.Text(), nullable=False),
        sa.Column("status", sa.String(80), nullable=False), *lifecycle())
    op.create_index("ix_backlog_recognition_order_id", "backlog_recognition", ["order_id"])
    scenarios = op.create_table("forecast_scenarios", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False, unique=True),
        money("backlog_factor", True), money("pipeline_factor", True), *lifecycle())
    now = datetime.now(UTC)
    op.bulk_insert(scenarios, [dict(name=name, backlog_factor=backlog, pipeline_factor=pipeline,
        archived=False, created_at=now, updated_at=now, version=1, source_ref="Asumsi skenario usulan")
        for name, backlog, pipeline in (("Konservatif", ".8", ".75"), ("Dasar", "1", "1"), ("Optimistis", "1", "1.15"))])
    op.create_table("forecast_snapshots", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False), sa.Column("month", sa.Date(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        link("user_id", "users", True), link("scenario_id", "forecast_scenarios"),
        link("scope_unit_id", "org_units"), link("scope_portfolio_id", "portfolios"),
        sa.Column("result", sa.JSON(), nullable=False), *lifecycle(False))
    for field in ("month", "user_id", "scenario_id", "scope_unit_id", "scope_portfolio_id"):
        op.create_index(f"ix_forecast_snapshots_{field}", "forecast_snapshots", [field])


def downgrade():
    raise RuntimeError("Gunakan cadangan sebelum 0010 untuk pemulihan data dan skema.")
