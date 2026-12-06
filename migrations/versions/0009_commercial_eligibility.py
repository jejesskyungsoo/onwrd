"""Eligibility scoped by sector and human review of customer-service opportunities."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def routine():
    return (
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_ref", sa.String(255)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("updated_by", sa.String(255)),
    )


def fk(name, table, required=True):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="RESTRICT"), nullable=not required)


def upgrade():
    op.create_table("service_eligibility", sa.Column("id", sa.Integer(), primary_key=True),
        fk("service_id", "services"), fk("sector_id", "industry_sectors"),
        sa.Column("stage", sa.String(80), nullable=False),
        sa.Column("decision", sa.String(80), nullable=False),
        sa.Column("authorization_ref", sa.String(255)),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in
          ("need_weight", "expiry_weight", "relationship_weight", "value_weight", "resource_weight")),
        sa.UniqueConstraint("service_id", "sector_id", "stage", name="uq_service_eligibility_service_id"),
        *routine())
    for field in ("service_id", "sector_id"):
        op.create_index(f"ix_service_eligibility_{field}", "service_eligibility", [field])
    op.create_table("customer_service_reviews", sa.Column("id", sa.Integer(), primary_key=True),
        fk("customer_id", "customers"), fk("rule_id", "service_eligibility"),
        fk("owner_id", "employees", required=False), sa.Column("status", sa.String(80), nullable=False),
        sa.Column("need_confirmed", sa.Boolean(), nullable=False),
        sa.Column("resources_confirmed", sa.Boolean(), nullable=False),
        sa.Column("conflict_cleared", sa.Boolean(), nullable=False),
        sa.Column("estimated_value", sa.Numeric(24, 6)),
        sa.Column("evidence", sa.Text()),
        sa.UniqueConstraint("customer_id", "rule_id", name="uq_customer_service_reviews_customer_id"),
        *routine())
    for field in ("customer_id", "rule_id", "owner_id"):
        op.create_index(f"ix_customer_service_reviews_{field}", "customer_service_reviews", [field])


def downgrade():
    raise RuntimeError("Gunakan cadangan sebelum 0009 untuk pemulihan data dan skema.")
