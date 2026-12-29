import psycopg2  # type: ignore
from psycopg2 import extras, pool  # type: ignore
import os
import json
import time
import html
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional
from dotenv import load_dotenv

IST = timezone(timedelta(hours=5, minutes=30))


def _ist_now() -> datetime:
    return datetime.now(IST)

env_path = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(env_path)

DATABASE_URL = os.getenv("DATABASE_URL")

# ── Product cache (thread-safe) ───────────────────────────
_cache_lock = threading.Lock()
_pool_lock = threading.Lock()
_products_cache = None
_products_cache_time = 0.0

def _invalidate_products_cache():
    global _products_cache, _products_cache_time
    with _cache_lock:
        _products_cache = None
        _products_cache_time = 0.0
    _trending_cache["products"] = None
    _trending_cache["timestamp"] = 0.0

def _update_cache_item(product_id, updates):
    """Update a single item in the in-memory cache to avoid full re-fetches."""
    with _cache_lock:
        if _products_cache is not None:
            for p in _products_cache:
                if p.get('id') == product_id:
                    p.update(updates)
                    break

_db_pool = None

def init_pool():
    global _db_pool
    with _pool_lock:
        if _db_pool is not None:
            return
        url = os.getenv("DATABASE_URL")
        if not url:
            raise ValueError("DATABASE_URL environment variable is not set")

        # Auto-switch to Supabase transaction bouncer port (6543) for serverless stability
        if "supabase.com" in url:
            url = re.sub(r"(@[^/?#]+):5432(?=[/?#]|$)", r"\1:6543", url)

        max_init_retries = 2
        for attempt in range(max_init_retries):
            try:
                print(f"Initializing Postgres Pool (Attempt {attempt+1})...")
                _db_pool = pool.ThreadedConnectionPool(
                    1, 10, url,
                    cursor_factory=extras.RealDictCursor,
                    connect_timeout=10,
                )
                print("Connection Pool Initialized.")
                break
            except Exception as e:
                print(f"Pool initialization failed: {e}")
                if attempt == max_init_retries - 1:
                    raise e
                time.sleep(1)

def get_connection():
    """Get a PostgreSQL connection with retry logic and safe health check."""
    if _db_pool is None:
        init_pool()
    assert _db_pool is not None

    max_retries = 3
    last_err = None
    for attempt in range(max_retries):
        conn = None
        try:
            conn = _db_pool.getconn()
            if conn and conn.closed != 0:
                try:
                    _db_pool.putconn(conn, close=True)
                except Exception:
                    pass
                conn = None
                conn = _db_pool.getconn()
                if conn and conn.closed != 0:
                    raise psycopg2.OperationalError("Replacement DB connection is closed")
            if conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
            return conn
        except Exception as e:
            last_err = e
            print(f"Connection attempt {attempt+1} failed (testing connection): {e}")
            if conn is not None:
                try:
                    _db_pool.putconn(conn, close=True)
                except Exception:
                    pass
            if attempt < max_retries - 1:
                time.sleep(0.5)

    raise last_err or Exception("Could not get connection from pool")

def release_connection(conn):
    if _db_pool is not None and conn is not None:
        try:
            is_closed = getattr(conn, "closed", 1) != 0
            if not is_closed:
                try:
                    conn.rollback()
                except Exception:
                    pass
            _db_pool.putconn(conn, close=is_closed)
        except Exception as e:
            print(f"Error releasing connection: {e}")

def close_pool():
    global _db_pool
    if _db_pool is not None:
        try:
            _db_pool.closeall()
            print("Connection Pool Closed.")
        except Exception as e:
            print(f"Error closing pool: {e}")
        finally:
            _db_pool = None

