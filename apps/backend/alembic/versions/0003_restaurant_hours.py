"""Share the venue clock between discovery and order insertion."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION twiggy_is_open(
            enabled boolean, opens time, closes time, tz text, instant timestamptz
        ) RETURNS boolean LANGUAGE sql STABLE STRICT AS $$
            SELECT enabled AND CASE
                WHEN opens < closes THEN local_t >= opens AND local_t < closes
                WHEN opens > closes THEN local_t >= opens OR local_t < closes
                ELSE false
            END
            FROM (SELECT (instant AT TIME ZONE tz)::time AS local_t) AS clock
        $$
    """)
    # Lock before reading the wall clock. A transaction may have started before closing.
    op.execute("""
        CREATE FUNCTION check_order_opening() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        DECLARE venue record;
        BEGIN
            SELECT r.is_open, r.opens_at, r.closes_at, c.timezone INTO STRICT venue
            FROM restaurants r JOIN cities c ON c.id = r.city_id
            WHERE r.id = NEW.restaurant_id FOR SHARE OF r, c;
            IF twiggy_is_open(venue.is_open, venue.opens_at, venue.closes_at,
                              venue.timezone, clock_timestamp()) IS NOT TRUE THEN
                RAISE EXCEPTION 'restaurant closed' USING ERRCODE = '23514',
                    CONSTRAINT = 'ck_orders_open_at_placement';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER order_check_opening BEFORE INSERT OR UPDATE OF restaurant_id ON orders
        FOR EACH ROW EXECUTE FUNCTION check_order_opening()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER order_check_opening ON orders")
    op.execute("DROP FUNCTION check_order_opening()")
    op.execute("DROP FUNCTION twiggy_is_open(boolean, time, time, text, timestamptz)")
