"""Master geografis, bukti kompetensi, dan alokasi estimasi workload."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def lifecycle():
    return (
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("source_ref", sa.String(255)),
        sa.Column("created_by", sa.String(255)),
        sa.Column("updated_by", sa.String(255)),
    )


def fk(name, target, required=False):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{target}.id", ondelete="RESTRICT"), nullable=not required)


def add_refs(table, refs):
    with op.batch_alter_table(table) as batch:
        for column, target in refs:
            batch.add_column(sa.Column(column, sa.Integer(), sa.ForeignKey(
                f"{target}.id", name=f"fk_{table}_{column}_{target}", ondelete="RESTRICT",
            )))
            batch.create_index(f"ix_{table}_{column}", [column])


def add_names(table, names):
    for name in names:
        op.add_column(table, sa.Column(name, sa.String(255)))


def upgrade():
    op.create_table("industry_sectors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(255), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False), *lifecycle())
    op.create_table("customer_sites",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("customer_id", "customers", required=True),
        fk("unit_id", "org_units"),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("address", sa.Text()),
        sa.Column("province", sa.String(255)),
        sa.Column("city", sa.String(255)),
        sa.Column("latitude", sa.Numeric(24, 6)),
        sa.Column("longitude", sa.Numeric(24, 6)),
        sa.Column("geo_status", sa.String(80), nullable=False),
        sa.UniqueConstraint("customer_id", "name", name="uq_customer_sites_customer_id"),
        *lifecycle())
    for column in ("customer_id", "unit_id", "province", "city"):
        op.create_index(f"ix_customer_sites_{column}", "customer_sites", [column])

    add_refs("customers", (("sector_id", "industry_sectors"), ("owner_id", "employees")))
    add_names("customers", ("kbli", "group_name"))
    add_refs("orders", (("site_id", "customer_sites"), ("coordinator_id", "employees")))
    op.add_column("orders", sa.Column("description", sa.Text()))
    add_names("orders", ("reference_document",))

    add_refs("certificates", (("account_owner_id", "employees"), ("previous_id", "certificates")))
    add_names("certificates", ("certificate_type", "issuer", "revocation_reason"))
    op.add_column("certificates", sa.Column("revoked_on", sa.Date()))
    add_refs("competencies", (("service_id", "services"),))
    add_names("competencies", ("level", "evidence"))
    op.add_column("competencies", sa.Column("validation_state", sa.String(80)))

    op.create_table("training_records",
        sa.Column("id", sa.Integer(), primary_key=True), fk("employee_id", "employees", required=True),
        fk("service_id", "services"), sa.Column("title", sa.String(255), nullable=False),
        sa.Column("provider", sa.String(255)), sa.Column("start_on", sa.Date(), nullable=False),
        sa.Column("end_on", sa.Date()), sa.Column("status", sa.String(80), nullable=False),
        sa.Column("evidence", sa.String(255)),
        sa.UniqueConstraint("employee_id", "title", "start_on", name="uq_training_records_employee_id"),
        *lifecycle())
    op.create_index("ix_training_records_employee_id", "training_records", ["employee_id"])
    op.create_index("ix_training_records_service_id", "training_records", ["service_id"])
    op.create_index("ix_training_records_start_on", "training_records", ["start_on"])

    op.create_table("workload_estimates",
        sa.Column("id", sa.Integer(), primary_key=True), fk("order_id", "orders", required=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("activity_type", sa.String(80), nullable=False),
        sa.Column("start_on", sa.Date(), nullable=False), sa.Column("end_on", sa.Date(), nullable=False),
        sa.Column("person_hours", sa.Numeric(24, 6), nullable=False),
        sa.Column("elapsed_days", sa.Numeric(24, 6)),
        sa.Column("basis", sa.String(80), nullable=False), sa.Column("assumption", sa.Text()),
        *lifecycle())
    for column in ("order_id", "start_on"):
        op.create_index(f"ix_workload_estimates_{column}", "workload_estimates", [column])
    op.create_table("workload_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("estimate_id", "workload_estimates", required=True),
        fk("assignment_id", "assignments", required=True),
        sa.Column("work_day", sa.Date(), nullable=False), sa.Column("hours", sa.Numeric(24, 6), nullable=False),
        sa.UniqueConstraint("estimate_id", "assignment_id", "work_day", name="uq_workload_allocations_estimate_id"),
        *lifecycle())
    for column in ("estimate_id", "assignment_id", "work_day"):
        op.create_index(f"ix_workload_allocations_{column}", "workload_allocations", [column])

    op.create_table("import_rows",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("run_id", "import_runs", required=True),
        sa.Column("row_no", sa.Integer(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(255), nullable=False),
        sa.Column("source_values", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.UniqueConstraint("run_id", "row_no", name="uq_import_rows_run_id"))
    op.create_index("ix_import_rows_run_id", "import_rows", ["run_id"])


def downgrade():
    raise RuntimeError("Gunakan cadangan sebelum perubahan skema untuk pemulihan dengan data utuh.")
