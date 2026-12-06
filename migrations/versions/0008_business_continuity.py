"""Customer lifecycle, expiry thresholds, and linked renewal opportunities."""

from datetime import UTC, datetime
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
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


def ref(name, table, mandatory=False):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="RESTRICT"), nullable=not mandatory)


def upgrade():
    rules = op.create_table("expiry_rules", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("days", sa.Integer(), nullable=False, unique=True),
        sa.Column("status", sa.String(80), nullable=False),
        sa.Column("priority", sa.String(80), nullable=False), *lifecycle())
    now = datetime.now(UTC)
    op.bulk_insert(rules, [dict(days=days, status=status, priority=priority, archived=False,
                               created_at=now, updated_at=now, version=1, created_by="migration-0008",
                               source_ref="Ambang tindak lanjut ONWRD")
                           for days, status, priority in (
                               (7, "mendesak", "tinggi"), (30, "mendesak", "tinggi"),
                               (60, "mendekati_jatuh_tempo", "sedang"),
                               (90, "mendekati_jatuh_tempo", "sedang"), (180, "skrining", "rendah"),
                           )])
    with op.batch_alter_table("prospects") as b:
        for name, target in (
            ("site_id", "customer_sites"), ("certificate_id", "certificates"),
            ("renewed_certificate_id", "certificates"),
        ):
            b.add_column(sa.Column(name, sa.Integer(), sa.ForeignKey(
                f"{target}.id", name=f"fk_prospects_{name}_{target}", ondelete="RESTRICT",
            )))
            b.create_index(f"ix_prospects_{name}", [name])
        b.add_column(sa.Column("renewal_cycle", sa.Integer()))
        b.add_column(sa.Column("source_kind", sa.String(80)))
        b.add_column(sa.Column("probability_basis", sa.String(255)))
        b.add_column(sa.Column("next_action", sa.Text()))
        b.add_column(sa.Column("lost_reason", sa.Text()))
        for name in ("close_on", "execution_from", "execution_to", "recognition_from", "recognition_to"):
            b.add_column(sa.Column(name, sa.Date()))
        b.create_unique_constraint("uq_prospects_renewal_cycle", ["certificate_id", "renewal_cycle"])
    op.add_column("followups", sa.Column("customer_response", sa.Text()))
    op.add_column("followups", sa.Column("next_action", sa.Text()))
    op.create_table("account_plans", sa.Column("id", sa.Integer(), primary_key=True),
        ref("customer_id", "customers", True), ref("owner_id", "employees"),
        sa.Column("title", sa.String(255), nullable=False), sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("status", sa.String(80), nullable=False), sa.Column("due_on", sa.Date()),
        sa.Column("next_action", sa.Text()), *lifecycle())
    for name in ("customer_id", "owner_id", "due_on"):
        op.create_index(f"ix_account_plans_{name}", "account_plans", [name])
    op.create_table("customer_identity_reviews", sa.Column("id", sa.Integer(), primary_key=True),
        ref("customer_id", "customers", True), ref("candidate_id", "customers", True),
        sa.Column("decision", sa.String(80), nullable=False), sa.Column("reason", sa.Text(), nullable=False),
        sa.UniqueConstraint("customer_id", "candidate_id", name="uq_customer_identity_reviews_customer_id"),
        *lifecycle())
    for name in ("customer_id", "candidate_id"):
        op.create_index(f"ix_customer_identity_reviews_{name}", "customer_identity_reviews", [name])


def downgrade():
    raise RuntimeError("Pulihkan cadangan terverifikasi untuk mengembalikan struktur sebelum 0008.")
