"""Allow an undetermined end date on draft assignments."""

from datetime import date

from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("assignments") as table:
        table.alter_column("end_on", existing_type=sa.Date(), nullable=True)
        table.create_check_constraint("approved_assignment_has_end", "status = 'draf' OR end_on IS NOT NULL")
    references = sa.table("source_references", sa.column("dataset"), sa.column("source_data", sa.JSON()))
    assignments = sa.table(
        "assignments", sa.column("id"), sa.column("order_id"), sa.column("letter_no"), sa.column("status"),
        sa.column("start_on", sa.Date()), sa.column("end_on", sa.Date()), sa.column("worked_on", sa.Date()),
        sa.column("estimated_hours"), sa.column("version"),
    )
    conn = op.get_bind()
    stored = conn.scalars(sa.select(references.c.source_data).where(references.c.dataset == "biu-tkdn-nomor-surat")).all()
    for info in stored:
        if info.get("dating") != "estimasi berdasarkan tanggal surat, bukan catatan aktivitas aktual":
            continue
        letter = info.get("letter_no")
        if not letter or not info.get("letter_date"):
            continue
        day = date.fromisoformat(info["letter_date"])
        for link in info.get("assignments", []):
            conn.execute(assignments.update().where(
                assignments.c.id == link["assignment_id"], assignments.c.order_id == link["order_id"],
                assignments.c.letter_no == letter, assignments.c.status == "draf", assignments.c.version == 1,
                assignments.c.start_on == day, assignments.c.end_on == day,
                assignments.c.worked_on.is_(None), assignments.c.estimated_hours.is_(None),
            ).values(end_on=None, version=assignments.c.version + 1))


def downgrade():
    raise RuntimeError("Pemulihan revisi 0016 memerlukan cadangan yang sudah diverifikasi.")
