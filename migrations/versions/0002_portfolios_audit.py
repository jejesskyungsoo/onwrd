"""Seed requested portfolios and enforce append-only audit events."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text("""
        INSERT INTO portfolios (code, name, created_at, updated_at, version) VALUES
        ('PIK','PIK',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1),
        ('LSI','LSI',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1),
        ('KSP','KSP',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1),
        ('BTBR','Batu Bara',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1),
        ('MIN','Mineral',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1)
    """))
    if op.get_context().dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION onwrd_audit_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'ONWRD audit events are append-only'; END $$;
        """)
        op.execute("""
            CREATE TRIGGER onwrd_audit_immutable
            BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_events
            FOR EACH STATEMENT EXECUTE FUNCTION onwrd_audit_append_only();
        """)
    else:
        op.execute("""
            CREATE TRIGGER onwrd_audit_no_update BEFORE UPDATE ON audit_events
            BEGIN SELECT RAISE(ABORT, 'ONWRD audit events are append-only'); END;
        """)
        op.execute("""
            CREATE TRIGGER onwrd_audit_no_delete BEFORE DELETE ON audit_events
            BEGIN SELECT RAISE(ABORT, 'ONWRD audit events are append-only'); END;
        """)


def downgrade():
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP TRIGGER onwrd_audit_immutable ON audit_events")
        op.execute("DROP FUNCTION onwrd_audit_append_only()")
    else:
        op.execute("DROP TRIGGER onwrd_audit_no_update")
        op.execute("DROP TRIGGER onwrd_audit_no_delete")
