"""Order registration, master hierarchy, work confirmation, and billing evidence."""

from datetime import UTC, datetime

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def lifecycle():
    return (
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    )


def reference(batch, source, name, target):
    batch.add_column(sa.Column(name, sa.Integer(), sa.ForeignKey(
        f"{target}.id", name=f"fk_{source}_{name}_{target}", ondelete="RESTRICT",
    )))
    batch.create_index(f"ix_{source}_{name}", [name])


def upgrade():
    org = op.create_table(
        "org_units", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(255), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False, unique=True),
        sa.Column("kind", sa.String(80), nullable=False), *lifecycle(),
    )
    now = datetime.now(UTC)
    op.bulk_insert(org, [
        {"code": code, "name": name, "kind": kind, "archived": False,
         "created_at": now, "updated_at": now, "version": 1}
        for code, name, kind in (
            ("SEMARANG", "Cabang Semarang", "cabang"),
            ("KUDUS", "UP Kudus", "up"),
            ("SURAKARTA", "UP Surakarta", "up"),
        )
    ])
    op.create_table(
        "subportfolios", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("portfolio_id", sa.Integer(), sa.ForeignKey("portfolios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False), *lifecycle(),
        sa.UniqueConstraint("portfolio_id", "code", name="uq_subportfolios_portfolio_id"),
    )
    op.create_index("ix_subportfolios_portfolio_id", "subportfolios", ["portfolio_id"])
    for table, refs in (
        ("services", (("subportfolio_id", "subportfolios"),)),
        ("customers", (("unit_id", "org_units"),)),
        ("employees", (("unit_id", "org_units"), ("portfolio_id", "portfolios"))),
        ("documents", (("stage_id", "project_stages"),)),
        ("revenue_ledger", (("unit_id", "org_units"),)),
    ):
        with op.batch_alter_table(table) as batch:
            for name, target in refs:
                reference(batch, table, name, target)

    with op.batch_alter_table("users") as batch:
        reference(batch, "users", "scope_unit_id", "org_units")
        reference(batch, "users", "scope_portfolio_id", "portfolios")
        batch.add_column(sa.Column("scope_personal", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("orders") as batch:
        batch.alter_column("erp_no", existing_type=sa.String(255), nullable=True)
        batch.add_column(sa.Column("draft_no", sa.String(255)))
        batch.create_unique_constraint("uq_orders_draft_no", ["draft_no"])
        reference(batch, "orders", "subportfolio_id", "subportfolios")
        reference(batch, "orders", "unit_id", "org_units")
        for name in ("company_address", "project_address"):
            batch.add_column(sa.Column(name, sa.String(255)))
        for name in (
            "erp_registered_on", "meeting_on", "execution_start_on", "execution_end_on",
            "survey_end_planned_on", "survey_end_actual_on", "documents_ready_on", "report_ready_on",
        ):
            batch.add_column(sa.Column(name, sa.Date()))
    op.execute("""UPDATE orders SET unit_id = (SELECT id FROM org_units WHERE code = 'SEMARANG')
        WHERE source_origin = 'Konsolidasi BIU · Sheet2'""")
    op.execute("""UPDATE revenue_ledger SET unit_id = org_units.id FROM org_units
        WHERE lower(revenue_ledger.unit) = lower(org_units.name)""")

    with op.batch_alter_table("certificates") as batch:
        batch.alter_column("product_id", existing_type=sa.Integer(), nullable=True)
        reference(batch, "certificates", "order_id", "orders")
        batch.add_column(sa.Column("result_type", sa.String(80), nullable=False, server_default="sertifikat"))
        batch.add_column(sa.Column("validity", sa.String(80), nullable=False, server_default="belum_diketahui"))
    op.execute("UPDATE certificates SET validity = 'berlaku_sampai' WHERE expires_on IS NOT NULL")
    op.add_column("pad", sa.Column("issued_on", sa.Date()))
    op.create_index("ix_pad_issued_on", "pad", ["issued_on"])
    op.add_column("assignments", sa.Column("worked_on", sa.Date()))
    op.create_index("ix_assignments_worked_on", "assignments", ["worked_on"])


def downgrade():
    raise RuntimeError("Pulihkan cadangan sebelum 0006 agar data pencatatan ERP, hasil pekerjaan, dan cakupan akses utuh.")
