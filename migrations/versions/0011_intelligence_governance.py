"""Configurable role restrictions and persisted actions with stable entity references."""

from datetime import UTC, datetime
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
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


def upgrade():
    op.create_table("role_policies", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", sa.String(80), nullable=False), sa.Column("resource_name", sa.String(255), nullable=False),
        sa.Column("deny_read", sa.Boolean(), nullable=False), sa.Column("deny_write", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("role", "resource_name", name="uq_role_policies_role"), *lifecycle())
    op.create_index("ix_role_policies_role", "role_policies", ["role"])
    params = op.create_table("intelligence_settings", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(255), nullable=False, unique=True), sa.Column("value", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False), *lifecycle())
    now = datetime.now(UTC)
    op.bulk_insert(params, [dict(key=key, value=value, description=description, archived=False, created_at=now,
                               updated_at=now, version=1)
                            for key, value, description in (
        ("capacity_load_pct", 100, "Ambang rasio kapasitas terproyeksi"),
        ("deadline_days", 7, "Hari pemantauan target pekerjaan"),
        ("competency_expiry_days", 30, "Hari pemantauan brevet"),
    )])
    op.create_table("action_items", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("alert_type", sa.String(80), nullable=False),
        sa.Column("entity", sa.String(255), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("rule_key", sa.String(255), nullable=False, unique=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(80), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="RESTRICT")),
        sa.Column("due_on", sa.Date()), sa.Column("status", sa.String(80), nullable=False),
        sa.Column("resolution", sa.Text()), *lifecycle(False))
    for name in ("alert_type", "entity", "entity_id", "owner_id", "due_on"):
        op.create_index(f"ix_action_items_{name}", "action_items", [name])


def downgrade():
    raise RuntimeError("Gunakan cadangan sebelum 0011 untuk pemulihan.")
