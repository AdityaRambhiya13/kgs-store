"""Baseline schema hardening migration (constraints, indexes, and money precision guide).

Revision ID: 0001_baseline_hardening
Revises:
Create Date: 2026-12-23

IMPORTANT: Take a full `pg_dump` backup and test on a staging branch BEFORE applying in production.
"""
from alembic import op

revision = "0001_baseline_hardening"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Performance & uniqueness indexes (idempotent)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_orders_phone_id ON orders (phone, id DESC)"
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_ref_unique
        ON orders (payment_ref)
        WHERE payment_ref IS NOT NULL AND payment_ref != ''
        """
    )
    op.execute(
        """
        ALTER TABLE orders ADD COLUMN IF NOT EXISTS idempotency_key TEXT
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_idempotency_unique
        ON orders (phone, idempotency_key)
        WHERE idempotency_key IS NOT NULL AND idempotency_key != ''
        """
    )

    # 2. Safe NOT VALID check constraints (validate after auditing historical rows)
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_products_price_nonneg') THEN
                ALTER TABLE products ADD CONSTRAINT chk_products_price_nonneg CHECK (price >= 0) NOT VALID;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_products_stock_nonneg') THEN
                ALTER TABLE products ADD CONSTRAINT chk_products_stock_nonneg CHECK (stock_qty IS NULL OR stock_qty >= 0) NOT VALID;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_orders_total_nonneg') THEN
                ALTER TABLE orders ADD CONSTRAINT chk_orders_total_nonneg CHECK (total >= 0) NOT VALID;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_orders_status_valid') THEN
                ALTER TABLE orders ADD CONSTRAINT chk_orders_status_valid
                    CHECK (status IN ('Processing', 'Ready for Pickup', 'Delivered', 'Cancelled')) NOT VALID;
            END IF;
        END $$;
        """
    )

    # 3. Money columns REAL -> NUMERIC(10, 2) (run during maintenance window after staging test)
    # Uncomment once verified against staging data:
    # op.execute("ALTER TABLE products ALTER COLUMN price TYPE NUMERIC(10, 2) USING ROUND(price::numeric, 2)")
    # op.execute("ALTER TABLE products ALTER COLUMN mrp TYPE NUMERIC(10, 2) USING ROUND(mrp::numeric, 2)")
    # op.execute("ALTER TABLE products ALTER COLUMN cost_price TYPE NUMERIC(10, 2) USING ROUND(cost_price::numeric, 2)")
    # op.execute("ALTER TABLE orders ALTER COLUMN total TYPE NUMERIC(10, 2) USING ROUND(total::numeric, 2)")


def downgrade() -> None:
    op.execute("ALTER TABLE orders DROP CONSTRAINT IF EXISTS chk_orders_status_valid")
    op.execute("ALTER TABLE orders DROP CONSTRAINT IF EXISTS chk_orders_total_nonneg")
    op.execute("ALTER TABLE products DROP CONSTRAINT IF EXISTS chk_products_stock_nonneg")
    op.execute("ALTER TABLE products DROP CONSTRAINT IF EXISTS chk_products_price_nonneg")
    op.execute("DROP INDEX IF EXISTS idx_orders_idempotency_unique")
    op.execute("DROP INDEX IF EXISTS idx_orders_payment_ref_unique")
    op.execute("DROP INDEX IF EXISTS idx_orders_phone_id")
