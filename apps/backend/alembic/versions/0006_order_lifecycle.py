"""Durable simulator deadlines and an append-only order journal."""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

OLD = "('placed','preparing','out_for_delivery','delivered','cancelled')"
NEW = "('placed','accepted','preparing','out_for_delivery','delivered','cancelled')"


def states(values: str) -> None:
    for table in ("orders", "order_status_history"):
        name = op.f(f"ck_{table}_status")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, f"status IN {values}")


def upgrade() -> None:
    states(NEW)
    op.add_column("orders", sa.Column("status_changed_at", sa.DateTime(timezone=True)))
    op.add_column("orders", sa.Column("next_transition_at", sa.DateTime(timezone=True)))
    # The old checkout wrote sequence 1 in application code. Retain all existing
    # events and supply the current state for any legacy row without a journal.
    op.execute("""
        INSERT INTO order_status_history(order_id,sequence,status,created_at)
        SELECT id,1,status,created_at FROM orders o WHERE NOT EXISTS
            (SELECT 1 FROM order_status_history h WHERE h.order_id=o.id)
    """)
    op.execute("""
        UPDATE orders o SET status_changed_at=(
            SELECT created_at FROM order_status_history h
            WHERE h.order_id=o.id ORDER BY sequence DESC LIMIT 1
        )
    """)
    op.execute("""
        UPDATE orders SET next_transition_at=status_changed_at + CASE status
          WHEN 'placed' THEN interval '15 seconds'
          WHEN 'preparing' THEN interval '45 seconds'
          WHEN 'out_for_delivery' THEN interval '30 seconds' END
    """)
    op.alter_column("orders", "status_changed_at", nullable=False, server_default=sa.text("now()"))
    op.alter_column(
        "orders", "next_transition_at", server_default=sa.text("now() + interval '15 seconds'")
    )
    op.create_check_constraint(
        op.f("ck_orders_schedule"),
        "orders",
        """status_changed_at >= created_at AND (
            (status IN ('cancelled','delivered') AND next_transition_at IS NULL) OR
            (status NOT IN ('cancelled','delivered') AND next_transition_at IS NOT NULL
            AND next_transition_at > status_changed_at))""",
    )
    op.create_index(
        "ix_orders_due",
        "orders",
        ["next_transition_at", "id"],
        postgresql_where=sa.text("next_transition_at IS NOT NULL"),
    )
    op.execute("""
        CREATE FUNCTION journal_order_status() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
          IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'placed' OR NEW.status_changed_at <> NEW.created_at THEN
              RAISE EXCEPTION 'invalid initial order state' USING ERRCODE='23514';
            END IF;
          ELSIF NOT (
            (NEW.status = 'cancelled' AND OLD.status IN ('placed','accepted')
             AND NEW.status_changed_at >= OLD.status_changed_at
             AND NEW.status_changed_at < OLD.next_transition_at)
            OR
            (NEW.status_changed_at = OLD.next_transition_at AND
             (OLD.status, NEW.status) IN (('placed','accepted'),('accepted','preparing'),
                ('preparing','out_for_delivery'),('out_for_delivery','delivered')))
          ) THEN
            RAISE EXCEPTION 'invalid order transition' USING ERRCODE='23514';
          END IF;
          INSERT INTO order_status_history(order_id,sequence,status,created_at)
          SELECT NEW.id,COALESCE(MAX(sequence),0)+1,NEW.status,NEW.status_changed_at
            FROM order_status_history WHERE order_id=NEW.id;
          RETURN NEW;
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER order_journal AFTER INSERT OR UPDATE OF
        status,status_changed_at,next_transition_at ON orders
        FOR EACH ROW EXECUTE FUNCTION journal_order_status()
    """)
    op.execute("""
        CREATE FUNCTION reject_manual_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'order journal is append-only' USING ERRCODE='23514';
        END $$;
    """)
    op.execute("""
        CREATE TRIGGER order_history_immutable BEFORE INSERT OR UPDATE OR DELETE
        ON order_status_history FOR EACH ROW WHEN (pg_trigger_depth() = 0)
        EXECUTE FUNCTION reject_manual_history()
    """)


def downgrade() -> None:
    # The older schema cannot represent accepted events. Refuse a lossy downgrade.
    op.execute("""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM order_status_history WHERE status='accepted') THEN
            RAISE EXCEPTION 'cannot downgrade without losing accepted order history';
          END IF;
        END $$;
    """)
    op.execute("DROP TRIGGER order_history_immutable ON order_status_history")
    op.execute("DROP FUNCTION reject_manual_history()")
    op.execute("DROP TRIGGER order_journal ON orders")
    op.execute("DROP FUNCTION journal_order_status()")
    op.drop_index("ix_orders_due", table_name="orders")
    op.drop_constraint(op.f("ck_orders_schedule"), "orders", type_="check")
    op.drop_column("orders", "next_transition_at")
    op.drop_column("orders", "status_changed_at")
    states(OLD)
