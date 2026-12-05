"""Personnel roles, work classification, and workload policy."""

from datetime import UTC, datetime

from alembic import op
import sqlalchemy as sa


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def lifecycle():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    ]


def catalog_ref(batch, table, field):
    batch.add_column(sa.Column(field, sa.Integer(), sa.ForeignKey(
        "work_catalog.id", ondelete="RESTRICT", name=f"fk_{table}_{field}_work_catalog",
    )))
    batch.create_index(f"ix_{table}_{field}", [field])


def upgrade():
    op.create_table(
        "work_catalog",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("group_name", sa.String(255)),
        sa.Column("archived", sa.Boolean(), nullable=False),
        *lifecycle(),
        sa.UniqueConstraint("service_id", "kind", "name", name="uq_work_catalog_service_id"),
    )
    op.create_index("ix_work_catalog_service_id", "work_catalog", ["service_id"])
    op.create_index("ix_work_catalog_name", "work_catalog", ["name"])
    policy = op.create_table(
        "workload_policy",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        *[sa.Column(name, sa.Numeric(24, 6), nullable=False) for name in (
            "light", "medium", "complex", "low_points", "high_points", "low_percent", "high_percent",
        )],
        *[sa.Column(name, sa.Integer(), nullable=False) for name in (
            "availability_weight", "experience_weight", "competence_weight", "experience_target",
        )],
        sa.Column("allocation", sa.String(80), nullable=False),
        sa.Column("allow_dual_role", sa.Boolean(), nullable=False),
        *lifecycle(),
    )
    now = datetime.now(UTC)
    op.bulk_insert(policy, [{
        "id": 1, "name": "Kebijakan workload personel",
        "light": 1, "medium": 2, "complex": 3,
        "low_points": 2, "high_points": 5, "low_percent": 40, "high_percent": 80,
        "availability_weight": 40, "experience_weight": 35, "competence_weight": 25,
        "experience_target": 3, "allocation": "merata", "allow_dual_role": False,
        "created_at": now, "updated_at": now, "version": 1,
    }])
    op.add_column("employees", sa.Column("workload_capacity", sa.Numeric(24, 6)))
    with op.batch_alter_table("orders") as batch:
        catalog_ref(batch, "orders", "work_type_id")
        catalog_ref(batch, "orders", "catalog_product_id")
        batch.add_column(sa.Column("complexity", sa.String(80)))
    with op.batch_alter_table("products") as batch:
        catalog_ref(batch, "products", "catalog_product_id")
    with op.batch_alter_table("service_requirements") as batch:
        catalog_ref(batch, "service_requirements", "work_type_id")
        catalog_ref(batch, "service_requirements", "catalog_product_id")
        batch.add_column(sa.Column("certificate_required", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.drop_constraint("uq_service_requirements_service_id", type_="unique")
        batch.create_unique_constraint("uq_service_requirements_service_id", [
            "service_id", "name", "assignment_role", "work_type_id", "catalog_product_id",
        ])
    op.create_table(
        "order_team",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("role", sa.String(80), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("contribution", sa.Numeric(24, 6)),
        sa.Column("reason", sa.Text()),
        sa.Column("assigned_on", sa.Date(), nullable=False),
        sa.Column("released_on", sa.Date()),
        sa.CheckConstraint("role IN ('PIC', 'Assessor')", name=op.f("ck_order_team_role")),
        sa.CheckConstraint("contribution > 0", name=op.f("ck_order_team_contribution")),
    )
    op.create_index("ix_order_team_order_id", "order_team", ["order_id"])
    op.create_index("ix_order_team_employee_id", "order_team", ["employee_id"])
    active = sa.text("released_on IS NULL")
    op.create_index("uq_order_team_active", "order_team", ["order_id", "employee_id", "role"],
                    unique=True, postgresql_where=active, sqlite_where=active)


def downgrade():
    op.drop_table("order_team")
    with op.batch_alter_table("service_requirements") as batch:
        batch.drop_constraint("uq_service_requirements_service_id", type_="unique")
        batch.create_unique_constraint("uq_service_requirements_service_id", ["service_id", "name", "assignment_role"])
        batch.drop_column("certificate_required")
        for field in ("work_type_id", "catalog_product_id"):
            batch.drop_index(f"ix_service_requirements_{field}")
            batch.drop_constraint(f"fk_service_requirements_{field}_work_catalog", type_="foreignkey")
            batch.drop_column(field)
    for table, fields in (("orders", ("work_type_id", "catalog_product_id")), ("products", ("catalog_product_id",))):
        with op.batch_alter_table(table) as batch:
            for field in fields:
                batch.drop_index(f"ix_{table}_{field}")
                batch.drop_constraint(f"fk_{table}_{field}_work_catalog", type_="foreignkey")
                batch.drop_column(field)
            if table == "orders":
                batch.drop_column("complexity")
    op.drop_column("employees", "workload_capacity")
    op.drop_table("workload_policy")
    op.drop_table("work_catalog")
