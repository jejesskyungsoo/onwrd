"""Register customer legal documents and phase-specific TKDN task letters."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def fk(name, table, *, nullable=False, primary_key=False):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="RESTRICT"),
                     nullable=nullable, primary_key=primary_key)


def timestamps():
    return (
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
    )


def link_legacy_certificates():
    certificates = sa.table("certificates", sa.column("order_id"), sa.column("product_id"))
    products = sa.table("products", sa.column("id"), sa.column("order_id"))
    order_id = sa.select(products.c.order_id).where(products.c.id == certificates.c.product_id).scalar_subquery()
    op.execute(certificates.update().where(
        certificates.c.order_id.is_(None), order_id.is_not(None),
    ).values(order_id=order_id))


def upgrade():
    link_legacy_certificates()
    op.create_table(
        "customer_legal_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("customer_id", "customers"),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("issued_on", sa.Date()),
        sa.Column("source_ref", sa.String(255)),
        sa.Column("status", sa.String(80), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_customer_legal_documents_customer_id", "customer_legal_documents", ["customer_id"])
    op.create_table(
        "task_letters",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("order_id", "orders"),
        sa.Column("phase", sa.String(80), nullable=False),
        sa.Column("letter_no", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("start_on", sa.Date(), nullable=False),
        sa.Column("end_on", sa.Date(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("order_id", "phase", name="uq_task_letters_order_id"),
    )
    op.create_index("ix_task_letters_order_id", "task_letters", ["order_id"])
    op.create_index("ix_task_letters_start_on", "task_letters", ["start_on"])
    op.create_table(
        "task_letter_verifiers",
        fk("task_letter_id", "task_letters", primary_key=True),
        fk("assignment_id", "assignments", primary_key=True),
    )
    op.create_index("ix_task_letter_verifiers_assignment_id", "task_letter_verifiers", ["assignment_id"])
    op.create_table(
        "record_files",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("legal_document_id", "customer_legal_documents", nullable=True),
        fk("task_letter_id", "task_letters", nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("(legal_document_id IS NULL) <> (task_letter_id IS NULL)", name="record_file_parent"),
        sa.UniqueConstraint("legal_document_id", "revision", name="uq_record_files_legal_document_id"),
        sa.UniqueConstraint("task_letter_id", "revision", name="uq_record_files_task_letter_id"),
    )


def downgrade():
    raise RuntimeError("Gunakan cadangan sebelum revisi 0015 untuk memulihkan skema dan data.")