def init_db():
    """Create tables and run migrations in a single batch to minimize latency."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        
        # Combine all schema setup into one multi-statement block
        setup_sql = """
            -- Products table
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                price REAL NOT NULL,
                mrp REAL NOT NULL DEFAULT 0.0,
                description TEXT NOT NULL,
                image_url TEXT NOT NULL,
                category TEXT NOT NULL,
                sub_category TEXT NOT NULL DEFAULT '',
                base_name TEXT NOT NULL DEFAULT '',
                unit TEXT NOT NULL DEFAULT 'kg',
                is_visible BOOLEAN NOT NULL DEFAULT TRUE,
                in_stock BOOLEAN NOT NULL DEFAULT TRUE,
                is_newly_launched BOOLEAN NOT NULL DEFAULT FALSE,
                display_order INTEGER NOT NULL DEFAULT 0
            );

            -- Migrations for products
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='mrp') THEN
                    ALTER TABLE products ADD COLUMN mrp REAL NOT NULL DEFAULT 0.0;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='sub_category') THEN
                    ALTER TABLE products ADD COLUMN sub_category TEXT NOT NULL DEFAULT '';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='is_visible') THEN
                    ALTER TABLE products ADD COLUMN is_visible BOOLEAN NOT NULL DEFAULT TRUE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='in_stock') THEN
                    ALTER TABLE products ADD COLUMN in_stock BOOLEAN NOT NULL DEFAULT TRUE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='is_newly_launched') THEN
                    ALTER TABLE products ADD COLUMN is_newly_launched BOOLEAN NOT NULL DEFAULT FALSE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='display_order') THEN
                    ALTER TABLE products ADD COLUMN display_order INTEGER NOT NULL DEFAULT 0;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='stock_qty') THEN
                    ALTER TABLE products ADD COLUMN stock_qty INTEGER;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='low_stock_threshold') THEN
                    ALTER TABLE products ADD COLUMN low_stock_threshold INTEGER NOT NULL DEFAULT 5;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='products' AND column_name='cost_price') THEN
                    ALTER TABLE products ADD COLUMN cost_price REAL;
                END IF;
            END $$;

            -- Fix any 0.0 or null MRPs to match price
            UPDATE products SET mrp = price WHERE mrp = 0.0 OR mrp IS NULL;

            -- Orders table
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY,
                token TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL,
                items_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Processing',
                total REAL NOT NULL,
                timestamp TEXT NOT NULL,
                address TEXT,
                delivery_type TEXT NOT NULL DEFAULT 'pickup',
                delivery_time TEXT NOT NULL DEFAULT 'same_day',
                delivered_at TEXT,
                delivery_otp TEXT,
                payment_method TEXT NOT NULL DEFAULT 'cod',
                payment_status TEXT NOT NULL DEFAULT 'pending'
            );

            -- Migrations for orders payment columns
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='payment_method') THEN
                    ALTER TABLE orders ADD COLUMN payment_method TEXT NOT NULL DEFAULT 'cod';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='payment_status') THEN
                    ALTER TABLE orders ADD COLUMN payment_status TEXT NOT NULL DEFAULT 'pending';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='otp_attempts') THEN
                    ALTER TABLE orders ADD COLUMN otp_attempts INTEGER NOT NULL DEFAULT 0;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='payment_ref') THEN
                    ALTER TABLE orders ADD COLUMN payment_ref TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='substitution_pref') THEN
                    ALTER TABLE orders ADD COLUMN substitution_pref TEXT NOT NULL DEFAULT 'call_me';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='delivery_slot') THEN
                    ALTER TABLE orders ADD COLUMN delivery_slot TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='delivery_note') THEN
                    ALTER TABLE orders ADD COLUMN delivery_note TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='customer_gstin') THEN
                    ALTER TABLE orders ADD COLUMN customer_gstin TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='orders' AND column_name='idempotency_key') THEN
                    ALTER TABLE orders ADD COLUMN idempotency_key TEXT;
                END IF;
            END $$;

            -- Customers table
            CREATE TABLE IF NOT EXISTS customers (
                phone TEXT PRIMARY KEY,
                name TEXT,
                email TEXT,
                address TEXT,
                pin_hash TEXT,
                cancel_timestamps TEXT DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            -- Migrations for customer security questions
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='security_question') THEN
                    ALTER TABLE customers ADD COLUMN security_question TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='security_answer_hash') THEN
                    ALTER TABLE customers ADD COLUMN security_answer_hash TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='token_version') THEN
                    ALTER TABLE customers ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='email_verified') THEN
                    ALTER TABLE customers ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT FALSE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='phone_verified') THEN
                    ALTER TABLE customers ADD COLUMN phone_verified BOOLEAN NOT NULL DEFAULT FALSE;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='google_sub') THEN
                    ALTER TABLE customers ADD COLUMN google_sub TEXT;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='auth_provider') THEN
                    ALTER TABLE customers ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'pin';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='customers' AND column_name='whatsapp_opt_in') THEN
                    ALTER TABLE customers ADD COLUMN whatsapp_opt_in BOOLEAN NOT NULL DEFAULT TRUE;
                END IF;
            END $$;

            -- Verification codes (Email OTP, WhatsApp OTP, WhatsApp tap-to-verify)
            CREATE TABLE IF NOT EXISTS verification_codes (
                id SERIAL PRIMARY KEY,
                purpose TEXT NOT NULL,
                target TEXT NOT NULL,
                account_key TEXT,
                code_hash TEXT NOT NULL,
                link_token TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT NOT NULL,
                consumed_at TEXT,
                created_at TEXT NOT NULL
            );

            -- WhatsApp webhook deduplication & audit log
            CREATE TABLE IF NOT EXISTS whatsapp_webhook_dedup (
                message_id TEXT PRIMARY KEY,
                received_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS whatsapp_message_log (
                id SERIAL PRIMARY KEY,
                direction TEXT NOT NULL,
                phone TEXT,
                event_type TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT,
                created_at TEXT NOT NULL
            );

            -- Token counter
            CREATE TABLE IF NOT EXISTS counters (
                name TEXT PRIMARY KEY,
                value INTEGER NOT NULL DEFAULT 100
            );
            INSERT INTO counters (name, value) VALUES ('order_token', 100) ON CONFLICT DO NOTHING;

            -- Order token sequence (concurrency lock-free generation)
            CREATE SEQUENCE IF NOT EXISTS order_token_seq START WITH 101;
            
            -- Sync sequence with current max order token to prevent duplicates
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'orders') THEN
                    PERFORM setval('order_token_seq', COALESCE((SELECT MAX(NULLIF(regexp_replace(token, '\\D', '', 'g'), '')::integer) FROM orders), 100) + 1, false);
                END IF;
            END $$;

            -- Favorites
            CREATE TABLE IF NOT EXISTS customer_favorites (
                phone TEXT NOT NULL,
                product_id INTEGER NOT NULL,
                added_at TEXT NOT NULL,
                PRIMARY KEY (phone, product_id)
            );

            -- Sorting Index for fast product retrieval (per-category rank ordering)
            CREATE INDEX IF NOT EXISTS idx_products_sorting ON products (
                category,
                (CASE WHEN display_order > 0 THEN 0 ELSE 1 END),
                display_order,
                base_name,
                price
            );

            -- Official categories table
            CREATE TABLE IF NOT EXISTS official_categories (
                name TEXT PRIMARY KEY,
                emoji TEXT NOT NULL DEFAULT '📦',
                color TEXT NOT NULL DEFAULT '#64748b',
                display_order INTEGER NOT NULL DEFAULT 0
            );

            -- Store settings table
            CREATE TABLE IF NOT EXISTS store_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Jarvis Admin SuperBot action logs (for live undo & audit trail)
            CREATE TABLE IF NOT EXISTS jarvis_action_logs (
                id SERIAL PRIMARY KEY,
                command_text TEXT NOT NULL,
                language TEXT NOT NULL DEFAULT 'en',
                action_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                changes_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'applied',
                created_at TEXT NOT NULL,
                reverted_at TEXT
            );

            -- Unified Admin Audit Logs (manual edits, order status, payments, store status)
            CREATE TABLE IF NOT EXISTS admin_audit_logs (
                id SERIAL PRIMARY KEY,
                actor TEXT NOT NULL DEFAULT 'admin',
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                details_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            -- Order cancellation records
            CREATE TABLE IF NOT EXISTS order_cancellations (
                id SERIAL PRIMARY KEY,
                order_token TEXT NOT NULL,
                phone TEXT,
                reason TEXT,
                cancelled_by TEXT NOT NULL DEFAULT 'customer',
                created_at TEXT NOT NULL
            );

            -- Saved Monthly Grocery Baskets / Shopping Lists (P1)
            CREATE TABLE IF NOT EXISTS shopping_lists (
                id SERIAL PRIMARY KEY,
                phone TEXT NOT NULL REFERENCES customers(phone) ON DELETE CASCADE,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shopping_list_items (
                list_id INTEGER NOT NULL REFERENCES shopping_lists(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                quantity INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (list_id, product_id)
            );

            -- AI Store Analyst Memory & Durable Rules
            CREATE TABLE IF NOT EXISTS ai_conversations (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_messages (
                id SERIAL PRIMARY KEY,
                conversation_id INTEGER NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_trace_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_store_rules (
                id SERIAL PRIMARY KEY,
                rule_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            -- AI Admin-Approved Action Proposals (Human-in-the-Loop)
            CREATE TABLE IF NOT EXISTS ai_proposals (
                id SERIAL PRIMARY KEY,
                action_type TEXT NOT NULL,
                title TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                payload_json TEXT NOT NULL,
                preview_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                result_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                decided_at TEXT
            );

            -- AI Growth Experiments Tracker (Before/After Metrics + Paper Citations)
            CREATE TABLE IF NOT EXISTS ai_growth_experiments (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                hypothesis TEXT NOT NULL,
                metric_name TEXT NOT NULL,
                baseline_value TEXT NOT NULL DEFAULT '',
                target_value TEXT NOT NULL DEFAULT '',
                source_citation TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'planned',
                created_at TEXT NOT NULL
            );

            -- Performance indexes (Wave 4 / P1)
            CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders (phone);
            CREATE INDEX IF NOT EXISTS idx_orders_phone_id ON orders (phone, id DESC);
            CREATE INDEX IF NOT EXISTS idx_orders_status_payment ON orders (status, payment_status);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_ref_unique ON orders (payment_ref) WHERE payment_ref IS NOT NULL AND payment_ref != '';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_idempotency_unique ON orders (phone, idempotency_key) WHERE idempotency_key IS NOT NULL AND idempotency_key != '';
            CREATE INDEX IF NOT EXISTS idx_shopping_lists_phone ON shopping_lists (phone);
            CREATE INDEX IF NOT EXISTS idx_orders_timestamp ON orders (timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_customers_email ON customers (email);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_customers_google_sub_unique ON customers (google_sub) WHERE google_sub IS NOT NULL AND google_sub != '';
            CREATE INDEX IF NOT EXISTS idx_verification_codes_lookup ON verification_codes (purpose, target, consumed_at);
            CREATE INDEX IF NOT EXISTS idx_verification_codes_link ON verification_codes (link_token) WHERE link_token IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_jarvis_logs_status ON jarvis_action_logs (status, id DESC);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_created ON admin_audit_logs (id DESC);
            CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages (conversation_id, id);
            CREATE INDEX IF NOT EXISTS idx_ai_proposals_status ON ai_proposals (status, id DESC);
        """
        cursor.execute(setup_sql)

        # Seed store_settings if empty
        cursor.execute("SELECT COUNT(*) as count FROM store_settings WHERE key = 'is_shutdown'")
        row_settings = cursor.fetchone()
        if not row_settings or row_settings['count'] == 0:
            now_iso = datetime.now().isoformat()
            cursor.execute(
                """
                INSERT INTO store_settings (key, value, updated_at) VALUES 
                ('is_shutdown', 'false', %s),
                ('shutdown_title', %s, %s),
                ('shutdown_message', %s, %s)
                ON CONFLICT (key) DO NOTHING
                """,
                (
                    now_iso,
                    "Currently in Maintenance",
                    now_iso,
                    "Sorry for the inconvenience. We'll be back shortly!",
                    now_iso
                )
            )

        # Seed official_categories if empty
        cursor.execute("SELECT COUNT(*) as count FROM official_categories")
        row_cat = cursor.fetchone()
        cat_count = row_cat['count'] if row_cat else 0
        if cat_count == 0:
            print("Official categories table empty. Initializing categories...")
            default_cats = [
                ('Atta, Rice & Dal', '🌾', '#f59e0b', 1),
                ('Masala & Dry Fruits', '🌶️', '#ef4444', 2),
                ('Snacks & Munchies', '🍿', '#8b5cf6', 3),
                ('Sweet Tooth', '🍭', '#ec4899', 4),
                ('Cleaning Essentials', '🧼', '#06b6d4', 5),
                ('Instant & Frozen Food', '🍜', '#f97316', 6),
                ('Dairy & Bread', '🥛', '#3b82f6', 7),
                ('Personal Care', '💄', '#d946ef', 8),
                ('Cold Drinks & Juices', '🥤', '#22c55e', 9),
                ('Wellness', '💊', '#14b8a6', 10),
                ('Tea, Coffee & Health Drinks', '☕', '#92400e', 11),
                ('Home & Lifestyle', '🏠', '#0ea5e9', 12),
                ('Pooja Needs', '🪔', '#eab308', 13),
                ('Miscellaneous', '📦', '#64748b', 14)
            ]
            cursor.executemany(
                "INSERT INTO official_categories (name, emoji, color, display_order) VALUES (%s, %s, %s, %s)",
                default_cats
            )
        
        # Check product count for conditional seeding
        cursor.execute("SELECT COUNT(*) as count FROM products")
        row = cursor.fetchone()
        count = row['count'] if row else 0
        
        force_reseed = os.getenv("RESEED_DB", "false").lower() == "true"
        
        if count == 0 or force_reseed:
            if force_reseed:
                print("RESEED_DB=true detected. Forcing reseed...")
            else:
                print("Database empty. Initializing products...")
                
            cursor.execute("TRUNCATE TABLE products RESTART IDENTITY CASCADE")
            _seed_products(cursor)
        else:
            print(f"Products already exist ({count} items). Skipping seeding.")

        conn.commit()
    except Exception as e:
        print(f"Database initialization failed: {e}")
        if conn: conn.rollback()
    finally:
        if conn: release_connection(conn)
        _invalidate_products_cache()

def _seed_products(cursor):
    """Seed products from the ultimate Zepto CSV and store.db SQLite."""
    import csv
    import os
    import sqlite3

    # Root directory of the project (one level above 'app' folder)
    root_dir = os.path.dirname(os.path.dirname(__file__))
    csv_file_path = os.path.join(root_dir, "ULTIMATE_ZEPTO_CATALOG.csv")
    sqlite_db_path = os.path.join(os.path.dirname(__file__), "store.db")

    PLACEHOLDER = "data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg=="

    CATEGORY_IMAGES = {
        "Atta, Rice & Dal":         PLACEHOLDER,
        "Masala & Dry Fruits":      PLACEHOLDER,
        "Snacks & Munchies":        PLACEHOLDER,
        "Sweet Tooth":              PLACEHOLDER,
        "Cleaning Essentials":      PLACEHOLDER,
        "Instant & Frozen Food":    PLACEHOLDER,
        "Dairy & Bread":           PLACEHOLDER,
        "Personal Care":            PLACEHOLDER,
        "Cold Drinks & Juices":     PLACEHOLDER,
        "Wellness":                 PLACEHOLDER,
        "Tea, Coffee & Health Drinks": PLACEHOLDER,
        "Paan Corner":              PLACEHOLDER,
        "Pantry Staples":           PLACEHOLDER,
        "Baby Care":                PLACEHOLDER,
        "Home & Lifestyle":         PLACEHOLDER,
        "Pooja Needs":              PLACEHOLDER,
        "Rice":                     PLACEHOLDER,
        "Wheat":                    PLACEHOLDER,
        "Jowari":                   PLACEHOLDER,
        "Bajri":                    PLACEHOLDER,
        "Default":                  PLACEHOLDER
    }

    def get_image(category):
        return CATEGORY_IMAGES.get(category, CATEGORY_IMAGES["Default"])

    # Blocked categories — exclude irrelevant
    BLOCKED_CATEGORIES = {'Pet Supplies', 'Books & Media', 'Stationery', 'Packaging & Carry Bags'}

    final_products = []  # (name, price, mrp, description, image_url, category, sub_category, base_name, unit)

    # 1. Load from ULTIMATE_ZEPTO_CATALOG.csv
    if os.path.exists(csv_file_path):
        try:
            with open(csv_file_path, mode='r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    category = (row.get('Category') or 'Pantry Staples').strip()
                    if category in BLOCKED_CATEGORIES:
                        continue

                    sub_category = (row.get('Sub_Category') or '').strip()
                    name = (row.get('name') or '').strip()
                    standardized = (row.get('Standardized_Name') or name).strip()
                    base_name = standardized if standardized else name
                    
                    # Try to extract weight/size from product name first (e.g., "Good Day Pista Badam 45G" -> "45G")
                    # to prevent bugs where different priced variants get the same weight due to faulty CSV Size_Weight fields.
                    name_weight_match = re.search(
                        r'(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|gms|gram|grams|ml|l|ltr|ltrs|litre|litres|pc|pcs|piece|pieces)\b',
                        name,
                        re.IGNORECASE
                    )
                    if name_weight_match:
                        size_weight = name_weight_match.group(0).strip()
                    else:
                        size_weight = (row.get('Size_Weight') or '').strip()

                    try:
                        mrp = float(row.get('mrp') or 0)
                        price = mrp # Default selling price to MRP
                    except (ValueError, TypeError):
                        mrp = 0.0
                        price = 0.0

                    if price <= 0 or not name:
                        continue

                    # Derive unit from Size_Weight using regex for robustness
                    # Handles values like: 100g, 200G, 1kg, 500ml, 1L, 250Gm, pc, etc.
                    sw_stripped = size_weight.strip()
                    sw_lower = sw_stripped.lower()
                    _unit_match = re.match(
                        r'^(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|gms|gram|grams|ml|l|ltr|ltrs|litre|litres|pc|pcs|piece|pieces)$',
                        sw_lower
                    )
                    if _unit_match:
                        qty, utype = _unit_match.group(1), _unit_match.group(2)
                        # Normalise unit labels
                        if utype in ('kg', 'kgs'):
                            unit = f'{qty}kg'
                        elif utype in ('g', 'gm', 'gms', 'gram', 'grams'):
                            unit = f'{qty}g'
                        elif utype in ('l', 'ltr', 'ltrs', 'litre', 'litres'):
                            unit = f'{qty}L'
                        elif utype == 'ml':
                            unit = f'{qty}ml'
                        else:  # pc / pcs / piece / pieces
                            unit = f'{qty} pcs' if qty != '1' else 'pc'
                    elif sw_lower in ('pc', 'pcs', 'piece', 'pieces'):
                        unit = 'pc'
                    elif sw_stripped and sw_lower not in ('nan', ''):
                        unit = sw_stripped  # raw fallback (e.g. "Assorted")
                    else:
                        unit = 'pcs'

                    description = f"₹{int(price)}/{unit} — {sub_category}" if sub_category else f"₹{int(price)}/{unit}"
                    img_url = get_image(category)

                    final_products.append((name, price, mrp, description, img_url, category, sub_category, base_name, unit))

            print(f"Loaded {len(final_products)} products from ULTIMATE_ZEPTO_CATALOG.csv.")
        except Exception as e:
            print(f"Error during CSV parsing: {e}")
    else:
        print(f"CSV not found at {csv_file_path}.")

    # 2. Load from store.db (SQLite) — local grains/staples
    if os.path.exists(sqlite_db_path):
        try:
            sqlite_conn = sqlite3.connect(sqlite_db_path)
            sqlite_cursor = sqlite_conn.cursor()
            sqlite_cursor.execute("SELECT name, price, description, image_url, category, base_name FROM products")
            sqlite_rows = sqlite_cursor.fetchall()
            sqlite_conn.close()
            for row in sqlite_rows:
                name, price, description, image_url, category, base_name = row
                # Map old simple categories into the new Zepto style
                mapped_category = "Atta, Rice & Dal"
                sub_category = category  # e.g. "Rice", "Wheat"
                img_url = get_image(category) or image_url
                unit = "kg"
                mrp = price
                final_products.append((name, price, mrp, description, img_url, mapped_category, sub_category, base_name or name, unit))
            print(f"Loaded {len(sqlite_rows)} products from store.db.")
        except Exception as e:
            print(f"Error during SQLite parsing: {e}")
    else:
        print(f"store.db not found at {sqlite_db_path}.")

    # 3. Insert all into PostgreSQL
    if final_products:
        try:
            cursor.executemany(
                "INSERT INTO products (name, price, mrp, description, image_url, category, sub_category, base_name, unit, is_visible, in_stock, is_newly_launched, display_order) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, TRUE, TRUE, FALSE, 0)",
                final_products,
            )
            print(f"Successfully seeded {len(final_products)} products into database.")
        except Exception as e:
            print(f"Error during PostgreSQL insertion: {e}")
    else:
        print("No products found to seed.")

def get_all_products():
    """Fetch all products (thread-safe 5-min in-memory cache returning copies)."""
    global _products_cache, _products_cache_time
    now = time.time()
    with _cache_lock:
        if _products_cache is not None and (now - _products_cache_time) < 300:
            return [dict(p) for p in _products_cache]
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM products
            ORDER BY
                category,
                CASE WHEN display_order > 0 THEN 0 ELSE 1 END,
                display_order ASC,
                base_name,
                price
        """)
        rows = [dict(row) for row in cursor.fetchall()]
        with _cache_lock:
            _products_cache = rows
            _products_cache_time = now
        return [dict(p) for p in rows]
    finally:
        release_connection(conn)

# ── Customer OTP auth ─────────────────────────────────────

def get_customer(phone: str):
    """Fetch customer record by phone (supports +91, 0, and 10-digit formats)."""
    if not phone:
        return None
    conn = get_connection()
    try:
        cursor = conn.cursor()
        digits = "".join(filter(str.isdigit, phone))
        if not str(phone).startswith("email_") and len(digits) >= 10:
            last10 = digits[-10:]
            cursor.execute(
                "SELECT * FROM customers WHERE phone = %s OR phone = %s OR phone = %s OR phone LIKE %s",
                (phone, f"+91{last10}", last10, f"%{last10}")
            )
        else:
            cursor.execute("SELECT * FROM customers WHERE phone = %s", (phone,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)

def get_customer_by_email(email: str):
    """Fetch customer record by email."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM customers WHERE email = %s", (email,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)

def create_or_update_customer(phone: str, name: "Optional[str]" = None, email: "Optional[str]" = None, address: "Optional[str]" = None, pin_hash: "Optional[str]" = None, security_question: "Optional[str]" = None, security_answer_hash: "Optional[str]" = None, bump_token_version: bool = False):
    """Insert or update customer details."""
    existing = get_customer(phone)
    conn = get_connection()
    try:
        if existing:
            # Update existing
            if name or email or address or pin_hash or security_question or security_answer_hash or bump_token_version:
                query = "UPDATE customers SET "
                params = []
                if name:
                    query += "name = %s, "
                    params.append(name)
                if email:
                    query += "email = %s, "
                    params.append(email)
                if address:
                    query += "address = %s, "
                    params.append(address)
                if pin_hash:
                    query += "pin_hash = %s, "
                    params.append(pin_hash)
                if security_question:
                    query += "security_question = %s, "
                    params.append(security_question)
                if security_answer_hash:
                    query += "security_answer_hash = %s, "
                    params.append(security_answer_hash)
                if bump_token_version:
                    query += "token_version = COALESCE(token_version, 0) + 1, "
                
                query = query.rstrip(', ')
                query += " WHERE phone = %s"
                params.append(existing['phone'])
                cursor = conn.cursor()
                cursor.execute(query, tuple(params))
        else:
            # Insert new
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO customers (phone, name, email, address, pin_hash, cancel_timestamps, created_at, security_question, security_answer_hash) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (phone, name, email, address, pin_hash, "[]", datetime.now().strftime("%Y-%m-%d %H:%M:%S"), security_question, security_answer_hash)
            )
        conn.commit()
    finally:
        release_connection(conn)

def update_customer_cancels(phone: str, cancel_timestamps_json: str):
    """Update a customer's cancel timestamps JSON string."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE customers SET cancel_timestamps = %s WHERE phone = %s", (cancel_timestamps_json, phone))
        conn.commit()
    finally:
        release_connection(conn)

def get_all_customers():
    """Fetch all signed-up customers (including verification and WhatsApp opt-in flags)."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT phone, name, email, address, created_at,
                   email_verified, phone_verified, whatsapp_opt_in, auth_provider
            FROM customers
            ORDER BY created_at DESC
            """
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        release_connection(conn)

# ── Orders ────────────────────────────────────────────────

def create_order(phone: str, items: list, total: float, delivery_type: str = "pickup", delivery_time: str = "same_day", address: "Optional[str]" = None, payment_method: str = "cod", substitution_pref: str = "call_me", delivery_slot: "Optional[str]" = None, delivery_note: "Optional[str]" = None, customer_gstin: "Optional[str]" = None, idempotency_key: "Optional[str]" = None) -> tuple:
    """Create a new order atomically with stock_qty validation/decrement and optional idempotency."""
    conn = get_connection()
    try:
        cursor = conn.cursor()

        # Idempotency guard: return existing order if same (phone, idempotency_key)
        clean_idem = idempotency_key.strip()[:120] if idempotency_key and idempotency_key.strip() else None
        if clean_idem:
            cursor.execute(
                "SELECT token, delivery_otp, total, status FROM orders WHERE phone = %s AND idempotency_key = %s",
                (phone, clean_idem),
            )
            existing = cursor.fetchone()
            if existing:
                return existing["token"], existing["delivery_otp"]

        # Atomic inventory check & decrement (prevents overselling under concurrency)
        stock_changed = False
        for item in sorted(items, key=lambda x: int(x["product_id"])):
            pid = int(item["product_id"])
            qty = int(item["quantity"])
            cursor.execute(
                "SELECT name, is_visible, in_stock, stock_qty FROM products WHERE id = %s FOR UPDATE",
                (pid,),
            )
            prod = cursor.fetchone()
            if not prod or not prod.get("is_visible", True):
                raise ValueError(f"Product '{item.get('name', pid)}' is no longer available.")
            if not prod.get("in_stock", True):
                raise ValueError(f"Product '{prod['name']}' is out of stock.")
            sq = prod.get("stock_qty")
            if sq is not None:
                if int(sq) < qty:
                    raise ValueError(f"Only {int(sq)} left in stock for '{prod['name']}'.")
                new_qty = int(sq) - qty
                cursor.execute(
                    "UPDATE products SET stock_qty = %s, in_stock = %s WHERE id = %s",
                    (new_qty, new_qty > 0, pid),
                )
                stock_changed = True

        # Lock-free sequence generation
        cursor.execute("SELECT nextval('order_token_seq') AS value")
        token_num = cursor.fetchone()['value']
        token = str(token_num)

        timestamp = _ist_now().strftime("%Y-%m-%d %H:%M:%S")
        items_json = json.dumps(items)

        payment_status = "pending" if payment_method == "upi" else "cod"

        import secrets
        delivery_otp = None
        if delivery_type == "delivery" and payment_method == "cod":
            delivery_otp = str(secrets.randbelow(9000) + 1000)

        safe_sub = substitution_pref if substitution_pref in ("call_me", "best_match", "refund") else "call_me"
        safe_gstin = customer_gstin.strip().upper() if customer_gstin and customer_gstin.strip() else None

        cursor.execute(
            "INSERT INTO orders (token, phone, items_json, status, total, timestamp, delivery_type, delivery_time, address, delivery_otp, payment_method, payment_status, substitution_pref, delivery_slot, delivery_note, customer_gstin, idempotency_key) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (token, phone, items_json, "Processing", total, timestamp, delivery_type, delivery_time, address, delivery_otp, payment_method, payment_status, safe_sub, delivery_slot, delivery_note, safe_gstin, clean_idem),
        )

        conn.commit()
        if stock_changed:
            _invalidate_products_cache()
        return token, delivery_otp
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        release_connection(conn)


def restore_order_stock(token: str) -> bool:
    """Atomically restore stock_qty for items in a cancelled order."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT items_json FROM orders WHERE token = %s AND status = 'Cancelled'", (token,))
        row = cursor.fetchone()
        if not row:
            return False
        items = json.loads(row["items_json"] or "[]")
        changed = False
        for item in sorted(items, key=lambda x: int(x.get("product_id") or 0)):
            pid = item.get("product_id")
            qty = int(item.get("quantity") or 0)
            if not pid or qty <= 0:
                continue
            cursor.execute("SELECT stock_qty FROM products WHERE id = %s FOR UPDATE", (int(pid),))
            prod = cursor.fetchone()
            if prod and prod.get("stock_qty") is not None:
                new_qty = int(prod["stock_qty"]) + qty
                cursor.execute(
                    "UPDATE products SET stock_qty = %s, in_stock = TRUE WHERE id = %s",
                    (new_qty, int(pid)),
                )
                changed = True
        conn.commit()
        if changed:
            _invalidate_products_cache()
        return changed
    except Exception as e:
        print(f"Error restoring stock for {token}: {e}")
        if conn:
            conn.rollback()
        return False
    finally:
        release_connection(conn)


def increment_otp_attempts(token: str) -> int:
    """Atomically increment otp_attempts on an order and return the new count."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET otp_attempts = COALESCE(otp_attempts, 0) + 1 WHERE token = %s RETURNING otp_attempts",
            (token,),
        )
        row = cursor.fetchone()
        conn.commit()
        return int(row["otp_attempts"]) if row else 0
    except Exception:
        if conn:
            conn.rollback()
        return 0
    finally:
        release_connection(conn)


def update_order_payment_ref(token: str, payment_ref: str) -> str:
    """Store customer-submitted UPI UTR/reference number.
    Returns 'ok', 'duplicate', 'locked', or 'error'."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET payment_ref = %s WHERE token = %s AND payment_method = 'upi' AND payment_status = 'pending' AND status NOT IN ('Cancelled', 'Delivered')",
            (payment_ref.strip().upper(), token),
        )
        updated = cursor.rowcount > 0
        conn.commit()
        return "ok" if updated else "locked"
    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        return "duplicate"
    except Exception as e:
        print(f"Error updating payment_ref for {token}: {e}")
        if conn:
            conn.rollback()
        return "error"
    finally:
        release_connection(conn)

def confirm_payment_and_generate_otp(order_token: str) -> tuple:
    """Admin action: mark payment as received, generate secure delivery OTP.
    Returns (success: bool, plain_otp: Optional[str])."""
    import secrets
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT delivery_type, payment_method, payment_status, status FROM orders WHERE token = %s FOR UPDATE",
            (order_token,),
        )
        row = cursor.fetchone()
        if not row:
            return False, None
        if row['status'] != 'Processing' or row['payment_status'] == 'paid' or row['payment_method'] != 'upi':
            return False, None

        plain_otp = None
        if row['delivery_type'] == 'delivery':
            plain_otp = str(secrets.randbelow(9000) + 1000)

        cursor.execute(
            "UPDATE orders SET payment_status = 'paid', delivery_otp = %s, status = 'Ready for Pickup' WHERE token = %s AND status = 'Processing'",
            (plain_otp, order_token),
        )
        if cursor.rowcount == 0:
            conn.rollback()
            return False, None
        conn.commit()
        return True, plain_otp
    except Exception as e:
        print(f"Error confirming payment for {order_token}: {e}")
        if conn:
            conn.rollback()
        return False, None
    finally:
        release_connection(conn)

def get_all_orders():
    """Fetch all orders (newest first) with customer names."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        query = '''
            SELECT o.*, c.name as customer_name 
            FROM orders o 
            LEFT JOIN customers c ON o.phone = c.phone 
            ORDER BY o.id DESC
        '''
        cursor.execute(query)
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        release_connection(conn)

def get_order_by_token(token: str):
    """Fetch a single order by token with customer name."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        query = '''
            SELECT o.*, c.name as customer_name 
            FROM orders o 
            LEFT JOIN customers c ON o.phone = c.phone 
            WHERE o.token = %s
        '''
        cursor.execute(query, (token,))
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        release_connection(conn)

def get_orders_by_phone(phone: str):
    """Fetch all orders for a customer by phone (newest first)."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM orders WHERE phone = %s ORDER BY id DESC", (phone,)
        )
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        release_connection(conn)

def update_order_status(token: str, status: str, expected_status: "Optional[str]" = None) -> bool:
    """Update order status with optional optimistic concurrency check. Returns True if updated."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        if expected_status is not None:
            cursor.execute(
                "UPDATE orders SET status = %s WHERE token = %s AND status = %s",
                (status, token, expected_status),
            )
        else:
            cursor.execute("UPDATE orders SET status = %s WHERE token = %s", (status, token))
        updated = cursor.rowcount > 0
        conn.commit()
        return updated
    finally:
        release_connection(conn)

def reject_order_payment(token: str) -> bool:
    """Explicitly mark a payment as rejected/unverified."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET payment_status = 'rejected' WHERE token = %s AND payment_method = 'upi' AND payment_status != 'paid' AND status NOT IN ('Cancelled', 'Delivered')",
            (token,)
        )
        updated = cursor.rowcount > 0
        conn.commit()
        return updated
    finally:
        release_connection(conn)

def mark_delivered(token: str, expected_status: "Optional[str]" = None) -> bool:
    """Mark an order as Delivered with timestamp."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        delivered_at = _ist_now().strftime("%Y-%m-%d %H:%M:%S")
        if expected_status is not None:
            cursor.execute(
                "UPDATE orders SET status = 'Delivered', delivered_at = %s WHERE token = %s AND status = %s",
                (delivered_at, token, expected_status),
            )
        else:
            cursor.execute(
                "UPDATE orders SET status = 'Delivered', delivered_at = %s WHERE token = %s",
                (delivered_at, token),
            )
        updated = cursor.rowcount > 0
        conn.commit()
        return updated
    finally:
        release_connection(conn)

# ── Admin Product Management ─────────────────────────────

def clean_html_entities(text: str) -> str:
    if not text:
        return ""
    prev = ""
    curr = str(text)
    while curr != prev:
        prev = curr
        curr = html.unescape(prev)
    return curr.strip()

def add_product(name: str, price: float, mrp: float, description: str, image_url: str, category: str, sub_category: str = "", base_name: str = "", unit: str = "kg", is_visible: bool = True, in_stock: bool = True, is_newly_launched: bool = False, display_order: int = 0) -> Optional[int]:
    """Add a new product to the database."""
    category = clean_html_entities(category)
    sub_category = clean_html_entities(sub_category)
    if mrp is None or mrp <= 0.0:
        mrp = price
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO products (name, price, mrp, description, image_url, category, sub_category, base_name, unit, is_visible, in_stock, is_newly_launched, display_order) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (name, price, mrp, description, image_url, category, sub_category, base_name, unit, bool(is_visible), bool(in_stock), bool(is_newly_launched), int(display_order or 0))
        )
        product_id = cursor.fetchone()['id']
        conn.commit()
        _invalidate_products_cache()
        return product_id
    except Exception as e:
        print(f"Error adding product: {e}")
        return None
    finally:
        release_connection(conn)

_ALLOWED_PRODUCT_FIELDS = {
    "name", "price", "mrp", "description", "image_url", "category",
    "sub_category", "base_name", "unit", "is_visible", "in_stock",
    "is_newly_launched", "display_order",
    "stock_qty", "low_stock_threshold", "cost_price",
}

def update_product(product_id: int, updates: dict) -> bool:
    """Update an existing product."""
    if not updates:
        return False

    updates = {k: v for k, v in updates.items() if k in _ALLOWED_PRODUCT_FIELDS}
    if not updates:
        return False
    
    # Ensure MRP is not updated to 0.0 or <= 0
    if 'mrp' in updates and (updates['mrp'] is None or updates['mrp'] <= 0.0):
        if 'price' in updates:
            updates['mrp'] = updates['price']
        else:
            updates.pop('mrp', None)
            
    # Clean HTML entities if category or sub_category are updated
    if 'category' in updates and updates['category']:
        updates['category'] = clean_html_entities(updates['category'])
    if 'sub_category' in updates and updates['sub_category']:
        updates['sub_category'] = clean_html_entities(updates['sub_category'])

    conn = get_connection()
    try:
        cursor = conn.cursor()
        set_clauses = [f"{key} = %s" for key in updates.keys()]
        params = list(updates.values()) + [product_id]
        query = f"UPDATE products SET {', '.join(set_clauses)} WHERE id = %s"
        
        cursor.execute(query, tuple(params))
        updated = cursor.rowcount > 0
        conn.commit()
        # Instead of clearing everything, just update the one item and invalidate to re-sort
        _update_cache_item(product_id, updates)
        _invalidate_products_cache()
    except Exception as e:
        print(f"Error updating product {product_id}: {e}")
        updated = False
    finally:
        release_connection(conn)
    return updated

def delete_product(product_id: int) -> bool:
    """Delete a product by ID."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM products WHERE id = %s", (product_id,))
        deleted = cursor.rowcount > 0
        conn.commit()
        _invalidate_products_cache()
    except Exception as e:
        print(f"Error deleting product {product_id}: {e}")
        deleted = False
    finally:
        release_connection(conn)
    return deleted

def bulk_reorder_products(ordered_ids: list, clear_ids: list = None) -> bool:
    """Set display_order of specified product IDs sequentially.

    ADDITIVE behaviour: only the products in ordered_ids are touched.
    Products NOT in ordered_ids keep whatever display_order they already have.
    This means you can sort Category A, save, then sort Category B and save —
    both sets of ranks survive independently.

    Args:
        ordered_ids: Products to rank in order (position 1, 2, 3...). Also zeroed first.
        clear_ids:   Optional extra IDs to zero out WITHOUT re-ranking (used by Clear All).
    """
    conn = get_connection()
    try:
        # Cast to integers defensively to prevent type mismatches
        ordered_ids = [int(x) for x in ordered_ids if x is not None]
        if clear_ids:
            clear_ids = [int(x) for x in clear_ids if x is not None]

        cursor = conn.cursor()

        # Zero out any IDs explicitly requested to be cleared (Clear All Rankings action)
        if clear_ids:
            cursor.execute(
                "UPDATE products SET display_order = 0 WHERE id = ANY(%s)",
                (clear_ids,)
            )

        if ordered_ids:
            # 1. Reset display_order ONLY for products in this batch so that
            #    any product the admin decided to unpin gets cleared, while
            #    products from other categories keep their existing ranks.
            cursor.execute(
                "UPDATE products SET display_order = 0 WHERE id = ANY(%s)",
                (ordered_ids,)
            )

            # 2. Re-apply sequential ranks (1 = top) for the ordered list using a fast bulk update
            update_values = [(pid, index + 1) for index, pid in enumerate(ordered_ids)]
            extras.execute_values(
                cursor,
                """
                UPDATE products AS p 
                SET display_order = u.display_order::integer
                FROM (VALUES %s) AS u(id, display_order)
                WHERE p.id = u.id::integer
                """,
                update_values
            )

        conn.commit()
        _invalidate_products_cache()
        return True
    except Exception as e:
        print(f"Error in bulk reordering products: {e}")
        if conn: conn.rollback()
        return False
    finally:
        release_connection(conn)

# ── Favorites ────────────────────────────────────────────

def get_favorites(phone: str) -> list:
    """Return list of product_ids favorited by the customer."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT product_id FROM customer_favorites WHERE phone = %s ORDER BY added_at DESC",
            (phone,)
        )
        rows = cursor.fetchall()
        return [row['product_id'] for row in rows]
    finally:
        release_connection(conn)

def add_favorite(phone: str, product_id: int) -> bool:
    """Add a product to favorites. Returns True if newly added, False if already existed."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO customer_favorites (phone, product_id, added_at) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (phone, product_id, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        )
        added = cursor.rowcount > 0
        conn.commit()
        return added
    finally:
        release_connection(conn)

def remove_favorite(phone: str, product_id: int) -> bool:
    """Remove a product from favorites. Returns True if removed."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM customer_favorites WHERE phone = %s AND product_id = %s",
            (phone, product_id)
        )
        removed = cursor.rowcount > 0
        conn.commit()
        return removed
    finally:
        release_connection(conn)

def get_category_preferences(phone: str) -> dict:
    """Compute category weights from order history and favorites.
    Returns {category_name: weight} sorted by weight descending.
    """
    all_products = {p['id']: p for p in get_all_products()}
    favorite_ids = get_favorites(phone)
    
    conn = get_connection()
    try:
        cursor = conn.cursor()
        weights = {}

        # Weight from order history (1 pt per item ordered in that category)
        cursor.execute(
            "SELECT items_json FROM orders WHERE phone = %s AND status != 'Cancelled' ORDER BY id DESC LIMIT 20",
            (phone,)
        )
        orders = cursor.fetchall()
        for order in orders:
            try:
                items = json.loads(order['items_json'])
                for item in items:
                    pid = item.get('product_id')
                    if pid and pid in all_products:
                        cat = all_products[pid].get('category', '')
                        weights[cat] = weights.get(cat, 0) + item.get('quantity', 1)
            except Exception:
                pass

        # Weight from favorites (2 pts per favorited product — stronger signal)
        for fid in favorite_ids:
            if fid in all_products:
                cat = all_products[fid].get('category', '')
                weights[cat] = weights.get(cat, 0) + 2

        return dict(sorted(weights.items(), key=lambda x: x[1], reverse=True))
    finally:
        release_connection(conn)

_trending_cache = {
    "products": None,
    "timestamp": 0.0
}
TRENDING_CACHE_TTL = 3600  # 1 hour cache TTL

def get_trending_products(limit: int = 12) -> list:
    """Return most-ordered products for trending/guest recommendations with high-performance caching."""
    current_time = time.time()
    if _trending_cache["products"] is not None and (current_time - _trending_cache["timestamp"] < TRENDING_CACHE_TTL):
        return _trending_cache["products"][:limit]

    all_products = {p['id']: p for p in get_all_products()}
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # Get top product_ids by order frequency across all orders
        cursor.execute("""
            SELECT items_json FROM orders 
            WHERE status != 'Cancelled' 
            ORDER BY id DESC LIMIT 200
        """)
        rows = cursor.fetchall()
        pid_counts = {}
        for row in rows:
            try:
                items = json.loads(row['items_json'])
                for item in items:
                    pid = item.get('product_id')
                    if pid:
                        pid_counts[pid] = pid_counts.get(pid, 0) + item.get('quantity', 1)
            except Exception:
                pass

        # Sort by frequency (visible & in-stock only)
        sorted_pids = sorted(pid_counts.keys(), key=lambda x: pid_counts[x], reverse=True)
        result = [
            all_products[pid] for pid in sorted_pids
            if pid in all_products and all_products[pid].get('is_visible', True) and all_products[pid].get('in_stock', True)
        ]

        # If no order history, pick a diverse curated set from different categories
        if not result:
            seen_cats = set()
            for p in get_all_products():
                if not p.get('is_visible', True) or not p.get('in_stock', True):
                    continue
                cat = p.get('category', '')
                if cat not in seen_cats:
                    result.append(p)
                    seen_cats.add(cat)
                if len(result) >= limit * 2:
                    break

        _trending_cache["products"] = result
        _trending_cache["timestamp"] = current_time
        return result[:limit]
    finally:
        release_connection(conn)

def get_personalized_recommendations(phone: str, limit: int = 12) -> list:
    """Return personalized recommendations for a logged-in user."""
    prefs = get_category_preferences(phone)
    all_products = get_all_products()
    favorite_ids = set(get_favorites(phone))

    if not prefs:
        # No history: fall back to trending
        return get_trending_products(limit)

    result = []
    seen_ids = set()
    top_cats = list(prefs.keys())[:5]  # Top 5 preferred categories

    # Pick products from preferred categories (visible & in-stock only)
    for cat in top_cats:
        cat_products = [
            p for p in all_products
            if p.get('category') == cat and p['id'] not in seen_ids
            and p.get('is_visible', True) and p.get('in_stock', True)
        ]
        # Mix: some favorited, mostly new picks
        picks = cat_products[:3]
        for p in picks:
            result.append(p)
            seen_ids.add(p['id'])
        if len(result) >= limit:
            break

    # Fill remaining slots with trending if needed
    if len(result) < limit:
        trending = get_trending_products(limit * 2)
        for p in trending:
            if p['id'] not in seen_ids:
                result.append(p)
                seen_ids.add(p['id'])
            if len(result) >= limit:
                break

    return result[:limit]

_orders_fbt_cache = {
    "orders": None,
    "timestamp": 0.0
}
ORDERS_FBT_CACHE_TTL = 3600

def get_frequently_bought_together(product_ids: list, limit: int = 4) -> list:
    """Analyze co-occurrence in orders of given product_ids to find highly associated cross-sell items."""
    if not product_ids:
        return []
    
    product_ids_set = set(int(pid) for pid in product_ids)
    all_products = {p['id']: p for p in get_all_products()}
    
    current_time = time.time()
    if _orders_fbt_cache["orders"] is not None and (current_time - _orders_fbt_cache["timestamp"] < ORDERS_FBT_CACHE_TTL):
        orders = _orders_fbt_cache["orders"]
    else:
        conn = None
        try:
            conn = get_connection()
            cursor = conn.cursor()
            # Fetch last 500 orders to construct high-quality associations
            cursor.execute("SELECT items_json FROM orders WHERE status != 'Cancelled' ORDER BY id DESC LIMIT 500")
            orders = cursor.fetchall()
            _orders_fbt_cache["orders"] = orders
            _orders_fbt_cache["timestamp"] = current_time
        except Exception:
            orders = []
        finally:
            if conn is not None:
                release_connection(conn)

    co_occurrences = {}
    for order in orders:
        try:
            items = json.loads(order['items_json'])
            order_pids = set(int(item.get('product_id')) for item in items if item.get('product_id'))
            
            # Check if this order contains any of the input product_ids
            if order_pids.intersection(product_ids_set):
                # Count other items in this order
                for other_pid in order_pids:
                    if other_pid not in product_ids_set and other_pid in all_products:
                        co_occurrences[other_pid] = co_occurrences.get(other_pid, 0) + 1
        except Exception:
            pass

    sorted_pids = sorted(co_occurrences.keys(), key=lambda x: co_occurrences[x], reverse=True)
    
    # Return matched products
    result = [all_products[pid] for pid in sorted_pids if all_products[pid].get('is_visible') and all_products[pid].get('in_stock')]
    
    # If not enough, pad with trending
    if len(result) < limit:
        trending = get_trending_products(limit * 2)
        for p in trending:
            if p['id'] not in product_ids_set and p['id'] not in co_occurrences:
                result.append(p)
            if len(result) >= limit:
                break
                
    return result[:limit]

def get_smart_reorder_reminders(phone: str, limit: int = 6) -> list:
    """Analyze client order history to calculate product repurchase intervals and identify replenishment items."""
    all_products = {p['id']: p for p in get_all_products()}
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # Fetch up to 50 historical orders for this client
        cursor.execute(
            "SELECT items_json, timestamp FROM orders WHERE phone = %s AND status != 'Cancelled' ORDER BY id DESC LIMIT 50",
            (phone,)
        )
        orders = cursor.fetchall()
        if not orders:
            return []

        # Map product_id to purchase timestamps
        product_purchase_dates = {}
        for order in orders:
            try:
                items = json.loads(order['items_json'])
                ts_str = order['timestamp']
                try:
                    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    if dt.tzinfo is not None:
                        dt = dt.replace(tzinfo=None)
                except ValueError:
                    dt = datetime.strptime(ts_str[:19], "%Y-%m-%d %H:%M:%S")
                
                for item in items:
                    pid = item.get('product_id')
                    if pid and pid in all_products:
                        if pid not in product_purchase_dates:
                            product_purchase_dates[pid] = []
                        product_purchase_dates[pid].append(dt)
            except Exception:
                pass

        now = datetime.now()
        reorder_candidates = []

        for pid, dates in product_purchase_dates.items():
            if len(dates) < 1:
                continue
            
            # Sort chronologically
            dates.sort()
            last_purchase = dates[-1]
            days_since_last_purchase = (now - last_purchase).days

            # Calculate average interval if bought multiple times
            if len(dates) >= 2:
                intervals = []
                for i in range(len(dates) - 1):
                    intervals.append((dates[i+1] - dates[i]).days)
                avg_interval = max(3, sum(intervals) / len(intervals))
            else:
                # Default grocery replenishment cycle (14 days)
                avg_interval = 14.0

            # If within replenishment window: (interval - 3 days) to (interval + 14 days)
            if avg_interval - 3 <= days_since_last_purchase <= avg_interval + 14:
                # Calculate urgency score
                urgency = days_since_last_purchase / avg_interval
                reorder_candidates.append((pid, urgency))

        # Sort by highest urgency score
        reorder_candidates.sort(key=lambda x: x[1], reverse=True)
        
        result = [all_products[pid] for pid, _ in reorder_candidates if all_products[pid].get('is_visible') and all_products[pid].get('in_stock')]
        return result[:limit]
    except Exception as e:
        print(f"Error computing reorders: {e}")
        return []
    finally:
        release_connection(conn)

def get_similar_products(product_id: int, limit: int = 6) -> list:
    """Find products in the same category/sub-category with high keyword/n-gram title similarity."""
    all_products = get_all_products()
    ref_product = None
    for p in all_products:
        if p['id'] == product_id:
            ref_product = p
            break
            
    if not ref_product:
        return []

    ref_name = (ref_product.get('base_name') or ref_product.get('name') or "").lower()
    ref_words = set(re.findall(r'\w+', ref_name))
    
    # Filter products in the same category, excluding the product itself
    candidates = [
        p for p in all_products 
        if p.get('category') == ref_product.get('category') 
        and p['id'] != product_id 
        and p.get('is_visible') 
        and p.get('in_stock')
    ]

    scored_candidates = []
    for p in candidates:
        name = (p.get('base_name') or p.get('name') or "").lower()
        words = set(re.findall(r'\w+', name))
        
        # Calculate Jaccard similarity coefficient: Intersection / Union
        intersection = ref_words.intersection(words)
        union = ref_words.union(words)
        similarity = len(intersection) / len(union) if union else 0.0
        
        # Boost similarity score if subcategory matches
        if p.get('sub_category') and p.get('sub_category') == ref_product.get('sub_category'):
            similarity += 0.25
            
        scored_candidates.append((p, similarity))

    # Sort by similarity descending
    scored_candidates.sort(key=lambda x: x[1], reverse=True)
    
    # Return similar products
    return [p for p, _ in scored_candidates][:limit]

# ── Official Categories Helper Functions ───────────────────

def get_official_categories() -> list:
    """Fetch all official categories from database."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name, emoji, color, display_order FROM official_categories ORDER BY display_order ASC, name ASC")
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        release_connection(conn)

def make_category_official(name: str, emoji: str = '📦', color: str = '#64748b') -> bool:
    """Add a category to official_categories."""
    name = clean_html_entities(name)
    emoji = clean_html_entities(emoji)
    color = clean_html_entities(color)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # Find next display_order
        cursor.execute("SELECT COALESCE(MAX(display_order), 0) as max_ord FROM official_categories")
        row = cursor.fetchone()
        next_order = (row['max_ord'] if row else 0) + 1
        
        cursor.execute(
            "INSERT INTO official_categories (name, emoji, color, display_order) VALUES (%s, %s, %s, %s) ON CONFLICT (name) DO NOTHING",
            (name, emoji, color, next_order)
        )
        success = cursor.rowcount > 0
        conn.commit()
        return success
    except Exception as e:
        print(f"Error making category official: {e}")
        if conn: conn.rollback()
        return False
    finally:
        release_connection(conn)

def rename_category(old_name: str, new_name: str) -> bool:
    """Rename a category in official_categories table and update all products in products table."""
    old_name = clean_html_entities(old_name)
    new_name = clean_html_entities(new_name)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        # 1. Update official_categories
        cursor.execute(
            "UPDATE official_categories SET name = %s WHERE name = %s",
            (new_name, old_name)
        )
        cat_rows = cursor.rowcount
        # 2. Update products
        cursor.execute(
            "UPDATE products SET category = %s WHERE category = %s",
            (new_name, old_name)
        )
        prod_rows = cursor.rowcount
        conn.commit()
        _invalidate_products_cache()
        return (cat_rows + prod_rows) > 0
    except Exception as e:
        print(f"Error renaming category: {e}")
        if conn: conn.rollback()
        return False
    finally:
        release_connection(conn)


# ── Store Status & Maintenance Settings ──────────────────────
_store_status_cache = None
_store_status_cache_time = 0

DEFAULT_SHUTDOWN_TITLE = "Currently in Maintenance"
DEFAULT_SHUTDOWN_MESSAGE = "Sorry for the inconvenience. We'll be back shortly!"

def get_store_status() -> dict:
    global _store_status_cache, _store_status_cache_time
    now = time.time()
    if _store_status_cache is not None and (now - _store_status_cache_time < 15):
        return _store_status_cache

    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT key, value, updated_at FROM store_settings WHERE key IN ('is_shutdown', 'shutdown_title', 'shutdown_message')")
        rows = cursor.fetchall()
        settings = {row['key']: row['value'] for row in rows} if rows else {}
        updated_at = max([row['updated_at'] for row in rows], default=datetime.now().isoformat()) if rows else datetime.now().isoformat()

        status = {
            "is_shutdown": settings.get("is_shutdown", "false").lower() == "true",
            "title": settings.get("shutdown_title") or DEFAULT_SHUTDOWN_TITLE,
            "message": settings.get("shutdown_message") or DEFAULT_SHUTDOWN_MESSAGE,
            "updated_at": updated_at
        }
        _store_status_cache = status
        _store_status_cache_time = now
        return status
    except Exception as e:
        print(f"Error fetching store status: {e}")
        return {
            "is_shutdown": False,
            "title": DEFAULT_SHUTDOWN_TITLE,
            "message": DEFAULT_SHUTDOWN_MESSAGE,
            "updated_at": datetime.now().isoformat()
        }
    finally:
        if conn:
            release_connection(conn)

def update_store_status(is_shutdown: bool, title: Optional[str] = None, message: Optional[str] = None) -> dict:
    global _store_status_cache, _store_status_cache_time
    conn = get_connection()
    now_iso = datetime.now().isoformat()
    try:
        cursor = conn.cursor()
        # Upsert is_shutdown
        cursor.execute(
            """
            INSERT INTO store_settings (key, value, updated_at)
            VALUES ('is_shutdown', %s, %s)
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
            """,
            (str(is_shutdown).lower(), now_iso)
        )
        if title is not None and title.strip():
            cursor.execute(
                """
                INSERT INTO store_settings (key, value, updated_at)
                VALUES ('shutdown_title', %s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                (title.strip(), now_iso)
            )
        if message is not None and message.strip():
            cursor.execute(
                """
                INSERT INTO store_settings (key, value, updated_at)
                VALUES ('shutdown_message', %s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                (message.strip(), now_iso)
            )
        conn.commit()
        # Invalidate cache and read updated values on the SAME connection (avoids 2-conn pool deadlock!)
        _store_status_cache = None
        _store_status_cache_time = 0
        cursor.execute("SELECT key, value, updated_at FROM store_settings WHERE key IN ('is_shutdown', 'shutdown_title', 'shutdown_message')")
        rows = cursor.fetchall()
        settings = {row['key']: row['value'] for row in rows} if rows else {}
        updated_at = max([row['updated_at'] for row in rows], default=now_iso) if rows else now_iso
        status = {
            "is_shutdown": settings.get("is_shutdown", "false").lower() == "true",
            "title": settings.get("shutdown_title") or DEFAULT_SHUTDOWN_TITLE,
            "message": settings.get("shutdown_message") or DEFAULT_SHUTDOWN_MESSAGE,
            "updated_at": updated_at
        }
        _store_status_cache = status
        _store_status_cache_time = time.time()
        return status
    except Exception as e:
        print(f"Error updating store status: {e}")
        if conn:
            conn.rollback()
        raise e
    finally:
        release_connection(conn)


# ── Jarvis SuperBot Batch Operations & Audit Log ─────────────

_ALLOWED_JARVIS_FIELDS = {"price", "mrp", "in_stock", "is_visible", "is_newly_launched", "name", "unit", "category", "stock_qty"}


def apply_jarvis_batch(command_text: str, language: str, action_type: str, summary: str, changes: list) -> Optional[dict]:
    """Atomically apply a batch of product changes and record them in jarvis_action_logs for 1-click/voice Undo.

    Each item in `changes` must be a dict:
        {
            "product_id": int,
            "product_name": str,
            "unit": str,
            "before": {field: old_val, ...},
            "after": {field: new_val, ...}
        }
    """
    if not changes:
        return None
    conn = get_connection()
    now_iso = datetime.now().isoformat()
    try:
        cursor = conn.cursor()
        applied_changes = []
        for ch in changes:
            pid = int(ch["product_id"])
            after = {k: v for k, v in ch.get("after", {}).items() if k in _ALLOWED_JARVIS_FIELDS}
            if not after:
                continue
            # Fetch real current values server-side so undo cannot be poisoned by client-supplied `before`
            cols = ", ".join(after.keys())
            cursor.execute(f"SELECT name, unit, {cols} FROM products WHERE id = %s FOR UPDATE", (pid,))
            existing_row = cursor.fetchone()
            if not existing_row:
                continue
            real_before = {k: existing_row[k] for k in after.keys()}
            set_clauses = []
            params = []
            for k, v in after.items():
                set_clauses.append(f"{k} = %s")
                params.append(v)
            params.append(pid)
            cursor.execute(
                f"UPDATE products SET {', '.join(set_clauses)} WHERE id = %s",
                tuple(params)
            )
            if cursor.rowcount > 0:
                applied_changes.append({
                    "product_id": pid,
                    "product_name": existing_row.get("name") or ch.get("product_name", ""),
                    "unit": existing_row.get("unit") or ch.get("unit", ""),
                    "before": real_before,
                    "after": after,
                })

        if not applied_changes:
            conn.rollback()
            return None

        cursor.execute(
            """
            INSERT INTO jarvis_action_logs
                (command_text, language, action_type, summary, changes_json, status, created_at)
            VALUES (%s, %s, %s, %s, %s, 'applied', %s)
            RETURNING id, command_text, language, action_type, summary, changes_json, status, created_at, reverted_at
            """,
            (command_text, language, action_type, summary, json.dumps(applied_changes), now_iso)
        )
        row = dict(cursor.fetchone())
        row["changes"] = applied_changes
        conn.commit()
        _invalidate_products_cache()
        return row
    except Exception as e:
        print(f"Error applying Jarvis batch: {e}")
        if conn:
            conn.rollback()
        return None
    finally:
        release_connection(conn)


def undo_jarvis_log(log_id: Optional[int] = None) -> Optional[dict]:
    """Revert a specific Jarvis batch log (or the latest 'applied' batch if log_id is None) atomically."""
    conn = get_connection()
    now_iso = datetime.now().isoformat()
    try:
        cursor = conn.cursor()
        if log_id is not None:
            cursor.execute(
                "SELECT * FROM jarvis_action_logs WHERE id = %s AND status = 'applied' FOR UPDATE",
                (int(log_id),)
            )
        else:
            cursor.execute(
                "SELECT * FROM jarvis_action_logs WHERE status = 'applied' ORDER BY id DESC LIMIT 1 FOR UPDATE"
            )
        log = cursor.fetchone()
        if not log:
            return None

        log_dict = dict(log)
        changes = json.loads(log_dict["changes_json"])
        reverted_ids = []
        for ch in changes:
            pid = int(ch["product_id"])
            before = {k: v for k, v in ch.get("before", {}).items() if k in _ALLOWED_JARVIS_FIELDS}
            if not before:
                continue
            set_clauses = []
            params = []
            for k, v in before.items():
                set_clauses.append(f"{k} = %s")
                params.append(v)
            params.append(pid)
            cursor.execute(
                f"UPDATE products SET {', '.join(set_clauses)} WHERE id = %s",
                tuple(params)
            )
            if cursor.rowcount > 0:
                reverted_ids.append(pid)

        cursor.execute(
            "UPDATE jarvis_action_logs SET status = 'reverted', reverted_at = %s WHERE id = %s",
            (now_iso, log_dict["id"])
        )
        conn.commit()
        _invalidate_products_cache()
        log_dict["status"] = "reverted"
        log_dict["reverted_at"] = now_iso
        log_dict["changes"] = changes
        log_dict["reverted_product_ids"] = reverted_ids
        return log_dict
    except Exception as e:
        print(f"Error undoing Jarvis log {log_id}: {e}")
        if conn:
            conn.rollback()
        return None
    finally:
        release_connection(conn)


def get_jarvis_logs(limit: int = 25) -> list:
    """Fetch recent Jarvis action logs."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        safe_limit = max(1, min(int(limit or 25), 100))
        cursor.execute(
            "SELECT * FROM jarvis_action_logs ORDER BY id DESC LIMIT %s",
            (safe_limit,)
        )
        rows = cursor.fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                d["changes"] = json.loads(d.get("changes_json") or "[]")
            except Exception:
                d["changes"] = []
            result.append(d)
        return result
    except Exception as e:
        print(f"Error fetching Jarvis logs: {e}")
        return []
    finally:
        release_connection(conn)


# ── Unified Admin Audit Logs & Analytics Helpers (Wave 4) ────

def log_admin_audit(action: str, entity_type: str, entity_id: "Optional[str]" = None, details: "Optional[dict]" = None, actor: str = "admin"):
    """Best-effort insert into admin_audit_logs."""
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO admin_audit_logs (actor, action, entity_type, entity_id, details_json, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (actor, action, entity_type, str(entity_id) if entity_id is not None else None, json.dumps(details or {}), datetime.now().isoformat())
        )
        conn.commit()
    except Exception as e:
        print(f"Warning: failed to log admin audit ({action}): {e}")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        release_connection(conn)


def get_admin_audit_logs(limit: int = 50) -> list:
    """Fetch recent admin audit log entries."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM admin_audit_logs ORDER BY id DESC LIMIT %s", (max(1, min(int(limit), 200)),))
        rows = cursor.fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["details"] = json.loads(d.get("details_json") or "{}")
            except Exception:
                d["details"] = {}
            out.append(d)
        return out
    except Exception as e:
        print(f"Error fetching admin audit logs: {e}")
        return []
    finally:
        release_connection(conn)


def compute_analytics_summary(orders: list, products: list, days: int = 30) -> dict:
    """Pure, testable analytics aggregation (IST-aware) excluding cancelled & rejected/unverified UPI orders."""
    from datetime import timedelta, timezone
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    cutoff_date = (now_ist - timedelta(days=max(1, days) - 1)).date()
    today_str = now_ist.date().isoformat()

    total_orders = 0
    valid_orders = 0
    cancelled_orders = 0
    pending_upi_orders = 0
    rejected_upi_orders = 0
    total_revenue = 0.0
    today_revenue = 0.0
    today_orders = 0
    cod_revenue = 0.0
    upi_revenue = 0.0
    cod_count = 0
    upi_count = 0

    daily_map = {}
    sku_map = {}
    customer_order_counts = {}

    for o in orders:
        ts_raw = str(o.get("timestamp") or "")
        date_str = ts_raw[:10] if len(ts_raw) >= 10 else ""
        try:
            o_date = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else None
        except ValueError:
            o_date = None

        if o_date and o_date < cutoff_date:
            continue

        total_orders += 1
        status = str(o.get("status") or "")
        pay_method = str(o.get("payment_method") or "cod").lower()
        pay_status = str(o.get("payment_status") or "pending").lower()
        amount = float(o.get("total") or 0.0)
        phone = str(o.get("phone") or "").strip()

        if status == "Cancelled":
            cancelled_orders += 1
            continue
        if pay_method == "upi" and pay_status == "rejected":
            rejected_upi_orders += 1
            continue
        if pay_method == "upi" and pay_status != "paid":
            pending_upi_orders += 1
            continue

        valid_orders += 1
        total_revenue += amount
        if date_str == today_str:
            today_revenue += amount
            today_orders += 1

        if pay_method == "upi":
            upi_revenue += amount
            upi_count += 1
        else:
            cod_revenue += amount
            cod_count += 1

        if phone:
            customer_order_counts[phone] = customer_order_counts.get(phone, 0) + 1

        if date_str:
            bucket = daily_map.setdefault(date_str, {"date": date_str, "revenue": 0.0, "orders": 0})
            bucket["revenue"] = round(bucket["revenue"] + amount, 2)
            bucket["orders"] += 1

        raw_items = o.get("items_json")
        if isinstance(raw_items, list):
            items = raw_items
        else:
            try:
                items = json.loads(raw_items or "[]")
            except Exception:
                items = []
        for it in items:
            name = str(it.get("name") or "Unknown").strip()
            qty = int(it.get("quantity") or 0)
            rev = float(it.get("subtotal") or (float(it.get("price") or 0.0) * qty))
            s = sku_map.setdefault(name, {"name": name, "units": 0, "revenue": 0.0})
            s["units"] += qty
            s["revenue"] = round(s["revenue"] + rev, 2)

    repeat_customers = sum(1 for c in customer_order_counts.values() if c >= 2)
    unique_customers = len(customer_order_counts)
    aov = round(total_revenue / valid_orders, 2) if valid_orders > 0 else 0.0
    out_of_stock_count = sum(1 for p in products if p.get("in_stock") is False)
    hidden_count = sum(1 for p in products if p.get("is_visible") is False)
    low_stock_count = sum(
        1 for p in products
        if p.get("stock_qty") is not None
        and int(p.get("stock_qty") or 0) <= int(p.get("low_stock_threshold") if p.get("low_stock_threshold") is not None else 5)
    )

    top_skus = sorted(sku_map.values(), key=lambda x: x["revenue"], reverse=True)[:10]
    daily_trend = sorted(daily_map.values(), key=lambda x: x["date"])

    return {
        "period_days": days,
        "total_orders": total_orders,
        "valid_orders": valid_orders,
        "cancelled_orders": cancelled_orders,
        "pending_upi_orders": pending_upi_orders,
        "rejected_upi_orders": rejected_upi_orders,
        "total_revenue": round(total_revenue, 2),
        "today_revenue": round(today_revenue, 2),
        "today_orders": today_orders,
        "aov": aov,
        "payment_split": {
            "cod": {"count": cod_count, "revenue": round(cod_revenue, 2)},
            "upi": {"count": upi_count, "revenue": round(upi_revenue, 2)},
        },
        "customers": {
            "unique": unique_customers,
            "repeat": repeat_customers,
        },
        "catalog": {
            "total_products": len(products),
            "out_of_stock": out_of_stock_count,
            "low_stock": low_stock_count,
            "hidden": hidden_count,
        },
        "daily_trend": daily_trend,
        "top_skus": top_skus,
    }


def get_analytics_summary(days: int = 30) -> dict:
    """Load orders & products and compute real IST-aware analytics."""
    orders = get_all_orders()
    products = get_all_products()
    return compute_analytics_summary(orders, products, days=days)


# ── Saved Monthly Grocery Baskets / Shopping Lists (P1) ──────

def get_shopping_lists(phone: str) -> list:
    """Return all saved shopping lists for a customer with hydrated live product info."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, name, created_at, updated_at FROM shopping_lists WHERE phone = %s ORDER BY id DESC",
            (phone,),
        )
        lists = [dict(r) for r in cursor.fetchall()]
        if not lists:
            return []
        list_ids = [l["id"] for l in lists]
        cursor.execute(
            """
            SELECT sli.list_id, sli.product_id, sli.quantity,
                   p.name, p.base_name, p.unit, p.price, p.mrp, p.image_url, p.in_stock, p.is_visible, p.category
            FROM shopping_list_items sli
            JOIN products p ON p.id = sli.product_id
            WHERE sli.list_id = ANY(%s)
            ORDER BY p.name ASC
            """,
            (list_ids,),
        )
        items_by_list = {}
        for row in cursor.fetchall():
            d = dict(row)
            lid = d.pop("list_id")
            items_by_list.setdefault(lid, []).append(d)
        for l in lists:
            l["items"] = items_by_list.get(l["id"], [])
        return lists
    finally:
        release_connection(conn)


def create_shopping_list(phone: str, name: str, items: list) -> dict:
    """Create a saved shopping list and attach validated items."""
    conn = get_connection()
    now_iso = datetime.now().isoformat()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO shopping_lists (phone, name, created_at, updated_at) VALUES (%s, %s, %s, %s) RETURNING id",
            (phone, name.strip(), now_iso, now_iso),
        )
        list_id = cursor.fetchone()["id"]
        if items:
            merged = {}
            for it in items:
                pid = int(it["product_id"])
                merged[pid] = min(100, max(1, merged.get(pid, 0) + int(it.get("quantity", 1))))
            cursor.executemany(
                """
                INSERT INTO shopping_list_items (list_id, product_id, quantity)
                SELECT %s, id, %s FROM products WHERE id = %s
                ON CONFLICT (list_id, product_id) DO UPDATE SET quantity = EXCLUDED.quantity
                """,
                [(list_id, qty, pid) for pid, qty in merged.items()],
            )
        conn.commit()
        return {"id": list_id, "name": name.strip(), "created_at": now_iso, "updated_at": now_iso}
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        release_connection(conn)


def update_shopping_list(phone: str, list_id: int, name: "Optional[str]" = None, items: "Optional[list]" = None) -> bool:
    """Rename and/or replace items in a customer's shopping list."""
    conn = get_connection()
    now_iso = datetime.now().isoformat()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM shopping_lists WHERE id = %s AND phone = %s", (list_id, phone))
        if not cursor.fetchone():
            return False
        if name is not None:
            cursor.execute(
                "UPDATE shopping_lists SET name = %s, updated_at = %s WHERE id = %s AND phone = %s",
                (name.strip(), now_iso, list_id, phone),
            )
        else:
            cursor.execute("UPDATE shopping_lists SET updated_at = %s WHERE id = %s", (now_iso, list_id))
        if items is not None:
            cursor.execute("DELETE FROM shopping_list_items WHERE list_id = %s", (list_id,))
            if items:
                merged = {}
                for it in items:
                    pid = int(it["product_id"])
                    merged[pid] = min(100, max(1, merged.get(pid, 0) + int(it.get("quantity", 1))))
                cursor.executemany(
                    """
                    INSERT INTO shopping_list_items (list_id, product_id, quantity)
                    SELECT %s, id, %s FROM products WHERE id = %s
                    ON CONFLICT (list_id, product_id) DO UPDATE SET quantity = EXCLUDED.quantity
                    """,
                    [(list_id, qty, pid) for pid, qty in merged.items()],
                )
        conn.commit()
        return True
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        release_connection(conn)


def delete_shopping_list(phone: str, list_id: int) -> bool:
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM shopping_lists WHERE id = %s AND phone = %s", (list_id, phone))
        deleted = cursor.rowcount > 0
        conn.commit()
        return deleted
    finally:
        release_connection(conn)
