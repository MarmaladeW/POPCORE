"""
db.py — database helpers shared across all blueprints.
"""
import sqlite3
import os
from flask import g

BASE_DIR       = os.path.dirname(os.path.abspath(__file__))
DB_PATH        = os.environ.get('POPCORE_DB_PATH', os.path.join(BASE_DIR, 'popcore.db'))
STATIC_DIR     = os.environ.get('POPCORE_STATIC_DIR', os.path.join(BASE_DIR, 'static'))
HIDDEN_IMG_DIR = os.environ.get('POPCORE_HIDDEN_IMG_DIR', os.path.join(BASE_DIR, 'uploads', 'hidden_imgs'))


def esc_csv(v):
    """Escape a value for CSV output (RFC 4180)."""
    s = str(v) if v is not None else ''
    if isinstance(v, str) and s.lstrip(' \t\r').startswith(('=', '+', '-', '@')):
        s = "'" + s
    if ',' in s or '"' in s or '\n' in s:
        s = '"' + s.replace('"', '""') + '"'
    return s


# How long a request waits for another connection's write lock before "database is locked".
# Writes are short, so 15 s rides out a slow import or a Litestream checkpoint and still
# fails well inside nginx's 60 s proxy timeout and gunicorn's 120 s worker timeout.
SQLITE_BUSY_TIMEOUT = 15.0


def get_db():
    if 'db' not in g:
        con = sqlite3.connect(DB_PATH, timeout=SQLITE_BUSY_TIMEOUT)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA foreign_keys = ON')
        g.db = con
    return g.db


def close_db(error):
    db = g.pop('db', None)
    if db is not None:
        try:
            db.close()
        except Exception:
            pass


def _ensure_stock_row(cur, product_id, store_id=1):
    """Insert a stock row for (product, store) if it doesn't exist yet."""
    cur.execute('''
        INSERT OR IGNORE INTO stock (product_id, store_id, upstairs_qty, instore_qty, claw_qty)
        VALUES (?, ?, 0, 0, 0)
    ''', (product_id, store_id))


# ---------------------------------------------------------------------------
# Registered migrations (run once, guarded by _migrations table)
# ---------------------------------------------------------------------------

def _migration_create_stores_table(con, cur):
    con.commit()
    con.isolation_level = None
    try:
        cur.execute('BEGIN')
        cur.execute('''
            CREATE TABLE stores (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                code      TEXT NOT NULL UNIQUE,
                name      TEXT NOT NULL,
                address   TEXT DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1
            )
        ''')
        cur.execute("INSERT INTO stores (code, name, address) VALUES ('DT', 'Downtown Toronto', '')")
        cur.execute("INSERT INTO stores (code, name, address) VALUES ('MK', 'Markham', '')")
        cur.execute("INSERT INTO stores (code, name, address) VALUES ('MT', 'Midtown', '')")
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_stores_table')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        con.isolation_level = ''


def _migration_create_employee_stores_table(con, cur):
    con.commit()
    con.isolation_level = None
    try:
        cur.execute('BEGIN')
        cur.execute('''
            CREATE TABLE employee_stores (
                employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
                store_id    INTEGER NOT NULL REFERENCES stores(id)    ON DELETE CASCADE,
                PRIMARY KEY (employee_id, store_id)
            )
        ''')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_employee_stores_table')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        con.isolation_level = ''


def _migration_migrate_stock_to_per_store(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS stock_new')
        cur.execute('''
            CREATE TABLE stock_new (
                product_id   INTEGER NOT NULL REFERENCES products(id),
                store_id     INTEGER NOT NULL REFERENCES stores(id),
                upstairs_qty INTEGER NOT NULL DEFAULT 0,
                instore_qty  INTEGER NOT NULL DEFAULT 0,
                claw_qty     INTEGER NOT NULL DEFAULT 0,
                last_updated TEXT,
                notes        TEXT DEFAULT '',
                PRIMARY KEY (product_id, store_id)
            )
        ''')
        cur.execute('''
            INSERT INTO stock_new
                (product_id, store_id, upstairs_qty, instore_qty, claw_qty, last_updated, notes)
            SELECT s.product_id,
                   (SELECT st.id FROM stores st WHERE st.code = 'DT'),
                   s.upstairs_qty, s.instore_qty, s.claw_qty, s.last_updated, s.notes
            FROM stock s
        ''')
        cur.execute('DROP TABLE stock')
        cur.execute('ALTER TABLE stock_new RENAME TO stock')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('migrate_stock_to_per_store')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_inventory_checks(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS inventory_checks_new')
        cur.execute('''
            CREATE TABLE inventory_checks_new (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                date            TEXT    NOT NULL,
                product_id      INTEGER NOT NULL REFERENCES products(id),
                theoretical_qty INTEGER NOT NULL,
                actual_qty      INTEGER NOT NULL,
                discrepancy     INTEGER NOT NULL,
                base_check_date TEXT    NOT NULL,
                created_by      INTEGER,
                created_at      TEXT    DEFAULT (datetime('now')),
                store_id        INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id),
                UNIQUE(date, product_id, store_id)
            )
        ''')
        cur.execute('''
            INSERT INTO inventory_checks_new
                (id, date, product_id, theoretical_qty, actual_qty, discrepancy,
                 base_check_date, created_by, created_at, store_id)
            SELECT id, date, product_id, theoretical_qty, actual_qty, discrepancy,
                   base_check_date, created_by, created_at, 1
            FROM inventory_checks
        ''')
        cur.execute('DROP TABLE inventory_checks')
        cur.execute('ALTER TABLE inventory_checks_new RENAME TO inventory_checks')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_inventory_checks')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_restock_sessions(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS restock_sessions_new')
        cur.execute('''
            CREATE TABLE restock_sessions_new (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                date         TEXT    NOT NULL,
                status       TEXT    NOT NULL DEFAULT 'pending',
                created_at   TEXT    DEFAULT (datetime('now')),
                submitted_at TEXT,
                completed_at TEXT,
                store_id     INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id)
            )
        ''')
        cur.execute('''
            INSERT INTO restock_sessions_new
                (id, date, status, created_at, submitted_at, completed_at, store_id)
            SELECT id, date, status, created_at, submitted_at, completed_at, 1
            FROM restock_sessions
        ''')
        cur.execute('DROP TABLE restock_sessions')
        cur.execute('ALTER TABLE restock_sessions_new RENAME TO restock_sessions')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_restock_sessions')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_stock_transactions(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS stock_transactions_new')
        cur.execute('''
            CREATE TABLE stock_transactions_new (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL REFERENCES products(id),
                txn_type   TEXT    NOT NULL,
                qty        INTEGER NOT NULL,
                location   TEXT,
                date       TEXT    NOT NULL,
                notes      TEXT    DEFAULT '',
                created_at TEXT    DEFAULT (datetime('now')),
                store_id   INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id)
            )
        ''')
        cur.execute('''
            INSERT INTO stock_transactions_new
                (id, product_id, txn_type, qty, location, date, notes, created_at, store_id)
            SELECT id, product_id, txn_type, qty, location, date, notes, created_at, 1
            FROM stock_transactions
        ''')
        cur.execute('DROP TABLE stock_transactions')
        cur.execute('ALTER TABLE stock_transactions_new RENAME TO stock_transactions')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_stock_transactions')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_shifts(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS shifts_new')
        cur.execute('''
            CREATE TABLE shifts_new (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
                date        TEXT    NOT NULL,
                start_time  TEXT    NOT NULL,
                end_time    TEXT    NOT NULL,
                assigned_by TEXT    NOT NULL,
                notes       TEXT    DEFAULT '',
                created_at  TEXT    DEFAULT (datetime('now')),
                updated_at  TEXT    DEFAULT (datetime('now')),
                store_id    INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id),
                UNIQUE(employee_id, date)
            )
        ''')
        cur.execute('''
            INSERT INTO shifts_new
                (id, employee_id, date, start_time, end_time, assigned_by,
                 notes, created_at, updated_at, store_id)
            SELECT id, employee_id, date, start_time, end_time, assigned_by,
                   notes, created_at, updated_at, 1
            FROM shifts
        ''')
        cur.execute('DROP TABLE shifts')
        cur.execute('ALTER TABLE shifts_new RENAME TO shifts')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_shifts_date     ON shifts(date)')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_shifts_employee ON shifts(employee_id)')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_shifts')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_availability(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS availability_new')
        cur.execute('''
            CREATE TABLE availability_new (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
                date        TEXT    NOT NULL,
                start_time  TEXT    NOT NULL,
                end_time    TEXT    NOT NULL,
                notes       TEXT    DEFAULT '',
                created_at  TEXT    DEFAULT (datetime('now')),
                updated_at  TEXT    DEFAULT (datetime('now')),
                store_id    INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id),
                UNIQUE(employee_id, date)
            )
        ''')
        cur.execute('''
            INSERT INTO availability_new
                (id, employee_id, date, start_time, end_time,
                 notes, created_at, updated_at, store_id)
            SELECT id, employee_id, date, start_time, end_time,
                   notes, created_at, updated_at, 1
            FROM availability
        ''')
        cur.execute('DROP TABLE availability')
        cur.execute('ALTER TABLE availability_new RENAME TO availability')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_availability_date ON availability(date)')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_availability')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_store_id_to_stock_movements(con, cur):
    con.commit()
    con.isolation_level = None
    cur.execute('PRAGMA foreign_keys = OFF')
    try:
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS stock_movements_new')
        cur.execute('''
            CREATE TABLE stock_movements_new (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id    INTEGER NOT NULL REFERENCES products(id),
                session_id    INTEGER REFERENCES restock_sessions(id),
                movement_type TEXT    NOT NULL,
                qty_change    INTEGER NOT NULL,
                location      TEXT    NOT NULL,
                created_at    TEXT    DEFAULT (datetime('now')),
                store_id      INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id)
            )
        ''')
        cur.execute('''
            INSERT INTO stock_movements_new
                (id, product_id, session_id, movement_type,
                 qty_change, location, created_at, store_id)
            SELECT id, product_id, session_id, movement_type,
                   qty_change, location, created_at, 1
            FROM stock_movements
        ''')
        cur.execute('DROP TABLE stock_movements')
        cur.execute('ALTER TABLE stock_movements_new RENAME TO stock_movements')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_sm_product ON stock_movements(product_id)')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_store_id_to_stock_movements')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_add_color_to_stores(con, cur):
    cur.execute("PRAGMA table_info(stores)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'color' not in cols:
        cur.execute("ALTER TABLE stores ADD COLUMN color TEXT NOT NULL DEFAULT '#6366f1'")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_color_to_stores')")


def _migration_add_created_by_to_aliases(con, cur):
    """Add created_by column to product_aliases for auditing."""
    cur.execute("PRAGMA table_info(product_aliases)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'created_by' not in cols:
        cur.execute("ALTER TABLE product_aliases ADD COLUMN created_by TEXT")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_created_by_to_aliases')")


def _migration_seed_product_aliases(con, cur):
    """
    Seed known product aliases from production logs.
    Only runs once; only inserts if the matching product exists and alias is not duplicate.
    """
    from matcher import normalize as _norm  # local import — only used here

    # (alias_raw, jizhanming) — jizhanming must match products.jizhanming exactly (case-insensitive)
    seeds = [
        # Spec-provided seeds
        ('sa hipper',         'SA Original Hipper'),
        ('smiski hipper',     'Smiski Hipper'),
        ('smiski hippers',    'Smiski Hipper'),
        ('三丽鸥hippers',    '三丽鸥Hipper'),
        ('smiski cheers',     'Smiski Cheer'),
        ('随心配蓝',         '星星人随心配蓝'),
        ('随心配粉',         '星星人随心配粉'),
        ('crybaby度假',      '哭娃度假'),
        ('sa tatto stick',    'SA Tattoo Sticker'),
        # Additional aliases from common shorthand patterns
        ('sa original',       'SA Original Hipper'),
        ('smiski原版',        'Smiski Hipper'),
        ('smiski cheer',      'Smiski Cheer'),
        ('crybaby假期',      '哭娃度假'),
        ('随心配',           '星星人随心配蓝'),   # ambiguous — prefer blue variant
        ('sa tattoo',         'SA Tattoo Sticker'),
        ('sa sticker',        'SA Tattoo Sticker'),
    ]

    for alias_raw, jizhanming in seeds:
        alias_norm = _norm(alias_raw)
        if not alias_norm:
            continue
        cur.execute(
            'SELECT id FROM products WHERE LOWER(jizhanming) = LOWER(?)',
            (jizhanming,)
        )
        row = cur.fetchone()
        if not row:
            continue
        cur.execute('''
            INSERT OR IGNORE INTO product_aliases (product_id, alias, alias_norm, created_by)
            VALUES (?, ?, ?, 'system_seed')
        ''', (row['id'], alias_raw, alias_norm))

    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('seed_product_aliases')")


def _migration_create_insights_tables(con, cur):
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS insights (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            store        TEXT    NOT NULL,
            check_type   TEXT    NOT NULL,
            severity     TEXT    NOT NULL,
            title        TEXT    NOT NULL,
            body         TEXT    NOT NULL,
            product_id   INTEGER REFERENCES products(id),
            meta         TEXT    DEFAULT '{}',
            generated_at TEXT    DEFAULT (datetime('now')),
            dismissed_at TEXT,
            dismissed_by TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_insights_store   ON insights(store);
        CREATE INDEX IF NOT EXISTS idx_insights_type    ON insights(check_type);
        CREATE INDEX IF NOT EXISTS idx_insights_product ON insights(product_id);

        CREATE TABLE IF NOT EXISTS insight_thresholds (
            key         TEXT PRIMARY KEY,
            value       REAL NOT NULL,
            description TEXT,
            updated_at  TEXT DEFAULT (datetime('now'))
        );
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_insights_tables')")


def _migration_seed_insight_thresholds(con, cur):
    defaults = [
        ('velocity_spike_ratio', 2.0,  'Flag if last 7d sales / prior 7d >= this (adapted by 2σ when ≥10 data points)'),
        ('velocity_drop_ratio',  0.3,  'Flag if last 7d sales / prior 7d <= this (adapted by 2σ when ≥10 data points)'),
        ('dead_stock_days',      14.0, 'Flag products in stock with no sales for this many days (adapted per-product when ≥5 sale events)'),
        ('stockout_days_runway', 7.0,  'Flag if estimated days of stock remaining < this'),
        ('revenue_gap_pct',      20.0, 'Flag if today revenue is this % below 7d rolling avg'),
        ('data_quality_days',    14.0, 'Flag stock records not updated in this many days'),
    ]
    for key, value, desc in defaults:
        cur.execute(
            'INSERT OR IGNORE INTO insight_thresholds (key, value, description) VALUES (?, ?, ?)',
            (key, value, desc),
        )
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('seed_insight_thresholds')")


def _migration_add_color_to_employees(con, cur):
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'color' not in cols:
        cur.execute("ALTER TABLE employees ADD COLUMN color TEXT NOT NULL DEFAULT '#6366f1'")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_color_to_employees')")


def _migration_drop_dan_per_xiang_column(con, cur):
    """Remove dan_per_xiang from products — carton (箱) level removed, hierarchy is now 盒/端 only."""
    cur.execute("PRAGMA table_info(products)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'dan_per_xiang' not in cols:
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('drop_dan_per_xiang_column')")
        return
    con.isolation_level = None
    try:
        cur.execute('PRAGMA foreign_keys = OFF')
        cur.execute('BEGIN')
        cur.execute('DROP TABLE IF EXISTS products_new')
        cur.execute('''
            CREATE TABLE products_new (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                sku               TEXT UNIQUE,
                name_cn_en        TEXT,
                jizhanming        TEXT,
                price             REAL,
                ip_series         TEXT,
                product_type      TEXT,
                brand             TEXT,
                release_date      TEXT,
                edition_size      TEXT,
                channel           TEXT,
                hidden            TEXT,
                style_notes       TEXT,
                notes             TEXT DEFAULT '',
                search_blob       TEXT,
                boxes_per_dan     INTEGER,
                hidden_count      TEXT    NOT NULL DEFAULT '0',
                hidden_has_small  INTEGER NOT NULL DEFAULT 0,
                hidden_has_large  INTEGER NOT NULL DEFAULT 0,
                hidden_prob_small TEXT    NOT NULL DEFAULT '',
                hidden_prob_large TEXT    NOT NULL DEFAULT '',
                is_bestseller     INTEGER NOT NULL DEFAULT 0
            )
        ''')
        cur.execute('''
            INSERT INTO products_new
            SELECT id, sku, name_cn_en, jizhanming, price, ip_series, product_type,
                   brand, release_date, edition_size, channel, hidden, style_notes, notes,
                   search_blob, boxes_per_dan, hidden_count, hidden_has_small, hidden_has_large,
                   hidden_prob_small, hidden_prob_large, is_bestseller
            FROM products
        ''')
        cur.execute('DROP TABLE products')
        cur.execute('ALTER TABLE products_new RENAME TO products')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku)')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('drop_dan_per_xiang_column')")
        cur.execute('COMMIT')
    except Exception:
        cur.execute('ROLLBACK')
        raise
    finally:
        cur.execute('PRAGMA foreign_keys = ON')
        con.isolation_level = ''


def _migration_create_match_corrections(con, cur):
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS match_corrections (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_name     TEXT NOT NULL,
            norm_name    TEXT NOT NULL,
            product_id   INTEGER NOT NULL,
            fuzzy_score  INTEGER,
            top_score    INTEGER,
            was_top      INTEGER DEFAULT 0,
            store        TEXT,
            created_at   TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_mc_norm ON match_corrections(norm_name);
        CREATE INDEX IF NOT EXISTS idx_mc_pid  ON match_corrections(product_id);
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_match_corrections')")


def _migration_add_ical_token_to_employees(con, cur):
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'ical_token' not in cols:
        cur.execute("ALTER TABLE employees ADD COLUMN ical_token TEXT")
    cur.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_employees_ical_token
        ON employees(ical_token) WHERE ical_token IS NOT NULL
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_ical_token_to_employees')")


def _migration_create_app_settings_table(con, cur):
    cur.execute('''
        CREATE TABLE IF NOT EXISTS app_settings (
            key   TEXT PRIMARY KEY,
            value TEXT
        )
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_app_settings_table')")


def _migration_add_position_to_shifts(con, cur):
    """Shifts can carry an in-store position (e.g. Front / Cashier / End)."""
    cur.execute("PRAGMA table_info(shifts)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'position' not in cols:
        cur.execute("ALTER TABLE shifts ADD COLUMN position TEXT NOT NULL DEFAULT ''")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_position_to_shifts')")


def _migration_add_is_trainee_to_employees(con, cur):
    """Trainees are employees rows without a real Auth0 login (synthetic
    auth0_id) so they can be scheduled like everyone else."""
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'is_trainee' not in cols:
        cur.execute("ALTER TABLE employees ADD COLUMN is_trainee INTEGER NOT NULL DEFAULT 0")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_is_trainee_to_employees')")


def _migration_add_is_schedulable_to_employees(con, cur):
    """Whether managers may create new shifts for an employee."""
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'is_schedulable' not in cols:
        cur.execute(
            "ALTER TABLE employees "
            "ADD COLUMN is_schedulable INTEGER NOT NULL DEFAULT 1"
        )
    cur.execute(
        "INSERT OR IGNORE INTO _migrations (name) "
        "VALUES ('add_is_schedulable_to_employees')"
    )


def _migration_add_regular_since_to_employees(con, cur):
    """转正 date (owner, 2026-11-03): shifts on or after it are marked 正 in the
    schedule and the monthly hours. NULL means not 转正 yet."""
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'regular_since' not in cols:
        cur.execute("ALTER TABLE employees ADD COLUMN regular_since TEXT")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_regular_since_to_employees')")


def _migration_add_is_training_to_employees(con, cur):
    """培训中 status (owner, 2026-11-04): while it is on, the person's shifts show 训.
    An employee is in training, 转正 (regular_since) or neither; the status endpoint keeps it so."""
    cur.execute("PRAGMA table_info(employees)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'is_training' not in cols:
        cur.execute("ALTER TABLE employees ADD COLUMN is_training INTEGER NOT NULL DEFAULT 0")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_is_training_to_employees')")


def _migration_create_schedule_notes_table(con, cur):
    """Free-form manager notes attached to a schedule period (month/week/day)."""
    cur.execute('''
        CREATE TABLE IF NOT EXISTS schedule_notes (
            period_key TEXT PRIMARY KEY,
            content    TEXT NOT NULL DEFAULT '',
            updated_by TEXT NOT NULL DEFAULT '',
            updated_at TEXT DEFAULT (datetime('now'))
        )
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_schedule_notes_table')")


def _migration_create_schedule_checklist_table(con, cur):
    """Per-period 'considered' marks for people intentionally left unscheduled,
    so the coverage checklist can prove everyone was accounted for."""
    cur.execute('''
        CREATE TABLE IF NOT EXISTS schedule_checklist (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            period_key  TEXT    NOT NULL,
            employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
            considered  INTEGER NOT NULL DEFAULT 0,
            note        TEXT    NOT NULL DEFAULT '',
            updated_by  TEXT    NOT NULL DEFAULT '',
            updated_at  TEXT    DEFAULT (datetime('now')),
            UNIQUE(period_key, employee_id)
        )
    ''')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_sched_checklist_key ON schedule_checklist(period_key)')
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('create_schedule_checklist_table')")


def _migration_assign_curated_employee_colors(con, cur):
    """One-time reset of employee colors onto the curated calendar palette
    (replaces the old free-picked neons / near-whites that were unreadable).
    Keep in sync with EMPLOYEE_PALETTE in frontend/src/lib/palette.ts."""
    palette = [
        '#3D74C4', '#2E7FA3', '#2C8A86', '#2E8A5B', '#5E8A32', '#8B7C2A',
        '#C0762F', '#C75B54', '#B4508F', '#9455C8', '#5F63C2', '#8A5A3C',
    ]
    cur.execute('SELECT id FROM employees ORDER BY id')
    for i, row in enumerate(cur.fetchall()):
        cur.execute('UPDATE employees SET color = ? WHERE id = ?',
                    (palette[i % len(palette)], row['id']))
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('assign_curated_employee_colors')")


def _migration_create_catalog_identity(con, cur):
    """Add explicit catalog identity without interpreting legacy quantities."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS product_series (
            id   INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );
    ''')
    cur.execute('PRAGMA table_info(products)')
    columns = {row['name'] for row in cur.fetchall()}
    additions = (
        ('series_id', 'INTEGER REFERENCES product_series(id)'),
        ('stock_form', "TEXT CHECK (stock_form IS NULL OR stock_form IN ('random_box','sealed_set','confirmed_design','ordinary'))"),
        ('stock_unit', "TEXT CHECK (stock_unit IS NULL OR stock_unit IN ('box','set','piece'))"),
        ('design_name', 'TEXT'),
        ('identity_status', "TEXT NOT NULL DEFAULT 'unverified' CHECK (identity_status IN ('unverified','verified'))"),
    )
    for column, definition in additions:
        if column not in columns:
            cur.execute(f'ALTER TABLE products ADD COLUMN {column} {definition}')

    cur.executescript('''
        CREATE INDEX IF NOT EXISTS idx_products_series_id
        ON products(series_id);

        CREATE TABLE IF NOT EXISTS product_conversions (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            source_product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            target_product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            output_per_input   INTEGER NOT NULL CHECK (output_per_input > 0),
            version            INTEGER NOT NULL CHECK (version > 0),
            CHECK (source_product_id != target_product_id),
            UNIQUE(source_product_id, version)
        );
        CREATE INDEX IF NOT EXISTS idx_product_conversions_target
        ON product_conversions(target_product_id);

        CREATE TABLE IF NOT EXISTS product_barcodes (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            code               TEXT NOT NULL CHECK (code != ''),
            product_id         INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            code_kind          TEXT NOT NULL CHECK (code_kind IN ('manufacturer','internal')),
            input_unit         TEXT NOT NULL CHECK (input_unit IN ('box','set','piece')),
            quantity_per_scan  INTEGER NOT NULL CHECK (quantity_per_scan > 0),
            UNIQUE(code, product_id, code_kind, input_unit)
        );
        CREATE INDEX IF NOT EXISTS idx_product_barcodes_code
        ON product_barcodes(code);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_product_barcodes_internal
        ON product_barcodes(code) WHERE code_kind='internal';
    ''')

    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) "
        "VALUES ('create_catalog_identity')"
    )

def _migration_create_inventory_locations_and_access(con, cur):
    """Create reviewed physical locations and explicit operations scope."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS inventory_locations (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id  INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            code      TEXT NOT NULL,
            name      TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
            UNIQUE(store_id, code)
        );

        CREATE TABLE IF NOT EXISTS inventory_access (
            auth0_sub TEXT NOT NULL,
            store_id  INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
            PRIMARY KEY(auth0_sub, store_id)
        );

        CREATE TABLE IF NOT EXISTS inventory_scope_state (
            store_id            INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            location_id         INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            opening_verified    INTEGER NOT NULL DEFAULT 0 CHECK (opening_verified IN (0,1)),
            opening_document_id INTEGER,
            PRIMARY KEY(store_id, location_id),
            UNIQUE(location_id)
        );
    ''')
    reviewed = {
        'DT': (('floor', 'Floor'), ('upstairs', 'Upstairs')),
        'MK': (('floor', 'Floor'), ('warehouse', 'Warehouse')),
    }
    for store_code, locations in reviewed.items():
        store = cur.execute(
            'SELECT id FROM stores WHERE code=?', (store_code,)
        ).fetchone()
        if store is None:
            continue
        store_id = store['id']
        for code, name in locations:
            cur.execute(
                """INSERT OR IGNORE INTO inventory_locations
                   (store_id, code, name, is_active) VALUES (?, ?, ?, 1)""",
                (store_id, code, name),
            )
            location_id = cur.execute(
                'SELECT id FROM inventory_locations WHERE store_id=? AND code=?',
                (store_id, code),
            ).fetchone()['id']
            cur.execute(
                """INSERT OR IGNORE INTO inventory_scope_state
                   (store_id, location_id, opening_verified)
                   VALUES (?, ?, 0)""",
                (store_id, location_id),
            )
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) "
        "VALUES ('create_inventory_locations_and_access')"
    )

def _migration_create_inventory_posting_core(con, cur):
    """Create the append-only inventory ledger and derived balances."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS inventory_mode (
            id                 INTEGER PRIMARY KEY CHECK (id=1),
            mode               TEXT NOT NULL CHECK (mode IN ('legacy','authoritative')),
            cutover_identifier TEXT,
            cutover_at         TEXT
        );
        INSERT OR IGNORE INTO inventory_mode(id, mode) VALUES (1, 'legacy');

        CREATE TABLE IF NOT EXISTS inventory_documents (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            kind          TEXT NOT NULL CHECK (kind IN ('opening','receipt','move','consume','open_set','correction','restock_complete')),
            request_key   TEXT NOT NULL UNIQUE,
            payload_hash  TEXT NOT NULL,
            source_type   TEXT,
            source_id     TEXT,
            actor_sub     TEXT NOT NULL,
            business_date TEXT NOT NULL,
            posted_at     TEXT,
            correction_of INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            status        TEXT NOT NULL CHECK (status IN ('building','posted')),
            stored_result TEXT,
            CHECK ((source_type IS NULL) = (source_id IS NULL))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_document_source
        ON inventory_documents(source_type, source_id)
        WHERE source_type IS NOT NULL AND source_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS inventory_document_lines (
            document_id       INTEGER NOT NULL REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            line_no           INTEGER NOT NULL CHECK (line_no > 0),
            product_id        INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            native_unit       TEXT NOT NULL CHECK (native_unit IN ('box','set','piece')),
            quantity          INTEGER NOT NULL CHECK (quantity > 0),
            from_location_id  INTEGER REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            from_disposition  TEXT CHECK (from_disposition IS NULL OR from_disposition IN ('saleable','trade','display','hold','damaged','transit')),
            to_location_id    INTEGER REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            to_disposition    TEXT CHECK (to_disposition IS NULL OR to_disposition IN ('saleable','trade','display','hold','damaged','transit')),
            from_version      INTEGER CHECK (from_version IS NULL OR from_version >= 0),
            to_version        INTEGER CHECK (to_version IS NULL OR to_version >= 0),
            conversion_id     INTEGER REFERENCES product_conversions(id) ON DELETE RESTRICT,
            conversion_factor INTEGER CHECK (conversion_factor IS NULL OR conversion_factor > 0),
            PRIMARY KEY(document_id, line_no)
        );

        CREATE TABLE IF NOT EXISTS inventory_movements (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id  INTEGER NOT NULL,
            line_no      INTEGER NOT NULL,
            product_id   INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            location_id  INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            disposition  TEXT NOT NULL CHECK (disposition IN ('saleable','trade','display','hold','damaged','transit')),
            quantity     INTEGER NOT NULL CHECK (quantity != 0),
            FOREIGN KEY(document_id, line_no)
                REFERENCES inventory_document_lines(document_id, line_no)
                ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_inventory_movements_balance
        ON inventory_movements(product_id, location_id, disposition, id);

        CREATE TABLE IF NOT EXISTS inventory_balances (
            product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            disposition TEXT NOT NULL CHECK (disposition IN ('saleable','trade','display','hold','damaged','transit')),
            quantity    INTEGER NOT NULL CHECK (quantity >= 0),
            version     INTEGER NOT NULL CHECK (version >= 0),
            PRIMARY KEY(product_id, location_id, disposition)
        );

        CREATE TRIGGER IF NOT EXISTS inventory_documents_posted_no_update
        BEFORE UPDATE ON inventory_documents
        WHEN OLD.status='posted'
        BEGIN
            SELECT RAISE(ABORT, 'posted inventory document is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_documents_posted_no_delete
        BEFORE DELETE ON inventory_documents
        WHEN OLD.status='posted'
        BEGIN
            SELECT RAISE(ABORT, 'posted inventory document is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_lines_posted_no_update
        BEFORE UPDATE ON inventory_document_lines
        WHEN EXISTS (
            SELECT 1 FROM inventory_documents d
            WHERE d.id=OLD.document_id AND d.status='posted'
        )
        BEGIN
            SELECT RAISE(ABORT, 'posted inventory line is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_lines_posted_no_delete
        BEFORE DELETE ON inventory_document_lines
        WHEN EXISTS (
            SELECT 1 FROM inventory_documents d
            WHERE d.id=OLD.document_id AND d.status='posted'
        )
        BEGIN
            SELECT RAISE(ABORT, 'posted inventory line is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_movements_no_update
        BEFORE UPDATE ON inventory_movements
        BEGIN
            SELECT RAISE(ABORT, 'inventory movement is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS inventory_movements_no_delete
        BEFORE DELETE ON inventory_movements
        BEGIN
            SELECT RAISE(ABORT, 'inventory movement is immutable');
        END;
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) "
        "VALUES ('create_inventory_posting_core')"
    )

def _migration_create_open_set_provenance(con, cur):
    """Track only provenance retained for opened reviewed sets."""
    if cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='product_conversions'"
    ).fetchone() is None:
        return
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS inventory_open_sets (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            opening_document_id INTEGER NOT NULL REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            random_product_id   INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            location_id         INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            purpose             TEXT NOT NULL CHECK (purpose IN ('customer_tray','replenishment')),
            remaining_qty       INTEGER NOT NULL CHECK (remaining_qty >= 0),
            UNIQUE(opening_document_id, random_product_id, location_id, purpose)
        );
        CREATE INDEX IF NOT EXISTS idx_inventory_open_sets_balance
        ON inventory_open_sets(random_product_id, location_id, remaining_qty);

        CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_full_reversal
        ON inventory_documents(correction_of)
        WHERE kind='correction' AND correction_of IS NOT NULL;

        CREATE TRIGGER IF NOT EXISTS referenced_conversion_no_update
        BEFORE UPDATE ON product_conversions
        WHEN EXISTS (
            SELECT 1 FROM inventory_document_lines l
            WHERE l.conversion_id=OLD.id
        )
        BEGIN
            SELECT RAISE(ABORT, 'referenced product conversion is immutable');
        END;
        CREATE TRIGGER IF NOT EXISTS referenced_conversion_no_delete
        BEFORE DELETE ON product_conversions
        WHEN EXISTS (
            SELECT 1 FROM inventory_document_lines l
            WHERE l.conversion_id=OLD.id
        )
        BEGIN
            SELECT RAISE(ABORT, 'referenced product conversion is immutable');
        END;
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) "
        "VALUES ('create_open_set_provenance')"
    )


def _migration_link_inventory_compatibility(con, cur):
    """Link legacy history rows to immutable inventory documents."""
    for table in ('stock_transactions', 'stock_movements'):
        columns = {row['name'] for row in cur.execute(f'PRAGMA table_info({table})')}
        if 'inventory_document_id' not in columns:
            cur.execute(
                f'ALTER TABLE {table} ADD COLUMN inventory_document_id INTEGER'
            )
    cur.executescript('''
        CREATE INDEX IF NOT EXISTS idx_stock_transactions_inventory_document
        ON stock_transactions(inventory_document_id);
        CREATE INDEX IF NOT EXISTS idx_stock_movements_inventory_document
        ON stock_movements(inventory_document_id);
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) "
        "VALUES ('link_inventory_compatibility')"
    )


def _migration_create_goods_workflows(con, cur):
    """Create versioned receiving, delivery, count, and target records."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS operation_requests (
            request_key  TEXT PRIMARY KEY,
            operation    TEXT NOT NULL,
            resource_id  INTEGER,
            actor_sub    TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            stored_result TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS goods_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            destination_location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            shipment_reference TEXT,
            supplier TEXT,
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','posted','cancelled')),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            created_by TEXT NOT NULL,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS goods_receipt_lines (
            receipt_id INTEGER NOT NULL REFERENCES goods_receipts(id) ON DELETE CASCADE,
            line_no INTEGER NOT NULL CHECK(line_no > 0),
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            native_unit TEXT NOT NULL CHECK(native_unit IN ('box','set','piece')),
            expected_quantity INTEGER CHECK(expected_quantity IS NULL OR expected_quantity >= 0),
            saleable_quantity INTEGER NOT NULL DEFAULT 0 CHECK(saleable_quantity >= 0),
            damaged_quantity INTEGER NOT NULL DEFAULT 0 CHECK(damaged_quantity >= 0),
            hold_quantity INTEGER NOT NULL DEFAULT 0 CHECK(hold_quantity >= 0),
            discrepancy_note TEXT,
            PRIMARY KEY(receipt_id, line_no)
        );

        CREATE TABLE IF NOT EXISTS inventory_deliveries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK(kind IN ('restock','transfer')),
            restock_session_id INTEGER UNIQUE REFERENCES restock_sessions(id) ON DELETE RESTRICT,
            source_location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            destination_location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','active','completed','cancelled')),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CHECK(source_location_id <> destination_location_id)
        );
        CREATE TABLE IF NOT EXISTS inventory_delivery_lines (
            delivery_id INTEGER NOT NULL REFERENCES inventory_deliveries(id) ON DELETE CASCADE,
            line_no INTEGER NOT NULL CHECK(line_no > 0),
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            native_unit TEXT NOT NULL CHECK(native_unit IN ('box','set','piece')),
            requested_quantity INTEGER NOT NULL CHECK(requested_quantity > 0),
            dispatched_quantity INTEGER NOT NULL DEFAULT 0 CHECK(dispatched_quantity >= 0),
            received_quantity INTEGER NOT NULL DEFAULT 0 CHECK(received_quantity >= 0),
            returned_quantity INTEGER NOT NULL DEFAULT 0 CHECK(returned_quantity >= 0),
            loss_quantity INTEGER NOT NULL DEFAULT 0 CHECK(loss_quantity >= 0),
            short_quantity INTEGER NOT NULL DEFAULT 0 CHECK(short_quantity >= 0),
            PRIMARY KEY(delivery_id, line_no),
            CHECK(dispatched_quantity <= requested_quantity),
            CHECK(received_quantity + returned_quantity + loss_quantity <= dispatched_quantity),
            CHECK(short_quantity <= requested_quantity - dispatched_quantity)
        );
        CREATE TABLE IF NOT EXISTS inventory_delivery_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            delivery_id INTEGER NOT NULL REFERENCES inventory_deliveries(id) ON DELETE RESTRICT,
            action TEXT NOT NULL CHECK(action IN ('dispatch','receive','return','resolve_loss','short_close')),
            actor_sub TEXT NOT NULL,
            reason TEXT,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS inventory_delivery_event_lines (
            event_id INTEGER NOT NULL REFERENCES inventory_delivery_events(id) ON DELETE RESTRICT,
            line_no INTEGER NOT NULL,
            delivery_line_no INTEGER NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            disposition TEXT NOT NULL CHECK(disposition IN ('saleable','hold','damaged')),
            PRIMARY KEY(event_id, line_no)
        );

        CREATE TABLE IF NOT EXISTS inventory_counts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            disposition TEXT NOT NULL DEFAULT 'saleable' CHECK(disposition IN ('saleable','trade','display','hold','damaged')),
            business_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','submitted','approved','returned')),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            created_by TEXT NOT NULL,
            reviewed_by TEXT,
            review_reason TEXT,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS inventory_count_lines (
            count_id INTEGER NOT NULL REFERENCES inventory_counts(id) ON DELETE CASCADE,
            line_no INTEGER NOT NULL CHECK(line_no > 0),
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            native_unit TEXT NOT NULL CHECK(native_unit IN ('box','set','piece')),
            expected_quantity INTEGER NOT NULL CHECK(expected_quantity >= 0),
            observed_quantity INTEGER NOT NULL CHECK(observed_quantity >= 0),
            captured_balance_version INTEGER NOT NULL CHECK(captured_balance_version >= 0),
            PRIMARY KEY(count_id, line_no)
        );
        CREATE TABLE IF NOT EXISTS inventory_floor_targets (
            location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            min_quantity INTEGER NOT NULL CHECK(min_quantity >= 0),
            max_quantity INTEGER NOT NULL CHECK(max_quantity >= min_quantity),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            updated_by TEXT NOT NULL,
            PRIMARY KEY(location_id, product_id)
        );
        CREATE INDEX IF NOT EXISTS idx_delivery_open
        ON inventory_deliveries(status, source_location_id, destination_location_id);
        CREATE INDEX IF NOT EXISTS idx_receipt_store_date
        ON goods_receipts(store_id, business_date);
        CREATE INDEX IF NOT EXISTS idx_count_store_date
        ON inventory_counts(store_id, business_date);
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('create_goods_workflows')"
    )


def _migration_add_delivery_provenance(con, cur):
    """Retain selected opened-set identity while its units are in delivery transit."""
    columns = {
        row['name'] for row in cur.execute(
            'PRAGMA table_info(inventory_delivery_lines)'
        )
    }
    additions = (
        ('open_set_id', 'INTEGER REFERENCES inventory_open_sets(id) ON DELETE RESTRICT'),
        ('open_set_opening_document_id', 'INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT'),
        ('open_set_purpose', "TEXT CHECK(open_set_purpose IS NULL OR open_set_purpose IN ('customer_tray','replenishment'))"),
    )
    for name, definition in additions:
        if name not in columns:
            cur.execute(
                f'ALTER TABLE inventory_delivery_lines ADD COLUMN {name} {definition}'
            )
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('add_delivery_provenance')"
    )


def _migration_create_sale_documents(con, cur):
    """Create immutable individual sale facts and inventory allocations."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS sale_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','posted')),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            entry_mode TEXT NOT NULL CHECK(entry_mode IN ('planned_entry','already_paid')),
            currency TEXT NOT NULL DEFAULT 'CAD' CHECK(currency='CAD'),
            subtotal_cents INTEGER CHECK(subtotal_cents IS NULL OR subtotal_cents >= 0),
            source_tax_cents INTEGER CHECK(source_tax_cents IS NULL OR source_tax_cents >= 0),
            gross_cents INTEGER CHECK(gross_cents IS NULL OR gross_cents >= 0),
            reduction_cents INTEGER CHECK(reduction_cents IS NULL OR reduction_cents >= 0),
            rounding_cents INTEGER,
            collected_cents INTEGER CHECK(collected_cents IS NULL OR collected_cents >= 0),
            financial_status TEXT NOT NULL DEFAULT 'draft' CHECK(financial_status IN ('draft','recorded')),
            allocation_status TEXT NOT NULL DEFAULT 'draft' CHECK(allocation_status IN ('draft','pending','allocated')),
            allocation_reason TEXT,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            posted_at TEXT
        );
        CREATE TABLE IF NOT EXISTS sale_lines (
            sale_id INTEGER NOT NULL REFERENCES sale_documents(id) ON DELETE RESTRICT,
            line_no INTEGER NOT NULL CHECK(line_no > 0),
            product_id INTEGER REFERENCES products(id) ON DELETE RESTRICT,
            raw_product_text TEXT,
            product_name_snapshot TEXT,
            stock_form_snapshot TEXT,
            native_unit TEXT CHECK(native_unit IS NULL OR native_unit IN ('box','set','piece')),
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            unit_price_cents INTEGER CHECK(unit_price_cents IS NULL OR unit_price_cents >= 0),
            source_tax_cents INTEGER CHECK(source_tax_cents IS NULL OR source_tax_cents >= 0),
            location_id INTEGER REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            captured_balance_version INTEGER CHECK(captured_balance_version IS NULL OR captured_balance_version >= 0),
            open_set_id INTEGER REFERENCES inventory_open_sets(id) ON DELETE RESTRICT,
            PRIMARY KEY(sale_id, line_no),
            CHECK(product_id IS NOT NULL OR raw_product_text IS NOT NULL)
        );
        CREATE TABLE IF NOT EXISTS sale_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL REFERENCES sale_documents(id) ON DELETE RESTRICT,
            source_system TEXT NOT NULL,
            source_account TEXT NOT NULL,
            source_reference TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(source_system, source_account, source_reference)
        );
        CREATE TABLE IF NOT EXISTS sale_allocations (
            sale_id INTEGER NOT NULL REFERENCES sale_documents(id) ON DELETE RESTRICT,
            line_no INTEGER NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','allocated')),
            reason TEXT,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            PRIMARY KEY(sale_id, line_no),
            FOREIGN KEY(sale_id, line_no) REFERENCES sale_lines(sale_id, line_no) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_sale_store_date
        ON sale_documents(store_id, business_date, status);
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('create_sale_documents')"
    )


def _migration_add_sale_fresh_set_selection(con, cur):
    """Retain an explicit sealed-set choice for an atomic sale opening."""
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(sale_lines)')}
    additions = (
        ('fresh_set_product_id', 'INTEGER REFERENCES products(id) ON DELETE RESTRICT'),
        ('fresh_set_conversion_id', 'INTEGER REFERENCES product_conversions(id) ON DELETE RESTRICT'),
        ('fresh_set_conversion_factor', 'INTEGER CHECK(fresh_set_conversion_factor IS NULL OR fresh_set_conversion_factor > 0)'),
        ('fresh_set_balance_version', 'INTEGER CHECK(fresh_set_balance_version IS NULL OR fresh_set_balance_version >= 0)'),
    )
    for name, definition in additions:
        if name not in columns:
            cur.execute(f'ALTER TABLE sale_lines ADD COLUMN {name} {definition}')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('add_sale_fresh_set_selection')"
    )


def _migration_create_sale_payments(con, cur):
    """Create tender, correction, return, and source-review facts."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS sale_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL REFERENCES sale_documents(id) ON DELETE RESTRICT,
            tender TEXT NOT NULL CHECK(tender IN
                ('cash','card','e_transfer','wechat','alipay')),
            amount_cents INTEGER CHECK(amount_cents IS NULL OR amount_cents >= 0),
            source_system TEXT,
            source_account TEXT,
            source_reference TEXT,
            state TEXT NOT NULL DEFAULT 'recorded'
                CHECK(state IN ('recorded','verified','rejected')),
            recorded_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(source_system, source_account, source_reference)
        );
        CREATE INDEX IF NOT EXISTS idx_sale_payments_sale
        ON sale_payments(sale_id, id);
        CREATE TABLE IF NOT EXISTS payment_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id INTEGER NOT NULL REFERENCES sale_payments(id) ON DELETE RESTRICT,
            event_type TEXT NOT NULL CHECK(event_type IN
                ('verify','reject','correction','refund')),
            direction TEXT NOT NULL CHECK(direction IN ('none','increase','decrease')),
            amount_cents INTEGER CHECK(amount_cents IS NULL OR amount_cents >= 0),
            reason TEXT NOT NULL,
            actor_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS sale_reconciliations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            intent TEXT NOT NULL CHECK(intent IN
                ('missing_transactions','summary_only','stock_already_posted')),
            source_system TEXT NOT NULL,
            source_account TEXT NOT NULL,
            source_reference TEXT NOT NULL,
            sale_id INTEGER REFERENCES sale_documents(id) ON DELETE RESTRICT,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            notes TEXT NOT NULL,
            reviewed_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(source_system, source_account, source_reference)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_sale_reconciliation_inventory
        ON sale_reconciliations(inventory_document_id)
        WHERE inventory_document_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS sale_returns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id INTEGER NOT NULL REFERENCES sale_documents(id) ON DELETE RESTRICT,
            sale_line_no INTEGER NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            disposition TEXT NOT NULL CHECK(disposition IN ('saleable','damaged','hold')),
            reason TEXT NOT NULL,
            inventory_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            reviewed_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY(sale_id, sale_line_no)
                REFERENCES sale_lines(sale_id, line_no) ON DELETE RESTRICT
        );
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('create_sale_payments')"
    )


def _migration_create_payment_evidence(con, cur):
    """Create private immutable payment attachments and review history."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS payment_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id INTEGER NOT NULL REFERENCES sale_payments(id) ON DELETE RESTRICT,
            object_id TEXT NOT NULL UNIQUE,
            mime_type TEXT NOT NULL CHECK(mime_type IN
                ('image/jpeg','image/png','image/webp')),
            byte_size INTEGER NOT NULL CHECK(byte_size > 0),
            uploader_sub TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','accepted','rejected')),
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_payment_evidence_payment
        ON payment_evidence(payment_id, id);
        CREATE TABLE IF NOT EXISTS payment_evidence_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evidence_id INTEGER NOT NULL REFERENCES payment_evidence(id) ON DELETE RESTRICT,
            decision TEXT NOT NULL CHECK(decision IN ('accepted','rejected')),
            reason TEXT NOT NULL,
            reviewer_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('create_payment_evidence')"
    )


def _migration_create_closing(con, cur):
    """Create one versioned closing session and immutable cash facts per store-day."""
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS closing_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK(status IN ('draft','submitted','closed')),
            version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
            intake_complete INTEGER NOT NULL DEFAULT 0 CHECK(intake_complete IN (0,1)),
            source_token TEXT,
            created_by TEXT NOT NULL,
            submitted_by TEXT,
            submitted_at TEXT,
            reviewed_by TEXT,
            closed_at TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(store_id, business_date)
        );
        CREATE TABLE IF NOT EXISTS cash_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            business_date TEXT NOT NULL,
            closing_session_id INTEGER REFERENCES closing_sessions(id) ON DELETE RESTRICT,
            event_type TEXT NOT NULL CHECK(event_type IN
                ('paid_in','refund','payout','removal')),
            amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
            reason TEXT NOT NULL,
            actor_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_cash_event_store_date
        ON cash_events(store_id, business_date, id);
        CREATE TABLE IF NOT EXISTS closing_cash_counts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            closing_session_id INTEGER NOT NULL REFERENCES closing_sessions(id) ON DELETE RESTRICT,
            revision INTEGER NOT NULL CHECK(revision > 0),
            denomination_counts_json TEXT NOT NULL,
            opening_coin_cents INTEGER NOT NULL CHECK(opening_coin_cents >= 0),
            retained_coin_cents INTEGER NOT NULL CHECK(retained_coin_cents >= 0),
            counted_cents INTEGER NOT NULL CHECK(counted_cents >= 0),
            expected_cents INTEGER NOT NULL,
            variance_cents INTEGER NOT NULL,
            retained_cents INTEGER NOT NULL,
            removal_cents INTEGER,
            source_token TEXT NOT NULL,
            counted_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(closing_session_id, revision)
        );
        CREATE TABLE IF NOT EXISTS closing_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            closing_session_id INTEGER NOT NULL UNIQUE
                REFERENCES closing_sessions(id) ON DELETE RESTRICT,
            source_token TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            cash_removal_event_id INTEGER UNIQUE REFERENCES cash_events(id) ON DELETE RESTRICT,
            reviewed_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS closing_adjustments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            closing_session_id INTEGER NOT NULL REFERENCES closing_sessions(id) ON DELETE RESTRICT,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            actor_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(closing_session_id, source_type, source_id)
        );
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations(name) VALUES ('create_closing')")


def _migration_harden_build4_financial_facts(con, cur):
    """Enforce Build 4 financial bounds, count freshness, and exclusive links."""
    columns = {
        row['name'] for row in cur.execute('PRAGMA table_info(closing_cash_counts)')
    }
    if 'source_token' not in columns:
        cur.execute('ALTER TABLE closing_cash_counts ADD COLUMN source_token TEXT')
    cur.executescript('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_sale_reconciliation_inventory
        ON sale_reconciliations(inventory_document_id)
        WHERE inventory_document_id IS NOT NULL;

        CREATE TRIGGER IF NOT EXISTS sale_documents_nonnegative_insert
        BEFORE INSERT ON sale_documents
        WHEN NEW.subtotal_cents < 0 OR NEW.source_tax_cents < 0
          OR NEW.gross_cents < 0 OR NEW.collected_cents < 0
        BEGIN
            SELECT RAISE(ABORT, 'sale amounts must be nonnegative');
        END;
        CREATE TRIGGER IF NOT EXISTS sale_documents_nonnegative_update
        BEFORE UPDATE ON sale_documents
        WHEN NEW.subtotal_cents < 0 OR NEW.source_tax_cents < 0
          OR NEW.gross_cents < 0 OR NEW.collected_cents < 0
        BEGIN
            SELECT RAISE(ABORT, 'sale amounts must be nonnegative');
        END;
        CREATE TRIGGER IF NOT EXISTS sale_lines_nonnegative_insert
        BEFORE INSERT ON sale_lines
        WHEN NEW.unit_price_cents < 0 OR NEW.source_tax_cents < 0
        BEGIN
            SELECT RAISE(ABORT, 'sale line amounts must be nonnegative');
        END;
        CREATE TRIGGER IF NOT EXISTS sale_lines_nonnegative_update
        BEFORE UPDATE ON sale_lines
        WHEN NEW.unit_price_cents < 0 OR NEW.source_tax_cents < 0
        BEGIN
            SELECT RAISE(ABORT, 'sale line amounts must be nonnegative');
        END;
    ''')
    cur.execute(
        "INSERT OR IGNORE INTO _migrations(name) VALUES ('harden_build4_financial_facts')"
    )


def _migration_create_trades(con, cur):
    """Add physical trade identity, slot history, and condition cases."""
    sale_line_columns = {
        row['name'] for row in cur.execute('PRAGMA table_info(sale_lines)')
    }
    if 'condition_disclosure' not in sale_line_columns:
        cur.execute('ALTER TABLE sale_lines ADD COLUMN condition_disclosure TEXT')
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS trade_units (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            design_product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
            series_id INTEGER NOT NULL REFERENCES product_series(id) ON DELETE RESTRICT,
            origin TEXT NOT NULL CHECK (origin IN ('random_opening','inspected_trade','confirmed_purchase')),
            eligibility TEXT NOT NULL CHECK (eligibility IN ('eligible','ineligible')),
            location_id INTEGER REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            custody TEXT NOT NULL CHECK (custody IN ('slot','customer','sold','review')),
            condition_disclosure TEXT NOT NULL,
            source_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS trade_slots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            series_id INTEGER NOT NULL REFERENCES product_series(id) ON DELETE RESTRICT,
            location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
            occupant_unit_id INTEGER REFERENCES trade_units(id) ON DELETE RESTRICT,
            version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(store_id, series_id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_trade_slots_occupant
        ON trade_slots(occupant_unit_id) WHERE occupant_unit_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS trade_inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id INTEGER NOT NULL REFERENCES trade_slots(id) ON DELETE RESTRICT,
            incoming_unit_id INTEGER NOT NULL REFERENCES trade_units(id) ON DELETE RESTRICT,
            outgoing_unit_id INTEGER REFERENCES trade_units(id) ON DELETE RESTRICT,
            expected_slot_version INTEGER NOT NULL,
            proof_kind TEXT NOT NULL,
            proof_reference TEXT NOT NULL,
            check_notes TEXT,
            box_checked INTEGER NOT NULL CHECK (box_checked IN (0,1)),
            accessories_checked INTEGER NOT NULL CHECK (accessories_checked IN (0,1)),
            condition_observed TEXT NOT NULL,
            disclosure TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('accepted','rejected')),
            actor_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS trade_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id INTEGER NOT NULL REFERENCES trade_slots(id) ON DELETE RESTRICT,
            event_type TEXT NOT NULL CHECK (event_type IN ('open','swap','sale')),
            slot_version_before INTEGER NOT NULL,
            slot_version_after INTEGER NOT NULL,
            incoming_unit_id INTEGER REFERENCES trade_units(id) ON DELETE RESTRICT,
            outgoing_unit_id INTEGER REFERENCES trade_units(id) ON DELETE RESTRICT,
            inspection_id INTEGER REFERENCES trade_inspections(id) ON DELETE RESTRICT,
            consume_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            receipt_document_id INTEGER REFERENCES inventory_documents(id) ON DELETE RESTRICT,
            sale_id INTEGER REFERENCES sale_documents(id) ON DELETE RESTRICT,
            actor_sub TEXT NOT NULL,
            reason TEXT,
            business_date TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS condition_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
            unit_id INTEGER REFERENCES trade_units(id) ON DELETE RESTRICT,
            sale_id INTEGER,
            sale_line_no INTEGER,
            observed_condition TEXT NOT NULL,
            disclosed_condition TEXT,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
            version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            CHECK (unit_id IS NOT NULL OR (sale_id IS NOT NULL AND sale_line_no IS NOT NULL)),
            FOREIGN KEY(sale_id, sale_line_no)
              REFERENCES sale_lines(sale_id, line_no) ON DELETE RESTRICT
        );
        CREATE TABLE IF NOT EXISTS condition_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES condition_cases(id) ON DELETE RESTRICT,
            event_type TEXT NOT NULL CHECK (event_type IN ('note','decision')),
            disposition TEXT,
            reason TEXT NOT NULL,
            actor_sub TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS condition_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES condition_cases(id) ON DELETE RESTRICT,
            object_id TEXT NOT NULL UNIQUE,
            mime_type TEXT NOT NULL,
            byte_size INTEGER NOT NULL CHECK (byte_size > 0),
            content_hash TEXT NOT NULL,
            uploaded_by TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
    ''')
    cur.execute("INSERT OR IGNORE INTO _migrations(name) VALUES ('create_trades')")

def _migration_create_insight_runs(con, cur):
    cur.execute('''CREATE TABLE IF NOT EXISTS insight_runs (
        job TEXT NOT NULL, business_date TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed')),
        started_at TEXT NOT NULL, finished_at TEXT, error TEXT,
        PRIMARY KEY(job,business_date)
    )''')
    cur.execute("INSERT OR IGNORE INTO _migrations(name) VALUES ('create_insight_runs')")


def _migration_availability_period_submissions(con, cur):
    # Rebuild only availability to remove its old employee/date uniqueness.
    con.commit()
    cur.execute('BEGIN IMMEDIATE')
    sequence = cur.execute("SELECT seq FROM sqlite_sequence WHERE name='availability'").fetchone()
    cur.execute("""CREATE TABLE availability_period_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
        date TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
        notes TEXT DEFAULT '', created_at TEXT DEFAULT (datetime('now')),
        updated_at TEXT DEFAULT (datetime('now')),
        store_id INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id),
        status TEXT NOT NULL DEFAULT 'available' CHECK(status IN ('available','unavailable')),
        UNIQUE(employee_id, date, store_id)
    )""")
    cur.execute("""INSERT INTO availability_period_new
        (id,employee_id,date,start_time,end_time,notes,created_at,updated_at,store_id)
        SELECT id,employee_id,date,start_time,end_time,notes,created_at,updated_at,store_id
        FROM availability""")
    cur.execute('DROP TABLE availability')
    cur.execute('ALTER TABLE availability_period_new RENAME TO availability')
    if sequence:
        cur.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='availability'", (sequence['seq'],))
    cur.execute('CREATE INDEX idx_availability_date ON availability(date)')
    cur.execute("""CREATE TABLE IF NOT EXISTS availability_submissions (
        employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
        store_id INTEGER NOT NULL REFERENCES stores(id), period_start TEXT NOT NULL,
        version INTEGER NOT NULL, submitted_at TEXT,
        PRIMARY KEY(employee_id,store_id,period_start)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('availability_period_submissions')")


def _migration_create_checkouts(con, cur):
    cur.execute("""CREATE TABLE checkout_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT NOT NULL,
        reference TEXT NOT NULL,
        payload TEXT NOT NULL,
        created_by TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','completed','cancelled')),
        version INTEGER NOT NULL DEFAULT 1 CHECK(version>0),
        sale_id INTEGER UNIQUE REFERENCES sale_documents(id),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE(store_id,reference)
    )""")
    cur.execute("""CREATE TABLE checkout_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        checkout_id INTEGER NOT NULL REFERENCES checkout_orders(id),
        tender TEXT NOT NULL CHECK(tender IN ('cash','card','e_transfer','wechat','alipay')),
        amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
        assigned_to TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','completed','cancelled')),
        recorded_by TEXT,
        payment_id INTEGER UNIQUE REFERENCES sale_payments(id),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""")
    cur.execute("CREATE UNIQUE INDEX checkout_pending ON checkout_attempts(checkout_id) WHERE status='pending'")
    cur.execute("CREATE INDEX checkout_assigned ON checkout_attempts(assigned_to,checkout_id)")
    cur.execute("""CREATE TABLE checkout_evidence (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id INTEGER NOT NULL REFERENCES checkout_attempts(id),
        object_id TEXT NOT NULL UNIQUE,
        mime_type TEXT NOT NULL,
        byte_size INTEGER NOT NULL,
        uploader_sub TEXT NOT NULL,
        evidence_id INTEGER UNIQUE REFERENCES payment_evidence(id),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('create_checkouts')")


def _migration_store_events(con, cur):
    cur.execute("""CREATE TABLE store_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('claw_prize','claw_refill','display_in','cash_exchange')),
        actor_sub TEXT NOT NULL,
        product_id INTEGER REFERENCES products(id),
        product_name TEXT,
        quantity INTEGER CHECK(quantity > 0),
        tender TEXT CHECK(tender IN ('card','e_transfer')),
        amount_cents INTEGER CHECK(amount_cents > 0),
        note TEXT NOT NULL DEFAULT '',
        cash_event_id INTEGER UNIQUE REFERENCES cash_events(id),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        CHECK((kind='cash_exchange' AND product_id IS NULL AND quantity IS NULL
            AND tender IS NOT NULL AND amount_cents IS NOT NULL AND cash_event_id IS NOT NULL)
            OR (kind!='cash_exchange' AND product_id IS NOT NULL AND quantity IS NOT NULL
            AND tender IS NULL AND amount_cents IS NULL AND cash_event_id IS NULL))
    )""")
    cur.execute('CREATE INDEX idx_store_events_date ON store_events(store_id,business_date,id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('store_events')")


def _migration_checkout_refunds(con, cur):
    for column in ('abandoned_reason', 'abandoned_by', 'abandoned_at'):
        cur.execute(f'ALTER TABLE checkout_orders ADD COLUMN {column} TEXT')
    cur.execute("""CREATE TABLE checkout_refunds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id INTEGER NOT NULL REFERENCES checkout_attempts(id),
        store_id INTEGER NOT NULL REFERENCES stores(id),
        amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
        business_date TEXT NOT NULL,
        reference TEXT NOT NULL,
        reason TEXT NOT NULL,
        recorded_by TEXT NOT NULL,
        receipt_confirmed INTEGER NOT NULL CHECK(receipt_confirmed=1),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        UNIQUE(store_id,reference)
    )""")
    cur.execute('CREATE INDEX checkout_refunds_attempt ON checkout_refunds(attempt_id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('checkout_refunds')")
def _migration_report_match_choices(con, cur):
    cur.execute("""CREATE TABLE IF NOT EXISTS report_match_choices (
        name_key TEXT NOT NULL,
        note_key TEXT NOT NULL,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        identity_signature TEXT NOT NULL,
        PRIMARY KEY(name_key, note_key, product_id)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_match_choices')")


def _migration_special_orders(con, cur):
    cur.execute("""CREATE TABLE special_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_name TEXT NOT NULL CHECK(length(trim(customer_name)) BETWEEN 1 AND 120),
        customer_phone TEXT NOT NULL CHECK(length(trim(customer_phone)) BETWEEN 1 AND 80),
        item_description TEXT NOT NULL CHECK(length(trim(item_description)) BETWEEN 1 AND 500),
        total_cents INTEGER NOT NULL CHECK(total_cents > 0),
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','completed')),
        created_by TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        completed_by TEXT,
        completed_at TEXT,
        version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
        CHECK((status='open' AND completed_by IS NULL AND completed_at IS NULL)
           OR (status='completed' AND completed_by IS NOT NULL AND completed_at IS NOT NULL))
    )""")
    cur.execute("""CREATE TABLE special_order_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        special_order_id INTEGER NOT NULL REFERENCES special_orders(id),
        amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
        paid_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )""")
    cur.execute('CREATE INDEX special_orders_status ON special_orders(status,id DESC)')
    cur.execute('CREATE INDEX special_order_payments_order ON special_order_payments(special_order_id,id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('special_orders')")


def _migration_special_order_pickup_and_tender(con, cur):
    cur.execute(
        'ALTER TABLE special_orders ADD COLUMN pickup_store_id INTEGER REFERENCES stores(id)'
    )
    cur.execute(
        """ALTER TABLE special_order_payments ADD COLUMN tender TEXT
           CHECK(tender IS NULL OR tender IN ('cash','card','e_transfer','wechat','alipay'))"""
    )
    cur.execute(
        'CREATE INDEX special_orders_pickup_store ON special_orders(pickup_store_id,status,id DESC)'
    )
    cur.execute(
        "INSERT INTO _migrations(name) VALUES ('special_order_pickup_and_tender')"
    )


def _migration_checkout_order_notes(con, cur):
    cur.execute("ALTER TABLE checkout_orders ADD COLUMN note TEXT NOT NULL DEFAULT ''")
    cur.execute("INSERT INTO _migrations(name) VALUES ('checkout_order_notes')")


def _migration_add_actual_end_time_to_shifts(con, cur):
    """Managers record when a worker actually finished; NULL means not recorded."""
    cur.execute("PRAGMA table_info(shifts)")
    cols = {r['name'] for r in cur.fetchall()}
    if 'actual_end_time' not in cols:
        cur.execute("ALTER TABLE shifts ADD COLUMN actual_end_time TEXT")
    cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('add_actual_end_time_to_shifts')")


def _migration_add_inventory_audit_context(con, cur):
    for table, column, definition in (
        ('inventory_documents', 'reason', 'TEXT'),
        ('inventory_document_lines', 'open_set_id', 'INTEGER REFERENCES inventory_open_sets(id) ON DELETE RESTRICT'),
    ):
        columns = {row['name'] for row in cur.execute(f'PRAGMA table_info({table})')}
        if column not in columns:
            cur.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
    cur.execute("INSERT INTO _migrations(name) VALUES ('add_inventory_audit_context')")


def _migration_daily_sales_match_audits(con, cur):
    cur.execute('''CREATE TABLE IF NOT EXISTS daily_sales_match_audits (
        id INTEGER PRIMARY KEY,
        daily_sales_id INTEGER NOT NULL,
        store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
        from_product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
        to_product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
        actor_sub TEXT NOT NULL,
        reason TEXT NOT NULL,
        before_data TEXT NOT NULL,
        after_data TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
    )''')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_daily_sales_match_audit_record ON daily_sales_match_audits(daily_sales_id,id)')
    for action in ('UPDATE', 'DELETE'):
        cur.execute(f'''CREATE TRIGGER IF NOT EXISTS daily_sales_match_audits_no_{action.lower()}
            BEFORE {action} ON daily_sales_match_audits BEGIN
            SELECT RAISE(ABORT,'Historical sales match audit is immutable'); END''')
    cur.execute("INSERT INTO _migrations(name) VALUES ('daily_sales_match_audits')")


def _migration_clover_checkouts(con, cur):
    """Clover orders as native checkouts: one feed per merchant and a link row per order."""
    cur.execute("""CREATE TABLE IF NOT EXISTS clover_feed (
        merchant_id TEXT PRIMARY KEY CHECK(length(merchant_id)=13),
        store_id INTEGER NOT NULL REFERENCES stores(id),
        import_since_ms INTEGER NOT NULL CHECK(import_since_ms>=0),
        next_poll REAL NOT NULL DEFAULT 0,
        fetched_at REAL NOT NULL DEFAULT 0,
        ok_at REAL NOT NULL DEFAULT 0,
        day_scan_date TEXT,
        day_scan_at REAL NOT NULL DEFAULT 0,
        error TEXT NOT NULL DEFAULT 'Waiting for Clover'
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS clover_orders (
        checkout_id INTEGER PRIMARY KEY REFERENCES checkout_orders(id),
        merchant_id TEXT NOT NULL CHECK(length(merchant_id)=13),
        order_id TEXT NOT NULL CHECK(length(order_id)=13),
        created_ms INTEGER NOT NULL,
        snapshot TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        source TEXT NOT NULL CHECK(source IN ('cloud','device')),
        state TEXT NOT NULL,
        seen_at REAL NOT NULL,
        fetch_next_at REAL NOT NULL DEFAULT 0,
        plan TEXT CHECK(plan IS NULL OR plan IN ('pay','split_card')),
        pricing_mode TEXT,
        due_cents INTEGER CHECK(due_cents IS NULL OR due_cents>=0),
        final_fingerprint TEXT,
        writeback_state TEXT NOT NULL DEFAULT 'none'
            CHECK(writeback_state IN ('none','pending','failed','done')),
        writeback_error TEXT,
        writeback_tries INTEGER NOT NULL DEFAULT 0 CHECK(writeback_tries>=0),
        writeback_next_at REAL NOT NULL DEFAULT 0,
        clover_total_cents INTEGER CHECK(clover_total_cents IS NULL OR clover_total_cents>=0),
        discount_id TEXT,
        discount_cents INTEGER CHECK(discount_cents IS NULL OR discount_cents>=0),
        delete_pending INTEGER NOT NULL DEFAULT 0 CHECK(delete_pending IN (0,1)),
        review_reason TEXT,
        review_detail TEXT,
        UNIQUE(merchant_id, order_id)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS clover_orders_writeback ON clover_orders(writeback_state, writeback_next_at)')
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(checkout_attempts)')}
    for column, definition in (
        ('origin', "TEXT NOT NULL DEFAULT 'popcore' CHECK(origin IN ('popcore','clover'))"),
        ('provider_payment_id', 'TEXT'),
        ('provider_amount_cents', 'INTEGER CHECK(provider_amount_cents IS NULL OR provider_amount_cents>0)'),
        ('cancel_reason', 'TEXT'),
    ):
        if column not in columns:
            cur.execute(f'ALTER TABLE checkout_attempts ADD COLUMN {column} {definition}')
    cur.execute('''CREATE UNIQUE INDEX IF NOT EXISTS checkout_attempt_provider
        ON checkout_attempts(provider_payment_id) WHERE provider_payment_id IS NOT NULL''')
    cur.execute("INSERT INTO _migrations(name) VALUES ('clover_checkouts')")


def _migration_checkout_attempt_cny(con, cur):
    # A WeChat Pay or Alipay payment keeps the yuan the customer was charged and the rate used.
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(checkout_attempts)')}
    for column, definition in (
        ('cny_fen', 'INTEGER CHECK(cny_fen IS NULL OR cny_fen>=0)'),
        ('cny_per_cad', 'TEXT'),
    ):
        if column not in columns:
            cur.execute(f'ALTER TABLE checkout_attempts ADD COLUMN {column} {definition}')
    cur.execute("INSERT INTO _migrations(name) VALUES ('checkout_attempt_cny')")


def _migration_clover_match_reviews(con, cur):
    # Pending legacy → Clover product decisions, editable until applied. No foreign keys on
    # purpose: applying a merge re-points every products(id) reference and deletes the legacy
    # row, and this record must keep naming the legacy product afterwards.
    cur.execute("""CREATE TABLE IF NOT EXISTS clover_match_reviews (
        legacy_product_id INTEGER PRIMARY KEY,
        legacy_sku TEXT,
        legacy_jizhanming TEXT,
        legacy_name TEXT,
        decision TEXT CHECK (decision IS NULL OR decision IN ('merge', 'keep', 'delete')),
        target_product_id INTEGER,
        source TEXT NOT NULL DEFAULT 'sheet',
        confidence TEXT,
        note TEXT,
        updated_by TEXT,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        applied_at TEXT,
        applied_by TEXT,
        applied_outcome TEXT,
        CHECK ((decision = 'merge') = (target_product_id IS NOT NULL))
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('clover_match_reviews')")


def _migration_claw_machine_location(con, cur):
    # DT's claw machine holds prize stock. Refills move stock in from the floor or back,
    # prizes take it out; in authoritative mode each event links the posted document.
    store = cur.execute("SELECT id FROM stores WHERE code='DT'").fetchone()
    if store is not None:
        cur.execute("""INSERT OR IGNORE INTO inventory_locations
            (store_id, code, name, is_active) VALUES (?, 'claw', 'Claw machine', 1)""", (store['id'],))
        location_id = cur.execute(
            "SELECT id FROM inventory_locations WHERE store_id=? AND code='claw'", (store['id'],)
        ).fetchone()['id']
        cur.execute("""INSERT OR IGNORE INTO inventory_scope_state
            (store_id, location_id, opening_verified) VALUES (?, ?, 0)""", (store['id'], location_id))
    cur.execute('ALTER TABLE store_events ADD COLUMN source_location_id INTEGER REFERENCES inventory_locations(id)')
    cur.execute('ALTER TABLE store_events ADD COLUMN inventory_document_id INTEGER REFERENCES inventory_documents(id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('claw_machine_location')")


def _migration_display_locations(con, cur):
    # Each store's display: the opened pieces shown for every series. Pieces move in from the floor or
    # back stock or arrive already opened, and can be sold from display.
    for store in cur.execute("SELECT id FROM stores WHERE code IN ('DT','MK')").fetchall():
        cur.execute("""INSERT OR IGNORE INTO inventory_locations
            (store_id, code, name, is_active) VALUES (?, 'display', 'Display', 1)""", (store['id'],))
        location_id = cur.execute(
            "SELECT id FROM inventory_locations WHERE store_id=? AND code='display'", (store['id'],)
        ).fetchone()['id']
        cur.execute("""INSERT OR IGNORE INTO inventory_scope_state
            (store_id, location_id, opening_verified) VALUES (?, ?, 0)""", (store['id'], location_id))
    cur.execute("INSERT INTO _migrations(name) VALUES ('display_locations')")


def _migration_series_owned_by_product(con, cur):
    # A series belongs to one product (e.g. a blind box): its sealed set and confirmed designs are that
    # product's sub-items. Older series created by name keep product_id NULL until a product claims them.
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='product_series'").fetchone():
        return  # runs again once create_catalog_identity has made the table
    cur.execute('ALTER TABLE product_series ADD COLUMN product_id INTEGER REFERENCES products(id)')
    cur.execute('''CREATE UNIQUE INDEX IF NOT EXISTS idx_product_series_product
                   ON product_series(product_id) WHERE product_id IS NOT NULL''')
    cur.execute("INSERT INTO _migrations(name) VALUES ('series_owned_by_product')")


def _migration_clover_sends(con, cur):
    # A sale started in POPCORE and sent to Clover for card: the lines it sent (Clover line name ->
    # POPCORE product) and, once Clover has it, the order that carries the checkout reference.
    cur.execute("""CREATE TABLE IF NOT EXISTS clover_sends (
        checkout_id INTEGER PRIMARY KEY REFERENCES checkout_orders(id),
        merchant_id TEXT NOT NULL CHECK(length(merchant_id)=13),
        reference TEXT NOT NULL,
        lines TEXT NOT NULL,
        total_cents INTEGER NOT NULL CHECK(total_cents>0),
        order_id TEXT CHECK(order_id IS NULL OR length(order_id)=13),
        error TEXT,
        sent_ms INTEGER NOT NULL,
        UNIQUE(merchant_id, order_id)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS clover_sends_reference ON clover_sends(merchant_id, reference)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('clover_sends')")


def _migration_sale_line_loose_boxes(con, cur):
    # Blind boxes over half a set (owner, 2026-10-27): besides a new sealed set or an opened set, the
    # cashier may say they were loose boxes from the floor. Kept on the line until it is posted.
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(sale_lines)')}
    if 'loose_boxes' not in columns:
        cur.execute('ALTER TABLE sale_lines ADD COLUMN loose_boxes INTEGER NOT NULL DEFAULT 0 CHECK(loose_boxes IN (0,1))')
    cur.execute("INSERT INTO _migrations(name) VALUES ('sale_line_loose_boxes')")


def _migration_clover_import_failures(con, cur):
    # A Clover order of a scanned store day that could not be imported. Closing waits until it imports
    # or a manager resolves it with a reason (owner, 2026-10-27).
    cur.execute("""CREATE TABLE IF NOT EXISTS clover_import_failures (
        merchant_id TEXT NOT NULL CHECK(length(merchant_id)=13),
        order_id TEXT NOT NULL,
        store_id INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT NOT NULL,
        error TEXT NOT NULL,
        failed_at REAL NOT NULL,
        resolved_by TEXT,
        resolved_reason TEXT,
        resolved_at TEXT,
        PRIMARY KEY(merchant_id, order_id)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS clover_import_failures_day ON clover_import_failures(store_id, business_date)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('clover_import_failures')")


def _migration_payment_refund_business_date(con, cur):
    # A refund recorded on a sale counts on the Toronto business date it is recorded, the day the money
    # leaves (owner, 2026-10-27). Refunds from before have none and stay on their sale's day.
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(payment_events)')}
    if 'business_date' not in columns:
        cur.execute('ALTER TABLE payment_events ADD COLUMN business_date TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('payment_refund_business_date')")


def _migration_opening_counts(con, cur):
    # 盘点 Count (owner, 2026-10-27): before a store goes live, the latest count of each product at
    # each location, with its history; going live applies them (stock_counting.py). A count goes
    # with its product, like an alias, so fixing a mistyped design also drops its count.
    if not cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='product_series'").fetchone():
        return  # runs again once create_catalog_identity has made the table
    cur.execute("""CREATE TABLE IF NOT EXISTS opening_counts (
        location_id INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE CASCADE,
        product_id  INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        stock_form  TEXT NOT NULL CHECK (stock_form IN ('random_box','sealed_set','confirmed_design','ordinary')),
        quantity    INTEGER NOT NULL CHECK (quantity >= 0),
        counted_by  TEXT NOT NULL,
        counted_at  TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (location_id, product_id)
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS opening_count_events (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        location_id       INTEGER NOT NULL,
        product_id        INTEGER NOT NULL,
        quantity          INTEGER NOT NULL,
        previous_quantity INTEGER,
        counted_by        TEXT NOT NULL,
        counted_at        TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS opening_count_events_location ON opening_count_events(location_id, id)')
    # Who checked that a series' designs match the shelf, and when.
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(product_series)')}
    for column in ('designs_checked_at', 'designs_checked_by'):
        if column not in columns:
            cur.execute(f'ALTER TABLE product_series ADD COLUMN {column} TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('opening_counts')")


def _migration_product_created_at(con, cur):
    # When each product was added, so the catalog can list the newest first (owner, 2026-10-31).
    # The trigger stamps every way a product is made (Add product, sheet sync, imports, scripts).
    # Products from before have none: nothing recorded when they were added.
    columns = {row['name'] for row in cur.execute('PRAGMA table_info(products)')}
    if 'created_at' not in columns:
        cur.execute('ALTER TABLE products ADD COLUMN created_at TEXT')
    cur.execute("""CREATE TRIGGER IF NOT EXISTS products_created_at AFTER INSERT ON products
        WHEN NEW.created_at IS NULL
        BEGIN UPDATE products SET created_at = datetime('now') WHERE id = NEW.id; END""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('product_created_at')")


def _get_migrations():
    return [
        ('create_stores_table',                 _migration_create_stores_table),
        ('create_employee_stores_table',         _migration_create_employee_stores_table),
        ('migrate_stock_to_per_store',           _migration_migrate_stock_to_per_store),
        ('add_store_id_to_inventory_checks',     _migration_add_store_id_to_inventory_checks),
        ('add_store_id_to_restock_sessions',     _migration_add_store_id_to_restock_sessions),
        ('add_store_id_to_stock_transactions',   _migration_add_store_id_to_stock_transactions),
        ('add_store_id_to_shifts',               _migration_add_store_id_to_shifts),
        ('add_store_id_to_availability',         _migration_add_store_id_to_availability),
        ('add_store_id_to_stock_movements',      _migration_add_store_id_to_stock_movements),
        ('drop_dan_per_xiang_column',            _migration_drop_dan_per_xiang_column),
        ('add_color_to_stores',                  _migration_add_color_to_stores),
        ('add_color_to_employees',               _migration_add_color_to_employees),
        ('add_created_by_to_aliases',            _migration_add_created_by_to_aliases),
        ('seed_product_aliases',                 _migration_seed_product_aliases),
        ('create_insights_tables',               _migration_create_insights_tables),
        ('seed_insight_thresholds',              _migration_seed_insight_thresholds),
        ('create_match_corrections',             _migration_create_match_corrections),
        ('create_app_settings_table',            _migration_create_app_settings_table),
        ('add_ical_token_to_employees',          _migration_add_ical_token_to_employees),
        ('add_position_to_shifts',               _migration_add_position_to_shifts),
        ('add_is_trainee_to_employees',          _migration_add_is_trainee_to_employees),
        ('add_is_schedulable_to_employees',      _migration_add_is_schedulable_to_employees),
        ('create_schedule_notes_table',          _migration_create_schedule_notes_table),
        ('create_schedule_checklist_table',      _migration_create_schedule_checklist_table),
        ('assign_curated_employee_colors',       _migration_assign_curated_employee_colors),
        ('create_catalog_identity',               _migration_create_catalog_identity),
        ('create_inventory_locations_and_access', _migration_create_inventory_locations_and_access),
        ('create_inventory_posting_core',          _migration_create_inventory_posting_core),
        ('create_open_set_provenance',             _migration_create_open_set_provenance),
        ('link_inventory_compatibility',            _migration_link_inventory_compatibility),
        ('create_goods_workflows',                   _migration_create_goods_workflows),
        ('add_delivery_provenance',                  _migration_add_delivery_provenance),
        ('create_sale_documents',                    _migration_create_sale_documents),
        ('add_sale_fresh_set_selection',             _migration_add_sale_fresh_set_selection),
        ('create_sale_payments',                      _migration_create_sale_payments),
        ('create_payment_evidence',                    _migration_create_payment_evidence),
        ('create_closing',                             _migration_create_closing),
        ('harden_build4_financial_facts',              _migration_harden_build4_financial_facts),
        ('create_trades',                               _migration_create_trades),
        ('create_insight_runs',                          _migration_create_insight_runs),
        ('availability_period_submissions',             _migration_availability_period_submissions),
        ('create_checkouts', _migration_create_checkouts),
        ('checkout_refunds', _migration_checkout_refunds),
        ('store_events', _migration_store_events),
        ('report_match_choices',                       _migration_report_match_choices),
        ('special_orders',                             _migration_special_orders),
        ('special_order_pickup_and_tender',            _migration_special_order_pickup_and_tender),
        ('checkout_order_notes',                        _migration_checkout_order_notes),
        ('add_actual_end_time_to_shifts',               _migration_add_actual_end_time_to_shifts),
        ('add_inventory_audit_context',                _migration_add_inventory_audit_context),
        ('daily_sales_match_audits',                   _migration_daily_sales_match_audits),
        ('clover_checkouts',                           _migration_clover_checkouts),
        ('checkout_attempt_cny',                       _migration_checkout_attempt_cny),
        ('clover_match_reviews',                       _migration_clover_match_reviews),
        ('claw_machine_location',                      _migration_claw_machine_location),
        ('display_locations',                          _migration_display_locations),
        ('series_owned_by_product',                    _migration_series_owned_by_product),
        ('clover_sends',                               _migration_clover_sends),
        ('sale_line_loose_boxes',                      _migration_sale_line_loose_boxes),
        ('clover_import_failures',                     _migration_clover_import_failures),
        ('payment_refund_business_date',               _migration_payment_refund_business_date),
        ('opening_counts',                             _migration_opening_counts),
        ('report_stock_takes',                         _migration_report_stock_takes),
        ('report_stock_issues',                        _migration_report_stock_issues),
        ('product_created_at',                         _migration_product_created_at),
        ('website_sync',                               _migration_website_sync),
        ('inventory_viewers',                          _migration_inventory_viewers),
        ('stock_losses',                               _migration_stock_losses),
        ('report_stock_moves',                         _migration_report_stock_moves),
        ('report_name_picks',                          _migration_report_name_picks),
        ('add_regular_since_to_employees',             _migration_add_regular_since_to_employees),
        ('add_is_training_to_employees',               _migration_add_is_training_to_employees),
        ('website_items_popcore_id',                   _migration_website_items_popcore_id),
        ('website_prices',                             _migration_website_prices),
        ('design_prices',                              _migration_design_prices),
        ('dex_entries',                                _migration_dex_entries),
        ('dex_entries_website_item',                   _migration_dex_entries_website_item),
        ('dex_entries_ip',                             _migration_dex_entries_ip),
        ('dex_entries_load_key',                       _migration_dex_entries_load_key),
        ('dex_sync',                                   _migration_dex_sync),
        ('product_price_history',                      _migration_product_price_history),
        ('report_lines_from',                          _migration_report_lines_from),
        ('report_sets_opened',                         _migration_report_sets_opened),
        ('dex_listings',                               _migration_dex_listings),
        ('website_order_board',                        _migration_website_order_board),
        ('push_subscriptions',                         _migration_push_subscriptions),
        ('employee_ranks',                             _migration_employee_ranks),
        ('shift_positions_back_and_markham',           _migration_shift_positions_back_and_markham),
        ('watch_list',                                 _migration_watch_list),
        ('staff_discounts',                            _migration_staff_discounts),
        ('display_in_new_goods',                       _migration_display_in_new_goods),
        ('count_sections',                             _migration_count_sections),
        ('count_marks',                                _migration_count_marks),
        ('watch_alerts',                               _migration_watch_alerts),
        ('staff_checkout_until_clover',                _migration_staff_checkout_until_clover),
        ('app_lines_from',                             _migration_app_lines_from),
        ('report_settled_by_counts',                   _migration_report_settled_by_counts),
        ('restock_session_people',                     _migration_restock_session_people),
        ('activity_log',                               _migration_activity_log),
        ('employee_pins',                              _migration_employee_pins),
        ('evening_count_sets',                         _migration_evening_count_sets),
        ('product_stock_counted',                      _migration_product_stock_counted),
        ('quick_sale_stock_by_report',                 _migration_quick_sale_stock_by_report),
        ('stock_moves',                                _migration_stock_moves),
        ('quick_sale_staff_discount_cash',             _migration_quick_sale_staff_discount_cash),
        ('website_order_fill_stores',                  _migration_website_order_fill_stores),
        ('employee_pins_cleared',                      _migration_employee_pins_cleared),
        ('push_subscription_roles',                    _migration_push_subscription_roles),
        ('website_items_store_stock',                  _migration_website_items_store_stock),
        ('website_items_store_sets',                   _migration_website_items_store_sets),
        ('website_order_packed',                       _migration_website_order_packed),
        ('website_order_checks',                       _migration_website_order_checks),
        ('activity_changes',                           _migration_activity_changes),
        ('popmart_prices',                             _migration_popmart_prices),
        ('website_popmart_sale',                       _migration_website_popmart_sale),
    ]


def _migration_report_stock_takes(con, cur):
    # A live store's daily report takes its sales off the floor (owner, 2026-10-29): how much
    # each product's sales on each day already took, so a changed report moves only the difference.
    cur.execute("""CREATE TABLE IF NOT EXISTS report_stock_takes (
        store_id      INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT    NOT NULL,
        product_id    INTEGER NOT NULL REFERENCES products(id),
        taken         INTEGER NOT NULL CHECK (taken >= 0),
        updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (store_id, business_date, product_id)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_stock_takes')")


def _migration_report_stock_issues(con, cur):
    # Every mismatch a live store's daily report finds is kept for managers and admins until a
    # later save settles it or a manager checks it (owner, 2026-10-29). A checked shortfall is
    # already reflected in the floor count, so `checked` keeps it from ever being taken off.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(report_stock_takes)')}
    if 'checked' not in columns:
        cur.execute('ALTER TABLE report_stock_takes ADD COLUMN checked INTEGER NOT NULL DEFAULT 0 CHECK (checked >= 0)')
    cur.execute("""CREATE TABLE IF NOT EXISTS report_stock_issues (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id      INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT    NOT NULL,
        product_id    INTEGER NOT NULL REFERENCES products(id),
        reason        TEXT    NOT NULL CHECK (reason IN ('not_counted', 'not_enough_on_floor',
                                                         'set_size_unknown', 'counted_same_day')),
        quantity      INTEGER NOT NULL CHECK (quantity > 0),
        detail        TEXT,
        status        TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'checked', 'resolved')),
        checked_by    TEXT,
        checked_at    TEXT,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        UNIQUE (store_id, business_date, product_id, reason)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_report_stock_issues_open ON report_stock_issues(status, store_id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_stock_issues')")


def _migration_website_sync(con, cur):
    # popcore.ca takes its stock from POPCORE (owner, 2026-10-25 and 2026-11-01); see website_sync.py.
    # website_items: the website's products and variations as last read or written (linked by POPCORE ID
    # since website_items_popcore_id).
    cur.execute("""CREATE TABLE IF NOT EXISTS website_items (
        wc_id          INTEGER PRIMARY KEY,
        parent_id      INTEGER,
        kind           TEXT    NOT NULL CHECK (kind IN ('simple', 'variable', 'variation', 'other')),
        sku            TEXT    NOT NULL DEFAULT '',
        name           TEXT    NOT NULL DEFAULT '',
        status         TEXT,
        manage_stock   INTEGER NOT NULL DEFAULT 0 CHECK (manage_stock IN (0, 1)),
        stock_quantity INTEGER,
        stock_status   TEXT,
        pickup         TEXT,
        product_id     INTEGER REFERENCES products(id) ON DELETE SET NULL,
        error          TEXT,
        pushed_at      TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_website_items_product ON website_items(product_id)')
    # Paid web orders, kept apart from the stores' sales and closing (owner, 2026-11-01). No names,
    # emails, phones or addresses are kept.
    cur.execute("""CREATE TABLE IF NOT EXISTS website_orders (
        wc_order_id           INTEGER PRIMARY KEY,
        number                TEXT    NOT NULL,
        wc_status             TEXT    NOT NULL,
        paid_at               TEXT,
        modified_at           TEXT,
        total_cents           INTEGER,
        tax_cents             INTEGER,
        payment               TEXT,
        transaction_id        TEXT,
        fulfilment            TEXT,
        pickup_store          TEXT,
        lines                 TEXT    NOT NULL DEFAULT '[]',
        state                 TEXT    NOT NULL CHECK (state IN ('new', 'recorded', 'needs_review', 'cancelled',
                                                               'cancel_failed', 'dismissed')),
        problem               TEXT,
        refunded              INTEGER NOT NULL DEFAULT 0 CHECK (refunded IN (0, 1)),
        store_id              INTEGER REFERENCES stores(id),
        inventory_document_id INTEGER REFERENCES inventory_documents(id),
        reversal_document_id  INTEGER REFERENCES inventory_documents(id),
        dismissed_by          TEXT,
        dismiss_reason        TEXT,
        created_at            TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at            TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_website_orders_state ON website_orders(state)')
    cur.execute("""CREATE TABLE IF NOT EXISTS website_state (
        key   TEXT PRIMARY KEY,
        value TEXT
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_sync')")


def _migration_website_items_popcore_id(con, cur):
    # The website keeps each item's POPCORE ID in its own field, _popcore_id, and its SKU holds barcodes
    # (owner, 2026-11-05 and 2026-11-07), so website items link by that field, never by SKU. The table
    # is only the last catalogue read: the links made by SKU are dropped, and the next read fills it.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_items)')}
    if 'popcore_id' not in columns:
        cur.execute("ALTER TABLE website_items ADD COLUMN popcore_id TEXT NOT NULL DEFAULT ''")
    cur.execute('DELETE FROM website_items')
    cur.execute("DELETE FROM website_state WHERE key='refreshed_at'")
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_items_popcore_id')")


def _migration_website_prices(con, cur):
    # POPCORE writes the website's regular prices too (owner, 2026-11-10); see website_sync.py.
    # website_items keeps each item's regular and sale price as last read or written, and whether its
    # product is in the Daily Shop pool or is a Vault product.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_items)')}
    for name, kind in (('regular_cents', 'INTEGER'), ('sale_cents', 'INTEGER'),
                       ('daily_pool', 'INTEGER NOT NULL DEFAULT 0 CHECK (daily_pool IN (0, 1))'),
                       ('vault', 'INTEGER NOT NULL DEFAULT 0 CHECK (vault IN (0, 1))')):
        if name not in columns:
            cur.execute(f'ALTER TABLE website_items ADD COLUMN {name} {kind}')
    # A manager's OK for a held price change: one per website product (a simple product or a variable
    # parent), for exactly the changes it names (website_sync._ok_key: each item's website price and sale
    # price, and POPCORE's new price).
    cur.execute("""CREATE TABLE IF NOT EXISTS website_price_oks (
        wc_id       INTEGER PRIMARY KEY,
        prices      TEXT    NOT NULL,
        approved_by TEXT    NOT NULL,
        approved_at TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    # Every regular price POPCORE wrote, with the website's price before, so a change can be explained or undone.
    cur.execute("""CREATE TABLE IF NOT EXISTS website_price_writes (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        wc_id       INTEGER NOT NULL,
        popcore_id  TEXT    NOT NULL,
        product_id  INTEGER REFERENCES products(id) ON DELETE SET NULL,
        name        TEXT    NOT NULL DEFAULT '',
        old_cents   INTEGER,
        new_cents   INTEGER NOT NULL,
        approved_by TEXT,
        written_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    # The saved catalogue read holds no prices: the products are read again before anything is written.
    cur.execute('DELETE FROM website_items')
    cur.execute("DELETE FROM website_state WHERE key='refreshed_at'")
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_prices')")


def _migration_design_prices(con, cur):
    # A manager sets confirmed designs' prices in bulk (owner, 2026-11-12: "POPCORE might be better"), and
    # only those go to the website: the price a design is created with only repeats its box's. Each row is
    # a price a manager set for the design itself, on the 确认款价格 Design prices screen or in the design's
    # editor; a design's latest row counts while products.price still holds it (design_prices.py).
    cur.execute("""CREATE TABLE IF NOT EXISTS design_prices (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id     INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        cents          INTEGER NOT NULL CHECK (cents > 0),
        previous_cents INTEGER,
        source         TEXT    NOT NULL CHECK (source IN ('design_prices', 'design_editor')),
        set_by         TEXT    NOT NULL,
        set_at         TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_design_prices_product ON design_prices(product_id, id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('design_prices')")


def _migration_dex_entries(con, cur):
    # 图鉴 Dex: the book of companies, partners, IPs, characters, series, products and designs (owner,
    # 2026-11-12: "The Dex itself lives on POPCORE"; the collector pages stay on popcore.ca, filled from here).
    # One new table and its indexes, nothing else: products and everything the till reads are unchanged, so
    # older code runs on a migrated database. Which kind may sit under which is checked in dex_book.py.
    # A book link never holds a POPCORE item back: removing or deleting the item leaves the entry, unlinked.
    # id is the contract's permanent ref; website_id is the row's number on popcore.ca once known.
    cur.execute("""CREATE TABLE IF NOT EXISTS dex_entries (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        kind         TEXT    NOT NULL CHECK (kind IN ('company', 'partner', 'ip', 'character', 'series', 'product', 'design')),
        parent_id    INTEGER REFERENCES dex_entries(id) ON DELETE SET NULL,
        partner_id   INTEGER REFERENCES dex_entries(id) ON DELETE SET NULL,
        character_id INTEGER REFERENCES dex_entries(id) ON DELETE SET NULL,
        name         TEXT    NOT NULL,
        sort_order   INTEGER NOT NULL DEFAULT 0,
        blind_box    INTEGER CHECK (blind_box IN (0, 1)),
        rarity       TEXT    CHECK (rarity IN ('normal', 'popular', 'secret', 'super_secret', 'special')),
        product_id   INTEGER REFERENCES products(id) ON DELETE SET NULL,
        picture_id   INTEGER,
        picture_url  TEXT,
        thumb_url    TEXT,
        extras       TEXT    NOT NULL DEFAULT '{}',
        website_id   INTEGER,
        version      INTEGER NOT NULL DEFAULT 1,
        sent_version INTEGER NOT NULL DEFAULT 0,
        send_error   TEXT,
        deleted_at   TEXT,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_by   TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_dex_entries_parent ON dex_entries(parent_id, sort_order)')
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_dex_entries_product ON dex_entries(product_id)
                   WHERE product_id IS NOT NULL AND deleted_at IS NULL""")
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_dex_entries_website ON dex_entries(kind, website_id)
                   WHERE website_id IS NOT NULL""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_entries')")


def _migration_dex_entries_website_item(con, cur):
    # 图鉴 Dex load (contract 1.2, 2026-11-13): on popcore.ca a product line and an item figure can carry the same
    # number, so a book product is found by website_id together with website_item (1 = an item figure, 0 = a
    # product line or any other kind). Additive: older code never sets it and gets 0, and the old unique index on
    # (kind, website_id) is replaced by one that includes website_item.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(dex_entries)')}
    if 'website_item' not in columns:
        cur.execute('ALTER TABLE dex_entries ADD COLUMN website_item INTEGER NOT NULL DEFAULT 0 CHECK (website_item IN (0, 1))')
    cur.execute('DROP INDEX IF EXISTS idx_dex_entries_website')
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_dex_entries_website_item
                   ON dex_entries(kind, website_item, website_id) WHERE website_id IS NOT NULL""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_entries_website_item')")


def _migration_dex_entries_ip(con, cur):
    # 图鉴 Dex, contract 1.3 (owner, 2026-11-13): a series with several IPs (POP MART's 15th Anniversary set) stays
    # straight under its company, and each product or design in it names its own IP, so it also shows on that
    # IP's page. One nullable column and its index: older code never sets it and runs on a migrated database.
    # Who may carry it (products and designs with no IP above, naming a live IP) is checked in dex_book.py.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(dex_entries)')}
    if 'ip_id' not in columns:
        cur.execute('ALTER TABLE dex_entries ADD COLUMN ip_id INTEGER REFERENCES dex_entries(id) ON DELETE SET NULL')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_dex_entries_ip ON dex_entries(ip_id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_entries_ip')")


def _migration_dex_entries_load_key(con, cur):
    # 图鉴 Dex load (2026-11-14): an IP the owner's IP list keeps that the website has no row for is made by the load
    # with no website number. load_key records the list row it came from, so a later load run finds it again even
    # after a person renamed it, and leaves it alone. One nullable column; older code never sets it.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(dex_entries)')}
    if 'load_key' not in columns:
        cur.execute('ALTER TABLE dex_entries ADD COLUMN load_key TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_entries_load_key')")


def _migration_dex_sync(con, cur):
    # 图鉴 Dex sync, step 3 (owner, 2026-11-14: "yes build the POPCORE -> popcore.ca sync"; and "the price history
    # chart on popcore.ca should show the price change recorded in POPCORE"). The sync's own switch and last run live
    # in a new small table, apart from the stock sync's website_state. Two nullable columns on dex_entries record the
    # newest design_prices row and the POPCORE ID that the entry's current version carries, so the sender notices a
    # new price or ID by itself (design_prices.py never raises a book version) and raises the version. They start at
    # today's values, so turning on does not raise every linked entry's version. Older code never reads them.
    cur.execute("""CREATE TABLE IF NOT EXISTS dex_sync_state (
        key   TEXT PRIMARY KEY,
        value TEXT
    )""")
    columns = {row[1] for row in cur.execute('PRAGMA table_info(dex_entries)')}
    if 'sync_price_id' not in columns:
        cur.execute('ALTER TABLE dex_entries ADD COLUMN sync_price_id INTEGER')
    if 'sync_popcore_id' not in columns:
        cur.execute('ALTER TABLE dex_entries ADD COLUMN sync_popcore_id TEXT')
    cur.execute("""UPDATE dex_entries SET
                       sync_popcore_id=(SELECT p.sku FROM products p WHERE p.id=dex_entries.product_id),
                       sync_price_id=CASE WHEN kind='design' THEN
                           (SELECT MAX(d.id) FROM design_prices d WHERE d.product_id=dex_entries.product_id) END
                   WHERE product_id IS NOT NULL""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_sync')")


# products.price in cents, or NULL when it holds no number.
_PRICE_CENTS = "CASE WHEN typeof({0}.price) IN ('integer', 'real') THEN CAST(ROUND({0}.price * 100) AS INTEGER) END"


def _migration_product_price_history(con, cur):
    # 价格走势 Price trend for every item (owner, 2026-11-14: "the price history chart on popcore.ca should show
    # the price change recorded in POPCORE"; asked whether POPCORE should record price changes for every item,
    # not only confirmed designs: "Yes, every item"). An item's price is saved from many places (the Products
    # edit, sheet and catalogue imports, scripts), so the database keeps the history itself: one row each time
    # products.price really changes, and an item's first price when it is added. Confirmed designs are left to
    # design_prices, which stays the one history for them. The triggers only write to this table, so older code
    # runs unchanged on a migrated database. No foreign key on purpose: several places count "every table that
    # points at products" to decide whether an item may be removed or merged (inventory_catalog, the Clover merge
    # and master-catalogue scripts), and a price history must never hold an item back. Its rows go with the item
    # instead by the delete trigger; a merge keeps the surviving item's own history and drops the removed one's.
    # The triggers read products.stock_form (create_catalog_identity): without it, wait for a later run.
    if 'stock_form' not in {row[1] for row in cur.execute('PRAGMA table_info(products)')}:
        return
    cur.execute("""CREATE TABLE IF NOT EXISTS product_price_history (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        old_cents  INTEGER,
        new_cents  INTEGER,
        changed_at TEXT    NOT NULL DEFAULT (datetime('now')),
        source     TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_product_price_history_product ON product_price_history(product_id, id)')
    cur.execute(f"""CREATE TRIGGER IF NOT EXISTS products_price_history_update AFTER UPDATE OF price ON products
        WHEN NEW.price IS NOT OLD.price AND NEW.stock_form IS NOT 'confirmed_design'
        BEGIN
            INSERT INTO product_price_history(product_id, old_cents, new_cents, source)
            VALUES (NEW.id, {_PRICE_CENTS.format('OLD')}, {_PRICE_CENTS.format('NEW')}, 'update');
        END""")
    cur.execute(f"""CREATE TRIGGER IF NOT EXISTS products_price_history_insert AFTER INSERT ON products
        WHEN typeof(NEW.price) IN ('integer', 'real') AND NEW.stock_form IS NOT 'confirmed_design'
        BEGIN
            INSERT INTO product_price_history(product_id, old_cents, new_cents, source)
            VALUES (NEW.id, NULL, {_PRICE_CENTS.format('NEW')}, 'insert');
        END""")
    cur.execute("""CREATE TRIGGER IF NOT EXISTS products_price_history_delete AFTER DELETE ON products
        BEGIN
            DELETE FROM product_price_history WHERE product_id = OLD.id;
        END""")
    # A starting point for every item there is today; run again, it adds none for an item that has one.
    cur.execute(f"""INSERT INTO product_price_history(product_id, old_cents, new_cents, source)
        SELECT p.id, NULL, {_PRICE_CENTS.format('p')}, 'start' FROM products p
        WHERE typeof(p.price) IN ('integer', 'real') AND p.stock_form IS NOT 'confirmed_design'
          AND NOT EXISTS (SELECT 1 FROM product_price_history h WHERE h.product_id=p.id)""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('product_price_history')")


def _migration_report_lines_from(con, cur):
    # The daily report moves 入库, 出库, 出店入库, 出display入店 and 出店display by itself (owner, 2026-11-13).
    # Before that those were recorded by hand (盘点 counts, 调拨 Transfer), so the report of an earlier day,
    # read again, must not move them a second time: only reports dated from the day this first runs (the day
    # the change goes live, Toronto time) are read the new way. The date is one row of app_settings
    # (report_lines_from, YYYY-MM-DD); change it there to start on another day.
    from datetime import datetime
    from zoneinfo import ZoneInfo
    cur.execute("INSERT OR IGNORE INTO app_settings(key, value) VALUES ('report_lines_from', ?)",
                (datetime.now(ZoneInfo('America/Toronto')).date().isoformat(),))
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_lines_from')")


def _migration_staff_checkout_until_clover(con, cur):
    # Everyone uses the app now, but a live store's sales still leave stock through the pasted 日报 until its
    # Clover is connected (owner, 2026-11-20), so staff checkout and 补录 wait for Clover there. A database with a
    # live store starts at 'clover'; a new one keeps 'all'. Admins change it in 设置 Settings → 买单 Checkout.
    if cur.execute('SELECT 1 FROM inventory_scope_state WHERE opening_verified=1 LIMIT 1').fetchone():
        cur.execute("INSERT OR IGNORE INTO app_settings(key, value) VALUES ('staff_checkout', 'clover')")
    cur.execute("INSERT INTO _migrations(name) VALUES ('staff_checkout_until_clover')")


def _migration_app_lines_from(con, cur):
    # A 日报 line moves only what the app's own screens (补货, 调拨, 收货, display, 娃娃机) did not already record
    # that day (owner, 2026-11-20). Days already saved had those lines left out by hand, so a re-paste of one
    # must not take them off again: this starts on the day after the latest saved report (today on a new
    # database). One row of app_settings (app_lines_from, YYYY-MM-DD).
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo
    latest = cur.execute('SELECT MAX(date) FROM daily_report_metadata').fetchone()[0]
    start = ((date.fromisoformat(latest) + timedelta(days=1)).isoformat() if latest
             else datetime.now(ZoneInfo('America/Toronto')).date().isoformat())
    cur.execute("INSERT OR IGNORE INTO app_settings(key, value) VALUES ('app_lines_from', ?)", (start,))
    cur.execute("INSERT INTO _migrations(name) VALUES ('app_lines_from')")


def _migration_evening_count_sets(con, cur):
    # 晚盘 at a live store is counted as WeChat writes it (owner, 2026-11-20): whole sets and loose boxes per
    # bestseller for the whole store, display left out; it may be saved again the same night.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(inventory_checks)')}
    for column in ('actual_sets', 'actual_loose', 'updated_at'):
        if column not in columns:
            cur.execute(f'ALTER TABLE inventory_checks ADD COLUMN {column} {"TEXT" if column == "updated_at" else "INTEGER"}')
    cur.execute("INSERT INTO _migrations(name) VALUES ('evening_count_sets')")


def _migration_product_stock_counted(con, cur):
    # 不计库存 (owner, 2026-11-21: "mark these one as reviewed, we are not going to count their stock. and yes we do sell
    # them"): accessories such as 娃衣, 购物袋 and keychains sell at the counter but have no stock count. A sale, a
    # return or the 日报 moves no stock for them and leaves no shortfall notice.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(products)')}
    if 'stock_counted' not in columns:
        cur.execute('ALTER TABLE products ADD COLUMN stock_counted INTEGER NOT NULL DEFAULT 1 CHECK (stock_counted IN (0, 1))')
    cur.execute("INSERT INTO _migrations(name) VALUES ('product_stock_counted')")


def _migration_quick_sale_stock_by_report(con, cur):
    # 记一笔 Quick sale (owner, 2026-11-21: "the stock change only at the end of the day at once after the report has
    # been reviewed"): a quick sale moves no stock, the reviewed 日报 does; and 撤销 marks a sale recorded by mistake.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(checkout_orders)')}
    if 'stock_by_report' not in columns:
        cur.execute('ALTER TABLE checkout_orders ADD COLUMN stock_by_report INTEGER NOT NULL DEFAULT 0 CHECK (stock_by_report IN (0, 1))')
    for column in ('undone_at', 'undone_by', 'undo_reason'):
        if column not in columns:
            cur.execute(f'ALTER TABLE checkout_orders ADD COLUMN {column} TEXT')
    # 审核 (owner, 2026-11-24: "once the 记一笔 is fully built, we dont need the 日报 pasting anymore"): which days'
    # quick sales a manager reviewed in the app; that review saved the day's sales and took them off stock.
    cur.execute("""CREATE TABLE IF NOT EXISTS quick_sale_reviews (
        store_id      INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT    NOT NULL,
        reviewed_by   TEXT    NOT NULL,
        reviewed_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        digest        TEXT    NOT NULL,
        units         INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (store_id, business_date)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('quick_sale_stock_by_report')")


def _migration_stock_moves(con, cur):
    # 移货 Move stock: one way to record any stock move (owner, 2026-11-24); see stock_moves.py.
    import stock_moves
    stock_moves.migrate(cur)
    cur.execute("INSERT INTO _migrations(name) VALUES ('stock_moves')")


def _migration_popmart_prices(con, cur):
    # POP MART 价格 POP MART prices (owner, 2026-11-25, popcore-work#91): POPCORE reads POP MART CA and US every Monday
    # (popmart_prices.py). One row per read and region; the newest good list, one row per POP MART option; and a
    # manager's own match where a product's name differs from POP MART's. Replaces the March scraper's
    # market_prices / scrape_log, which nothing reads any more (left in place, not filled).
    cur.execute("""CREATE TABLE IF NOT EXISTS popmart_reads (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        region      TEXT    NOT NULL CHECK (region IN ('ca', 'us')),
        trigger     TEXT    NOT NULL CHECK (trigger IN ('weekly', 'manual')),
        started_by  TEXT,
        started_at  TEXT    NOT NULL,
        finished_at TEXT,
        status      TEXT    NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'error')),
        products    INTEGER NOT NULL DEFAULT 0,
        options     INTEGER NOT NULL DEFAULT 0,
        error       TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_popmart_reads_region ON popmart_reads(region, id)')
    cur.execute("""CREATE TABLE IF NOT EXISTS popmart_items (
        region       TEXT    NOT NULL CHECK (region IN ('ca', 'us')),
        option_id    TEXT    NOT NULL,
        popmart_id   TEXT    NOT NULL,
        title        TEXT    NOT NULL,
        title_norm   TEXT    NOT NULL,
        option_title TEXT    NOT NULL DEFAULT '',
        price_cents  INTEGER,
        sale_cents   INTEGER,
        in_stock     INTEGER NOT NULL DEFAULT 0 CHECK (in_stock IN (0, 1)),
        read_id      INTEGER NOT NULL REFERENCES popmart_reads(id),
        PRIMARY KEY (region, option_id)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_popmart_items_name ON popmart_items(region, title_norm)')
    cur.execute("""CREATE TABLE IF NOT EXISTS popmart_links (
        product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
        title      TEXT    NOT NULL,
        title_norm TEXT    NOT NULL,
        linked_by  TEXT,
        linked_at  TEXT    NOT NULL
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('popmart_prices')")


def _migration_quick_sale_staff_discount_cash(con, cur):
    # Owner, 2026-11-24 (no 日报 pasting): what the 日报 carried besides sales moves into the app. A quick sale ticked
    # 员工折扣 names the staff member who bought (their monthly uses are counted from it, staff_discounts.py); the
    # manager's 审核 may record the cash counted that day.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(checkout_orders)')}
    if 'staff_discount_employee_id' not in columns:
        cur.execute('ALTER TABLE checkout_orders ADD COLUMN staff_discount_employee_id INTEGER REFERENCES employees(id)')
    columns = {row[1] for row in cur.execute('PRAGMA table_info(quick_sale_reviews)')}
    if 'cash_counted_cents' not in columns:
        cur.execute('ALTER TABLE quick_sale_reviews ADD COLUMN cash_counted_cents INTEGER'
                    ' CHECK (cash_counted_cents IS NULL OR cash_counted_cents >= 0)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('quick_sale_staff_discount_cash')")


def _migration_employee_pins(con, cur):
    # Name + PIN on the shared store computer (owner, 2026-11-20). Gone since 2026-11-26: see
    # `employee_pins_cleared` and docs/daily-use-and-marks.md.
    # Kept so a database from before still migrates the same way; the columns are unused since 2026-11-26.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(employees)')}
    for column, kind in (('pin_hash', 'TEXT'), ('pin_salt', 'TEXT'), ('pin_set_at', 'TEXT'),
                         ('pin_failures', 'INTEGER NOT NULL DEFAULT 0'), ('pin_locked_until', 'TEXT')):
        if column not in columns:
            cur.execute(f'ALTER TABLE employees ADD COLUMN {column} {kind}')
    cur.execute("INSERT INTO _migrations(name) VALUES ('employee_pins')")


def _migration_employee_pins_cleared(con, cur):
    # Owner, 2026-11-26: "PIN not necessary", then "dont need the 谁在操作 on the store computer, we have cameras".
    # The store computer asks nothing, and what was kept of every PIN (hash, salt, wrong tries) is wiped: four
    # digits are found from a hash at once, and they open nothing now.
    cur.execute("""UPDATE employees SET pin_hash=NULL, pin_salt=NULL, pin_set_at=NULL, pin_failures=0,
                       pin_locked_until=NULL""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('employee_pins_cleared')")


def _migration_push_subscription_roles(con, cur):
    # 网站订单 is the store computer's and the admin's (owner, 2026-11-26), so a new web order is pushed only to their
    # devices: each device keeps the role its owner signed in with (push_notifications.py). A device from before
    # this has none until its owner next opens POPCORE.
    if 'role' not in {row[1] for row in cur.execute('PRAGMA table_info(push_subscriptions)')}:
        cur.execute('ALTER TABLE push_subscriptions ADD COLUMN role TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('push_subscription_roles')")


def _migration_website_order_packed(con, cur):
    # 打包好了 Packed on the 网站订单 board (owner, 2026-11-27, popcore-work#139: "shouldnt it be moved to 等快递"): a
    # delivery is in 待打包 until someone presses Packed, then in 等快递 until FleetNow picks it up. POPCORE keeps
    # when (website GMT time, like modified_at) and the name of the account that pressed it; the website only gets a
    # private note. Undo clears both. Nothing is marked for orders from before: they show as not packed.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_orders)')}
    if 'packed_at' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN packed_at TEXT')
    if 'packed_by' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN packed_by TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_order_packed')")


def _migration_website_order_checks(con, cur):
    # 请核对 Check on a web order (owner, 2026-11-27, popcore-work#149: "take the order, but make sure it is flagged"):
    # the boxes POPCORE took that it guessed the shop had sold since its last report, and the sets it brought down to
    # the floor and opened because it had no loose boxes there, as JSON [{product_id, store, why, units}]. NULL when
    # the order needed neither; orders from before are not judged again.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_orders)')}
    if 'checks' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN checks TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_order_checks')")

def _migration_activity_changes(con, cur):
    # What a 动态 line changed (owner, 2026-11-28: "admin should be able to click into there and see exactly what
    # changed"): records before → after and stock moved, as JSON; lines from before keep NULL. See activity_changes.py.
    import activity
    activity.migrate_changes(cur)
    cur.execute("INSERT INTO _migrations(name) VALUES ('activity_changes')")


def _migration_activity_log(con, cur):
    # 动态 Activity: one line per change anyone makes (owner, 2026-11-20); see activity.py.
    import activity
    activity.migrate(cur)
    cur.execute("INSERT INTO _migrations(name) VALUES ('activity_log')")


def _migration_restock_session_people(con, cur):
    # Who started, submitted and finished each 补货 sheet (owner, 2026-11-20: every action leaves a mark).
    # Sheets from before have no names; their picks and receipts keep theirs in the delivery events.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(restock_sessions)')}
    for column in ('created_by', 'submitted_by', 'completed_by'):
        if column not in columns:
            cur.execute(f'ALTER TABLE restock_sessions ADD COLUMN {column} TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('restock_session_people')")


def _migration_report_settled_by_counts(con, cur):
    # A count taken after a report's day already shows that day (owner, 2026-11-20), so the day's sales and stock
    # lines move nothing more at a place counted later. What such a count absorbed is kept apart from what a
    # manager checked: `settled` can go either way, as a re-paste may add or take away sales.
    for table in ('report_stock_takes', 'report_stock_moves'):
        columns = {row[1] for row in cur.execute(f'PRAGMA table_info({table})')}
        if 'settled' not in columns:
            cur.execute(f'ALTER TABLE {table} ADD COLUMN settled INTEGER NOT NULL DEFAULT 0')
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_settled_by_counts')")


def _migration_report_sets_opened(con, cur):
    # A sale (or a line taking boxes off the floor) that the floor's loose boxes cannot cover opens a sealed
    # set of that box by itself (owner, 2026-11-15: Angry Molly, DT Nov 14, "the floor is no box short").
    # Each opening is a report_stock_moves row of section 'set_opened' (one per set, place and day); `covers`
    # is how many of the day's boxes it was opened for, so a sale taken back off the report closes it again.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(report_stock_moves)')}
    if 'covers' not in columns:
        cur.execute('ALTER TABLE report_stock_moves ADD COLUMN covers INTEGER NOT NULL DEFAULT 0 CHECK (covers >= 0)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_sets_opened')")


def _migration_dex_listings(con, cur):
    # 图鉴 Dex step 4: listings for stocked items with no listing on popcore.ca (contract 1.9.6 section 7; owner,
    # 12 Nov 2026: "a listing's name starts from POPCORE and is then the website's"; contract section 10, step 4: the
    # catch-up runs from a preview list the owner approves). One row per POPCORE item a manager approved, with the
    # website's answer once it came. Nothing is sent without a row here, and only while the Dex switch is on. No
    # foreign key on purpose, as product_price_history: the places that count "every table that points at products"
    # before an item may be removed or merged must never be held back by an approval. Its row goes with the item by
    # the trigger instead. Older code never reads this table.
    cur.execute("""CREATE TABLE IF NOT EXISTS dex_listings (
        product_id         INTEGER PRIMARY KEY,
        popcore_id         TEXT    NOT NULL,
        state              TEXT    NOT NULL CHECK (state IN ('approved', 'created', 'completed', 'exists', 'refused', 'error')),
        approved_by        TEXT    NOT NULL,
        approved_at        TEXT    NOT NULL,
        sent_item          TEXT,
        sent_at            TEXT,
        answered_at        TEXT,
        website_product_id INTEGER,
        code               TEXT,
        message            TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_dex_listings_state ON dex_listings(state)')
    cur.execute("""CREATE TRIGGER IF NOT EXISTS dex_listings_product_gone AFTER DELETE ON products
                   BEGIN DELETE FROM dex_listings WHERE product_id=OLD.id; END""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('dex_listings')")


def _migration_website_order_board(con, cur):
    # 网站订单 Web orders board (owner, 2026-11-19: "an account/screen to show all of the delivery order/pickup order,
    # to be on the computer in the store"). Each web order keeps its pickup code, only to find the order when staff
    # type it (never sent to a page), and its delivery facts (the window and service the customer chose, the zone,
    # and FleetNow's number, windows and status) as JSON. Nothing personal. `delivery` stays NULL on orders recorded
    # before this until the sync reads them (website_sync.read_board_facts).
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_orders)')}
    if 'pickup_code' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN pickup_code TEXT')
    if 'delivery' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN delivery TEXT')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_website_orders_pickup_code ON website_orders(pickup_code)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_order_board')")


def _migration_website_order_fill_stores(con, cur):
    # The courier collects a delivery from the store it was filled from (owner, 2026-11-26; popcore-work#121). POPCORE
    # tells the website which store that is in the order's `_popcore_fill_stores` field: "dt", "mk", "dt,mk", or
    # "none" while the order waits for a manager. `fill_stores` is what the website was last told, so the field is
    # written again only when the answer changes (website_sync.tell_fill_stores).
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_orders)')}
    if 'fill_stores' not in columns:
        cur.execute('ALTER TABLE website_orders ADD COLUMN fill_stores TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_order_fill_stores')")


def _migration_website_items_store_stock(con, cur):
    # The website's delivery checkout tells a customer before paying that an order will come from two stores
    # (popcore-work#140). POPCORE writes each linked item's count per live store in its `_popcore_store_stock` field;
    # `store_stock` is that value as the website was last told or last read, so it is written again only when it
    # changes. NULL until then: the next pass writes it on every linked item.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_items)')}
    if 'store_stock' not in columns:
        cur.execute('ALTER TABLE website_items ADD COLUMN store_stock TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_items_store_stock')")


def _migration_website_popmart_sale(con, cur):
    # POP MART sales (owner, 2026-11-30, MarmaladeW/popcore-work#91): an item cheaper here than at POP MART Canada goes on
    # sale on the website, POP MART's price as its regular price and POPCORE's price as its sale price. POPCORE marks such
    # an item `_popcore_popmart_cents` (POP MART's price, in cents); `popmart_sale` is that mark as the website was last
    # told or last read, NULL when the item carries no POP MART sale of POPCORE's. A price write keeps the POP MART price
    # it set in `popmart_cents` (NULL for any other write, and when it ended a POP MART sale).
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_items)')}
    if 'popmart_sale' not in columns:
        cur.execute('ALTER TABLE website_items ADD COLUMN popmart_sale INTEGER')
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_price_writes)')}
    if 'popmart_cents' not in columns:
        cur.execute('ALTER TABLE website_price_writes ADD COLUMN popmart_cents INTEGER')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_popmart_sale')")


def _migration_website_items_store_sets(con, cur):
    # Each count per store is for one order line, so a Single Box and its own Whole Set in one bag could each fit a
    # store and still need the same sealed sets (popcore-work#140). POPCORE writes a blind box's sealed sets per live
    # store, boxes per set and its Whole Set's website item in `_popcore_store_sets`; `store_sets` is that value as the
    # website was last told or last read. NULL until then: the next pass writes it on every linked box with a set.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(website_items)')}
    if 'store_sets' not in columns:
        cur.execute('ALTER TABLE website_items ADD COLUMN store_sets TEXT')
    cur.execute("INSERT INTO _migrations(name) VALUES ('website_items_store_sets')")


def _migration_push_subscriptions(con, cur):
    # Notifications for new web orders (owner, 2026-11-19: "we need our own notification thing"): the browsers and
    # Home Screen apps that asked for them, one row per device, each with its owner's sign-in (push_notifications.py).
    # The push keys of a device are not secrets; POPCORE's own signing key is a file, never in the database.
    cur.execute("""CREATE TABLE IF NOT EXISTS push_subscriptions (
        endpoint     TEXT    PRIMARY KEY,
        auth0_sub    TEXT    NOT NULL,
        p256dh       TEXT    NOT NULL,
        auth         TEXT    NOT NULL,
        failures     INTEGER NOT NULL DEFAULT 0,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        last_sent_at TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_push_subscriptions_sub ON push_subscriptions(auth0_sub)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('push_subscriptions')")


def _migration_employee_ranks(con, cur):
    # Ranks (owner, 2026-11-19): 店长, 副店长, 资深员工, 正式员工, 培训员工 (ranks.py). People already marked 培训中 become
    # 培训员工 and those 转正 become 正式员工; 店长, 副店长 and 资深员工 are picked in Users.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(employees)')}
    if 'rank' not in columns:
        cur.execute("""ALTER TABLE employees ADD COLUMN rank TEXT CHECK (rank IS NULL OR rank IN
                       ('store_manager', 'assistant_manager', 'senior', 'regular', 'trainee'))""")
    cur.execute("UPDATE employees SET rank='trainee' WHERE rank IS NULL AND is_training=1")
    cur.execute("UPDATE employees SET rank='regular' WHERE rank IS NULL AND regular_since IS NOT NULL")
    cur.execute("INSERT INTO _migrations(name) VALUES ('employee_ranks')")


def _migration_shift_positions_back_and_markham(con, cur):
    # Owner, 2026-11-19: the position "End" is now "Back", and Markham's shifts get positions too: Cashier and Sales.
    import json as _json
    cur.execute("UPDATE shifts SET position='Back' WHERE position='End'")
    row = cur.execute("SELECT value FROM app_settings WHERE key='schedule_positions'").fetchone()
    if row is not None:
        try:
            positions = _json.loads(row[0] or '{}')
        except ValueError:
            positions = None
        if isinstance(positions, dict):
            positions = {code: ['Back' if name == 'End' else name for name in names] if isinstance(names, list) else names
                         for code, names in positions.items()}
            positions.setdefault('MK', ['Cashier', 'Sales'])
            cur.execute("UPDATE app_settings SET value=? WHERE key='schedule_positions'",
                        (_json.dumps(positions, ensure_ascii=False),))
    cur.execute("INSERT INTO _migrations(name) VALUES ('shift_positions_back_and_markham')")


def _migration_watch_list(con, cur):
    # 可疑人员 Watch list (owner, 2026-11-19: "upload images of stealers, so everyone can recognize the people that stole
    # from the store ... and we can mark if it is resolved or not"). One row per person, with free-text information,
    # the store (optional) and the date seen; photos are private files under the upload root (watch_list.py), one
    # row each. Managers write; everyone signed in reads.
    cur.execute("""CREATE TABLE IF NOT EXISTS watch_list_entries (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        info         TEXT    NOT NULL,
        store_id     INTEGER REFERENCES stores(id),
        seen_on      TEXT    NOT NULL,
        status       TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
        resolved_at  TEXT,
        resolved_by  TEXT,
        resolve_note TEXT,
        created_by   TEXT    NOT NULL,
        created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_by   TEXT,
        updated_at   TEXT
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS watch_list_photos (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id    INTEGER NOT NULL REFERENCES watch_list_entries(id) ON DELETE CASCADE,
        object_id   TEXT    NOT NULL UNIQUE,
        mime_type   TEXT    NOT NULL CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp')),
        byte_size   INTEGER NOT NULL CHECK (byte_size > 0),
        width       INTEGER NOT NULL,
        height      INTEGER NOT NULL,
        uploaded_by TEXT    NOT NULL,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_watch_list_photos_entry ON watch_list_photos(entry_id, id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('watch_list')")


def _migration_staff_discounts(con, cur):
    # 员工折扣 Staff discounts (owner, 2026-11-19: "each 正式员工 and above have 4 discount per month, we wanna keep
    # track of that"). One row per use record (staff_discounts.py): a 日报 员工折扣 line, keyed by store, day, its text
    # and which copy of that text it is on the day, or one a manager added by hand. `uses` counts its products ("one use
    # is one product"). A row with no person, or that could not be read, waits for a manager; `edited_at` marks a
    # manager's fix, which a re-paste never touches. The names a report writes are remembered once a manager picks
    # the person, so "zm" means that person from then on.
    cur.execute("""CREATE TABLE IF NOT EXISTS staff_discount_uses (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        date           TEXT    NOT NULL,
        store          TEXT    NOT NULL,
        source         TEXT    NOT NULL CHECK (source IN ('report', 'manual')),
        raw_text       TEXT,
        occurrence     INTEGER NOT NULL DEFAULT 1,
        written_name   TEXT,
        employee_id    INTEGER REFERENCES employees(id) ON DELETE SET NULL,
        items          TEXT    NOT NULL DEFAULT '[]',
        uses           INTEGER NOT NULL DEFAULT 0 CHECK (uses >= 0),
        amount_cents   INTEGER CHECK (amount_cents IS NULL OR amount_cents >= 0),
        payment        TEXT,
        readable       INTEGER NOT NULL DEFAULT 1 CHECK (readable IN (0, 1)),
        ignored_reason TEXT,
        request_key    TEXT,
        created_by     TEXT,
        created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
        edited_by      TEXT,
        edited_at      TEXT
    )""")
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_discount_report_line
                   ON staff_discount_uses(store, date, raw_text, occurrence) WHERE source='report'""")
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_discount_request
                   ON staff_discount_uses(request_key) WHERE request_key IS NOT NULL""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_staff_discount_date ON staff_discount_uses(date)')
    cur.execute("""CREATE TABLE IF NOT EXISTS staff_discount_aliases (
        alias_norm  TEXT    PRIMARY KEY,
        alias       TEXT    NOT NULL,
        employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
        created_by  TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('staff_discounts')")


def _migration_count_sections(con, cur):
    # 分区盘点 Section count (owner, 2026-11-20): a live store is counted one section every two weeks.
    # count_section_parts puts each (kind, group) of lines in a section, and each kind's '*' part takes
    # whatever no part names (a new IP), so every line lands in one section (count_sections.py; since
    # 2026-11-30 a group is saved for every kind in the same section, and '*' too). Sections
    # left out of a saved layout are retired, not deleted, so their counts keep their name.
    cur.execute("""CREATE TABLE IF NOT EXISTS count_sections (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id    INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
        name        TEXT    NOT NULL,
        sort_order  INTEGER NOT NULL DEFAULT 0,
        retired_at  TEXT,
        created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_by  TEXT,
        updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS count_section_parts (
        store_id    INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
        kind        TEXT    NOT NULL CHECK (kind IN ('display', 'blind_box', 'design', 'other')),
        group_key   TEXT    NOT NULL,
        section_id  INTEGER NOT NULL REFERENCES count_sections(id) ON DELETE CASCADE,
        PRIMARY KEY (store_id, kind, group_key)
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS count_section_layouts (
        store_id    INTEGER PRIMARY KEY REFERENCES stores(id) ON DELETE RESTRICT,
        version     INTEGER NOT NULL DEFAULT 0,
        updated_by  TEXT,
        updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    # One count of one section: who counted (the manager enters), and the lines it covers, taken when it
    # starts so the list stays put while the count corrects stock; lines found on the shelf are added.
    cur.execute("""CREATE TABLE IF NOT EXISTS section_counts (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id            INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
        section_id          INTEGER NOT NULL REFERENCES count_sections(id) ON DELETE RESTRICT,
        section_name        TEXT    NOT NULL,
        counter_employee_id INTEGER REFERENCES employees(id) ON DELETE SET NULL,
        counter_name        TEXT    NOT NULL,
        business_date       TEXT    NOT NULL,
        started_by          TEXT    NOT NULL,
        started_at          TEXT    NOT NULL DEFAULT (datetime('now')),
        finished_by         TEXT,
        finished_at         TEXT
    )""")
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_section_counts_open
                   ON section_counts(section_id) WHERE finished_at IS NULL""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_section_counts_store ON section_counts(store_id, id)')
    cur.execute("""CREATE TABLE IF NOT EXISTS section_count_lines (
        section_count_id INTEGER NOT NULL REFERENCES section_counts(id) ON DELETE CASCADE,
        location_id      INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
        product_id       INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        card_product_id  INTEGER NOT NULL,
        kind             TEXT    NOT NULL,
        book_quantity    INTEGER NOT NULL,
        added            INTEGER NOT NULL DEFAULT 0 CHECK (added IN (0, 1)),
        PRIMARY KEY (section_count_id, location_id, product_id)
    )""")
    cur.execute("""CREATE TABLE IF NOT EXISTS section_count_saves (
        section_count_id   INTEGER NOT NULL REFERENCES section_counts(id) ON DELETE CASCADE,
        inventory_count_id INTEGER NOT NULL UNIQUE REFERENCES inventory_counts(id) ON DELETE CASCADE,
        PRIMARY KEY (section_count_id, inventory_count_id)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('count_sections')")


def _migration_count_marks(con, cur):
    # 待盘点 Count next time (owner, 2026-11-22: "mark the eevee as need to be counted next time we count"): a manager
    # marks a product at one place of a store; it shows first at that store's next count and closes by itself when a
    # saved count there covers it (count_marks.py). One open mark per product and place; closed marks are kept.
    cur.execute("""CREATE TABLE IF NOT EXISTS count_marks (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id     INTEGER NOT NULL REFERENCES stores(id) ON DELETE RESTRICT,
        location_id  INTEGER NOT NULL REFERENCES inventory_locations(id) ON DELETE RESTRICT,
        product_id   INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        reason       TEXT    NOT NULL,
        source_type  TEXT    CHECK (source_type IN ('report_stock_issue')),
        source_id    INTEGER,
        marked_by    TEXT    NOT NULL,
        marked_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        status       TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'counted', 'removed')),
        closed_by    TEXT,
        closed_at    TEXT,
        count_id     INTEGER REFERENCES inventory_counts(id) ON DELETE SET NULL
    )""")
    cur.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_count_marks_open
                   ON count_marks(location_id, product_id) WHERE status='open'""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_count_marks_store ON count_marks(store_id, status)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_count_marks_source ON count_marks(source_type, source_id)')
    # A section count that starts takes the store's open marks into its lines, from any section.
    columns = {row[1] for row in cur.execute('PRAGMA table_info(section_count_lines)')}
    if 'mark_id' not in columns:
        cur.execute('ALTER TABLE section_count_lines ADD COLUMN mark_id INTEGER REFERENCES count_marks(id) ON DELETE SET NULL')
    cur.execute("INSERT INTO _migrations(name) VALUES ('count_marks')")


def _migration_watch_alerts(con, cur):
    # 异常提醒 Watcher (owner, 2026-11-24: "monitor any abnormal behavior within the app and notify the admin and the
    # manager"; watcher.py). The rules raise one alert per thing they find; a nightly Claude review may add a note or
    # mark a borderline one 'low'. A store's alert is for admins and that store's managers; one with no store is for
    # admins. watch_runs keeps every run, its cost (the daily cap) and exactly what was sent to Anthropic.
    cur.execute("""CREATE TABLE IF NOT EXISTS watch_alerts (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        kind           TEXT    NOT NULL CHECK (kind IN ('stock_loss', 'count_gap', 'cash_gap', 'floor_short',
                                                        'sync_stuck')),
        subject_key    TEXT    NOT NULL,
        store_id       INTEGER REFERENCES stores(id) ON DELETE CASCADE,
        product_id     INTEGER REFERENCES products(id) ON DELETE SET NULL,
        business_date  TEXT,
        facts          TEXT    NOT NULL,
        severity       TEXT    NOT NULL CHECK (severity IN ('high', 'normal')),
        status         TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('pending', 'open', 'checked', 'resolved')),
        verdict        TEXT    CHECK (verdict IS NULL OR verdict IN ('keep', 'low')),
        note_zh        TEXT,
        note_en        TEXT,
        reviewed_at    TEXT,
        pushed_at      TEXT,
        created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at     TEXT    NOT NULL DEFAULT (datetime('now')),
        checked_by     TEXT,
        checked_at     TEXT,
        UNIQUE (kind, subject_key)
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_watch_alerts_status ON watch_alerts(status, store_id)')
    cur.execute("""CREATE TABLE IF NOT EXISTS watch_runs (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        kind           TEXT    NOT NULL CHECK (kind IN ('rules', 'review')),
        business_date  TEXT    NOT NULL,
        started_at     TEXT    NOT NULL DEFAULT (datetime('now')),
        outcome        TEXT    NOT NULL,
        found          INTEGER NOT NULL DEFAULT 0,
        model          TEXT,
        input_tokens   INTEGER,
        output_tokens  INTEGER,
        cost_usd       REAL    NOT NULL DEFAULT 0,
        sent           TEXT,
        summary_zh     TEXT,
        summary_en     TEXT,
        error          TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_watch_runs_day ON watch_runs(kind, business_date)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('watch_alerts')")


def _migration_display_in_new_goods(con, cur):
    # 入display is new pieces put onto display (owner, 2026-11-22: usually from that day's delivery), the same as an
    # 入店 line marked （display）; only 出库入display is upstairs → display. A day already saved while 入display meant
    # upstairs → display must keep that reading when pasted again: its saved line is keyed by what it moves, so the
    # new reading would put that move back and add the pieces as new goods. Those days are the ones with a saved
    # display_stock_in line that wants, moved or checked anything; app_settings display_in_old_days lists them by
    # store code ({"DT": ["2026-11-15", ...]}). Every other day, including the days not pasted yet, reads the new way.
    import json
    days = {}
    for code, day in cur.execute("""SELECT DISTINCT s.code, m.business_date FROM report_stock_moves m
                                    JOIN stores s ON s.id=m.store_id
                                    WHERE m.section='display_stock_in' AND (m.wanted>0 OR m.moved>0 OR m.checked>0)
                                    ORDER BY s.code, m.business_date""").fetchall():
        days.setdefault(code, []).append(day)
    cur.execute("INSERT OR IGNORE INTO app_settings(key, value) VALUES ('display_in_old_days', ?)",
                (json.dumps(days),))
    cur.execute("INSERT INTO _migrations(name) VALUES ('display_in_new_goods')")


def _migration_inventory_viewers(con, cur):
    # Only the workers an admin picks see a store's stock (owner, 2026-11-01). Managers and admins
    # always do; everyone else needs a row here, per store, and nobody starts with one.
    cur.execute("""CREATE TABLE IF NOT EXISTS inventory_viewers (
        auth0_sub  TEXT    NOT NULL,
        store_id   INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
        granted_by TEXT,
        granted_at TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (auth0_sub, store_id)
    )""")
    cur.execute("INSERT INTO _migrations(name) VALUES ('inventory_viewers')")


def _migration_stock_losses(con, cur):
    # 损耗 Loss (owner, 2026-11-03): stock a manager records as broken, stolen, missing or otherwise
    # lost, with the product's price then. Its stock moves through the ledger document; an undo is that
    # document's exact correction.
    cur.execute("""CREATE TABLE IF NOT EXISTS stock_losses (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id           INTEGER NOT NULL REFERENCES stores(id),
        location_id        INTEGER NOT NULL REFERENCES inventory_locations(id),
        product_id         INTEGER NOT NULL REFERENCES products(id),
        quantity           INTEGER NOT NULL CHECK (quantity > 0),
        unit               TEXT    NOT NULL,
        reason             TEXT    NOT NULL CHECK (reason IN ('broken','stolen','missing','other')),
        note               TEXT,
        unit_price         REAL,
        business_date      TEXT    NOT NULL,
        document_id        INTEGER REFERENCES inventory_documents(id),
        actor_sub          TEXT    NOT NULL,
        created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
        undo_document_id   INTEGER REFERENCES inventory_documents(id),
        undone_by          TEXT,
        undone_at          TEXT
    )""")
    cur.execute('CREATE INDEX IF NOT EXISTS idx_stock_losses_store_date ON stock_losses(store_id, business_date)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('stock_losses')")


def _migration_report_stock_moves(con, cur):
    # A live store's daily report moves its stock lines too (owner, 2026-11-03): each line of a day
    # (出库入店, 入店, 出店, 卖display, 拆display, 入display, 娃娃机) as what it should move (`wanted`),
    # what it already moved and what a manager checked, so a re-pasted day moves only the difference.
    # A line is one source balance and/or one destination balance; `ratio` destination units arrive
    # per source unit (a sealed set opened onto the floor as its boxes).
    cur.execute("""CREATE TABLE IF NOT EXISTS report_stock_moves (
        store_id         INTEGER NOT NULL REFERENCES stores(id),
        business_date    TEXT    NOT NULL,
        line_key         TEXT    NOT NULL,
        section          TEXT    NOT NULL,
        kind             TEXT    NOT NULL CHECK (kind IN ('receipt', 'move', 'consume', 'correction')),
        from_product_id  INTEGER REFERENCES products(id),
        from_location_id INTEGER REFERENCES inventory_locations(id),
        to_product_id    INTEGER REFERENCES products(id),
        to_location_id   INTEGER REFERENCES inventory_locations(id),
        ratio            INTEGER NOT NULL DEFAULT 1 CHECK (ratio >= 1),
        wanted           INTEGER NOT NULL DEFAULT 0 CHECK (wanted >= 0),
        moved            INTEGER NOT NULL DEFAULT 0 CHECK (moved >= 0),
        checked          INTEGER NOT NULL DEFAULT 0,
        posts            INTEGER NOT NULL DEFAULT 0 CHECK (posts >= 0),
        raw              TEXT    NOT NULL DEFAULT '',
        updated_at       TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (store_id, business_date, line_key),
        CHECK (from_location_id IS NOT NULL OR to_location_id IS NOT NULL)
    )""")
    # A line that could not move all of it is a notice like a sale the floor could not take.
    # SQLite cannot widen a CHECK in place, so the notices table is rebuilt with the new reason.
    cur.execute("""CREATE TABLE report_stock_issues_new (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        store_id      INTEGER NOT NULL REFERENCES stores(id),
        business_date TEXT    NOT NULL,
        product_id    INTEGER NOT NULL REFERENCES products(id),
        reason        TEXT    NOT NULL CHECK (reason IN ('not_counted', 'not_enough_on_floor',
                                                         'set_size_unknown', 'counted_same_day', 'move_short')),
        quantity      INTEGER NOT NULL CHECK (quantity > 0),
        detail        TEXT,
        status        TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'checked', 'resolved')),
        checked_by    TEXT,
        checked_at    TEXT,
        created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
        UNIQUE (store_id, business_date, product_id, reason)
    )""")
    cur.execute('INSERT INTO report_stock_issues_new SELECT * FROM report_stock_issues')
    cur.execute('DROP TABLE report_stock_issues')
    cur.execute('ALTER TABLE report_stock_issues_new RENAME TO report_stock_issues')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_report_stock_issues_open ON report_stock_issues(status, store_id)')
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_stock_moves')")


def _migration_report_name_picks(con, cur):
    # 名称记忆 Name picks (owner, 2026-11-03): a manager tells POPCORE once which product a report name
    # means. A pick confirms a line by itself only where a manager confirmed it: the same store and
    # section (and display), with the product unchanged. Anywhere else the paste asks again with it picked.
    from matcher import report_match_key  # local import, as in the jizhanming migration
    for column in ('raw_name', 'note', 'picked_by', 'picked_at'):
        cur.execute(f'ALTER TABLE report_match_choices ADD COLUMN {column} TEXT')
    cur.execute("""CREATE TABLE report_match_situations (
        name_key     TEXT    NOT NULL,
        note_key     TEXT    NOT NULL,
        product_id   INTEGER NOT NULL,
        store_id     INTEGER NOT NULL REFERENCES stores(id),
        section      TEXT    NOT NULL,
        display      INTEGER NOT NULL DEFAULT 0 CHECK (display IN (0, 1)),
        confirmed_by TEXT,
        confirmed_at TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (name_key, note_key, product_id, store_id, section, display),
        FOREIGN KEY (name_key, note_key, product_id)
            REFERENCES report_match_choices(name_key, note_key, product_id) ON DELETE CASCADE
    )""")
    # The names in each store's latest paste of a day that no exact catalog name confirmed, for the page.
    cur.execute("""CREATE TABLE report_name_log (
        store_id         INTEGER NOT NULL REFERENCES stores(id),
        report_date      TEXT    NOT NULL,
        name_key         TEXT    NOT NULL,
        note_key         TEXT    NOT NULL,
        section          TEXT    NOT NULL,
        display          INTEGER NOT NULL DEFAULT 0 CHECK (display IN (0, 1)),
        position         INTEGER NOT NULL,
        raw_name         TEXT    NOT NULL,
        note             TEXT    NOT NULL DEFAULT '',
        qty              INTEGER NOT NULL DEFAULT 0,
        box_size         INTEGER,
        loose_qty        INTEGER NOT NULL DEFAULT 0,
        guess_product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
        parsed_by        TEXT,
        parsed_at        TEXT    NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (store_id, report_date, name_key, note_key, section, display)
    )""")
    # Names a manager set aside (an outfit, a one-off order): the page stops listing them; pastes still ask.
    cur.execute("""CREATE TABLE report_name_dismissals (
        name_key     TEXT NOT NULL,
        note_key     TEXT NOT NULL,
        dismissed_by TEXT,
        dismissed_at TEXT NOT NULL DEFAULT (datetime('now')),
        PRIMARY KEY (name_key, note_key)
    )""")
    # Earlier picks were 卡机/随手记 only and kept no store: a saved report line with the same name, note
    # and product shows where each one was confirmed. A name with two products stays disputed.
    stores = {row[1]: row[0] for row in cur.execute('SELECT id, code FROM stores')}
    picks = {(row[0], row[1]): row[2] for row in cur.execute(
        """SELECT name_key, note_key, MIN(product_id) FROM report_match_choices
           GROUP BY name_key, note_key HAVING COUNT(*) = 1""")}
    for product_id, store, raw_name, notes, qty_pos, qty_cash in cur.execute(
            'SELECT product_id, store, raw_name, notes, qty_pos, qty_cash FROM daily_sales').fetchall():
        key = report_match_key(raw_name or '', notes or '')
        if picks.get(key) != product_id or store not in stores:
            continue
        cur.execute("""UPDATE report_match_choices SET raw_name=?, note=? WHERE name_key=? AND note_key=?
                       AND raw_name IS NULL""", ((raw_name or '').strip(), (notes or '').strip(), *key))
        for section, qty in (('pos', qty_pos), ('cash', qty_cash)):
            if qty:
                cur.execute("""INSERT OR IGNORE INTO report_match_situations
                    (name_key, note_key, product_id, store_id, section) VALUES (?, ?, ?, ?, ?)""",
                    (*key, product_id, stores[store], section))
    cur.execute("INSERT INTO _migrations(name) VALUES ('report_name_picks')")


def _run_migrations(con, cur):
    for name, fn in _get_migrations():
        cur.execute('SELECT 1 FROM _migrations WHERE name = ?', (name,))
        if cur.fetchone():
            continue
        # One transaction per migration, so its changes and its _migrations row commit or roll back
        # together. IMMEDIATE takes the write lock first: another process migrating the same database
        # waits here, then finds the row and skips. (Older migrations that BEGIN themselves or use
        # executescript commit early; they are atomic or idempotent on their own.)
        con.commit()
        cur.execute('BEGIN IMMEDIATE')
        try:
            cur.execute('SELECT 1 FROM _migrations WHERE name = ?', (name,))
            if not cur.fetchone():
                fn(con, cur)
            con.commit()
        except Exception:
            con.rollback()
            raise


def migrate_db():
    """Create tables and add new columns if they don't exist yet (safe to re-run)."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA foreign_keys = ON')
    cur = con.cursor()

    cur.executescript('''
        CREATE TABLE IF NOT EXISTS products (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            sku          TEXT UNIQUE,
            name_cn_en   TEXT,
            jizhanming   TEXT,
            price        REAL,
            ip_series    TEXT,
            product_type TEXT,
            brand        TEXT,
            release_date TEXT,
            edition_size TEXT,
            channel      TEXT,
            hidden       TEXT,
            style_notes  TEXT,
            notes        TEXT DEFAULT '',
            search_blob  TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_products_sku ON products(sku);
    ''')

    cur.execute("PRAGMA table_info(products)")
    existing = {r['name'] for r in cur.fetchall()}

    new_cols = [
        ('notes',             "TEXT    NOT NULL DEFAULT ''"),
        ('boxes_per_dan',     'INTEGER'),
        ('hidden_count',      "TEXT    NOT NULL DEFAULT '0'"),
        ('hidden_has_small',  'INTEGER NOT NULL DEFAULT 0'),
        ('hidden_has_large',  'INTEGER NOT NULL DEFAULT 0'),
        ('hidden_prob_small', "TEXT    NOT NULL DEFAULT ''"),
        ('hidden_prob_large', "TEXT    NOT NULL DEFAULT ''"),
        ('is_bestseller',     'INTEGER NOT NULL DEFAULT 0'),
        # Clover is the product master: its item ID (once the API is connected) and official name.
        ('clover_item_id',    'TEXT'),
        ('clover_item_name',  'TEXT'),
    ]
    for col, defn in new_cols:
        if col not in existing:
            cur.execute(f'ALTER TABLE products ADD COLUMN {col} {defn}')
    cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_products_clover_item_id '
                'ON products(clover_item_id) WHERE clover_item_id IS NOT NULL')
    cur.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_products_clover_item_name '
                'ON products(clover_item_name) WHERE clover_item_name IS NOT NULL')

    # Add claw_qty to stock table if missing.
    cur.execute("PRAGMA table_info(stock)")
    stock_cols = {r['name'] for r in cur.fetchall()}
    if 'claw_dan' not in stock_cols and 'claw_qty' not in stock_cols:
        try:
            cur.execute('ALTER TABLE stock ADD COLUMN claw_qty INTEGER NOT NULL DEFAULT 0')
        except Exception:
            pass

    cur.executescript('''
        CREATE TABLE IF NOT EXISTS hidden_images (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            image_type TEXT    NOT NULL DEFAULT 'general',
            filename   TEXT    NOT NULL,
            created_at TEXT    DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_hidden_imgs_pid ON hidden_images(product_id);
        CREATE TABLE IF NOT EXISTS stock (
            product_id   INTEGER PRIMARY KEY REFERENCES products(id),
            upstairs_qty INTEGER NOT NULL DEFAULT 0,
            instore_qty  INTEGER NOT NULL DEFAULT 0,
            claw_qty     INTEGER NOT NULL DEFAULT 0,
            last_updated TEXT,
            notes        TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS stock_transactions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            txn_type   TEXT NOT NULL,
            qty        INTEGER NOT NULL,
            location   TEXT,
            date       TEXT NOT NULL,
            notes      TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS daily_sales (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id),
            date       TEXT NOT NULL,
            qty_sold   INTEGER NOT NULL DEFAULT 0,
            notes      TEXT DEFAULT '',
            created_at TEXT DEFAULT (datetime('now')),
            UNIQUE(product_id, date)
        );
        CREATE INDEX IF NOT EXISTS idx_daily_sales_date ON daily_sales(date);
        CREATE INDEX IF NOT EXISTS idx_daily_sales_pid  ON daily_sales(product_id);
    ''')

    # Add qty_pos / qty_cash to daily_sales if not yet present
    cur.execute("PRAGMA table_info(daily_sales)")
    ds_cols = {r['name'] for r in cur.fetchall()}
    if 'qty_pos' not in ds_cols:
        cur.execute('ALTER TABLE daily_sales ADD COLUMN qty_pos  INTEGER NOT NULL DEFAULT 0')
    if 'qty_cash' not in ds_cols:
        cur.execute('ALTER TABLE daily_sales ADD COLUMN qty_cash INTEGER NOT NULL DEFAULT 0')
        # Backfill: treat existing qty_sold as qty_cash for all legacy rows
        cur.execute('UPDATE daily_sales SET qty_cash = qty_sold WHERE qty_sold > 0')
    if 'store' not in ds_cols:
        cur.execute("ALTER TABLE daily_sales ADD COLUMN store TEXT NOT NULL DEFAULT 'DT'")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_ds_store ON daily_sales(store)")

    # ── Stock column renames: *_dan → *_qty ────────────────────────────────
    cur.execute("PRAGMA table_info(stock)")
    stock_col_names = {r['name'] for r in cur.fetchall()}

    if 'upstairs_dan' in stock_col_names:
        cur.execute('ALTER TABLE stock RENAME COLUMN upstairs_dan TO upstairs_qty')
    if 'instore_dan' in stock_col_names:
        cur.execute('ALTER TABLE stock RENAME COLUMN instore_dan TO instore_qty')
    if 'claw_dan' in stock_col_names:
        cur.execute('ALTER TABLE stock RENAME COLUMN claw_dan TO claw_qty')

    cur.execute("PRAGMA table_info(stock_transactions)")
    txn_col_names = {r['name'] for r in cur.fetchall()}
    if 'dan_qty' in txn_col_names:
        cur.execute('ALTER TABLE stock_transactions RENAME COLUMN dan_qty TO qty')

    # ── Data migration: convert blind-box stock from 端 → 盒 ───────────────
    cur.execute('''
        CREATE TABLE IF NOT EXISTS _migrations (
            name TEXT PRIMARY KEY,
            applied_at TEXT DEFAULT (datetime('now'))
        )
    ''')
    # Merge '盲盒毛绒' and '盲盒Figure' into '盲盒' once (before the stock conversion below reads 盲盒);
    # recorded, so a type a manager sets later is never rewritten by a restart.
    cur.execute("SELECT 1 FROM _migrations WHERE name='merge_blind_box_product_types'")
    if not cur.fetchone():
        cur.execute("UPDATE products SET product_type = '盲盒' WHERE product_type IN ('盲盒毛绒', '盲盒Figure')")
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('merge_blind_box_product_types')")
    cur.execute("SELECT 1 FROM _migrations WHERE name='blind_box_stock_to_he'")
    if not cur.fetchone():
        cur.execute('''
            UPDATE stock SET
                upstairs_qty = upstairs_qty * p.boxes_per_dan,
                instore_qty  = instore_qty  * p.boxes_per_dan,
                claw_qty     = claw_qty     * p.boxes_per_dan
            FROM products p
            WHERE stock.product_id = p.id
              AND p.product_type = '盲盒'
              AND p.boxes_per_dan IS NOT NULL
              AND p.boxes_per_dan > 0
        ''')
        cur.execute('''
            UPDATE stock_transactions SET qty = qty * p.boxes_per_dan
            FROM products p
            WHERE stock_transactions.product_id = p.id
              AND p.product_type = '盲盒'
              AND p.boxes_per_dan IS NOT NULL
              AND p.boxes_per_dan > 0
        ''')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('blind_box_stock_to_he')")

    # ── daily_sales: widen UNIQUE to (product_id, date, store) ────────────
    cur.execute("SELECT 1 FROM _migrations WHERE name='daily_sales_unique_add_store'")
    if not cur.fetchone():
        cur.execute('PRAGMA foreign_keys = OFF')
        cur.execute('DROP TABLE IF EXISTS daily_sales_new')
        cur.execute('''
            CREATE TABLE daily_sales_new (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL REFERENCES products(id),
                date       TEXT    NOT NULL,
                qty_sold   INTEGER NOT NULL DEFAULT 0,
                notes      TEXT    DEFAULT '',
                created_at TEXT    DEFAULT (datetime('now')),
                qty_pos    INTEGER NOT NULL DEFAULT 0,
                qty_cash   INTEGER NOT NULL DEFAULT 0,
                store      TEXT    NOT NULL DEFAULT 'DT',
                UNIQUE(product_id, date, store)
            )
        ''')
        cur.execute('INSERT INTO daily_sales_new SELECT * FROM daily_sales')
        cur.execute('DROP TABLE daily_sales')
        cur.execute('ALTER TABLE daily_sales_new RENAME TO daily_sales')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_daily_sales_date ON daily_sales(date)')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_daily_sales_pid  ON daily_sales(product_id)')
        cur.execute('CREATE INDEX IF NOT EXISTS idx_ds_store ON daily_sales(store)')
        con.commit()
        cur.execute('PRAGMA foreign_keys = ON')
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('daily_sales_unique_add_store')")
        con.commit()

    # ── daily_sales: per-channel quantities, price snapshot, raw input ──────
    # (added AFTER the unique-key rebuild so fresh-DB SELECT * copies line up)
    cur.execute("PRAGMA table_info(daily_sales)")
    ds_cols_v2 = {r['name'] for r in cur.fetchall()}
    for col, defn in (
        ('qty_claw',     "INTEGER NOT NULL DEFAULT 0"),
        ('qty_display',  "INTEGER NOT NULL DEFAULT 0"),
        ('qty_employee', "INTEGER NOT NULL DEFAULT 0"),
        ('unit_price',   "REAL"),
        ('raw_name',     "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in ds_cols_v2:
            cur.execute(f'ALTER TABLE daily_sales ADD COLUMN {col} {defn}')

    # One-time backfill: rows whose notes are exactly the old channel tag were
    # display/claw/employee sales stored in qty_pos — move them to their column.
    cur.execute("SELECT 1 FROM _migrations WHERE name='split_channel_columns_backfill'")
    if not cur.fetchone():
        for tag, col in (('display_sold', 'qty_display'),
                         ('claw_machine', 'qty_claw'),
                         ('employee_discount', 'qty_employee')):
            cur.execute(f'''
                UPDATE daily_sales
                SET {col} = qty_pos, qty_pos = 0
                WHERE notes = ? AND qty_pos > 0 AND {col} = 0
            ''', (tag,))
        cur.execute("INSERT OR IGNORE INTO _migrations (name) VALUES ('split_channel_columns_backfill')")

    # Report cash is physical cash only; qty_cash remains legacy non-POS units.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS daily_report_metadata (
            date TEXT NOT NULL,
            store TEXT NOT NULL,
            cash_actual_cents INTEGER CHECK(cash_actual_cents >= 0),
            cash_expected_cents INTEGER CHECK(cash_expected_cents >= 0),
            employee_discounts TEXT NOT NULL DEFAULT '[]',
            display_sales TEXT NOT NULL DEFAULT '[]',
            claw_prizes TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY(date, store)
        )
    """)

    report_columns = {row[1] for row in cur.execute('PRAGMA table_info(daily_report_metadata)')}
    for column in ('cash_exchanges', 'claw_stock_in', 'display_stock_in', 'display_stock_out', 'store_transfers'):
        if column not in report_columns:
            cur.execute(f"ALTER TABLE daily_report_metadata ADD COLUMN {column} TEXT NOT NULL DEFAULT '[]'")

    # ── Product and section aliases ─────────────────────────────────────────
    # (POP MART prices live in popmart_* tables, _migration_popmart_prices; the March scraper's market_prices and
    # scrape_log are no longer created.)
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS product_aliases (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            alias      TEXT    NOT NULL,
            alias_norm TEXT    NOT NULL,
            created_at TEXT    DEFAULT (datetime('now'))
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_aliases_norm ON product_aliases(alias_norm);
        -- Product search reads each product's aliases; without this every search scans the whole table per product.
        CREATE INDEX IF NOT EXISTS idx_aliases_product ON product_aliases(product_id);

        CREATE TABLE IF NOT EXISTS section_aliases (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            alias_norm   TEXT    NOT NULL UNIQUE,
            section_type TEXT    NOT NULL,
            created_at   TEXT    DEFAULT (datetime('now'))
        );
    ''')

    # ── Restock & evening inventory tables ─────────────────────────────────
    # Remove UNIQUE constraint on restock_sessions.date (allow multiple sessions per day)
    cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='restock_sessions'")
    _ddl_row = cur.fetchone()
    if _ddl_row:
        _ddl = _ddl_row['sql'] if hasattr(_ddl_row, 'keys') else _ddl_row[0]
        if 'UNIQUE' in _ddl and 'date' in _ddl:
            cur.execute('PRAGMA foreign_keys = OFF')
            cur.execute('DROP TABLE IF EXISTS restock_sessions_new')
            cur.execute('''
                CREATE TABLE restock_sessions_new (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    date         TEXT    NOT NULL,
                    status       TEXT    NOT NULL DEFAULT 'pending',
                    created_at   TEXT    DEFAULT (datetime('now')),
                    submitted_at TEXT,
                    completed_at TEXT
                )
            ''')
            cur.execute('INSERT INTO restock_sessions_new SELECT * FROM restock_sessions')
            cur.execute('DROP TABLE restock_sessions')
            cur.execute('ALTER TABLE restock_sessions_new RENAME TO restock_sessions')
            con.commit()
            cur.execute('PRAGMA foreign_keys = ON')

    cur.executescript('''
        CREATE TABLE IF NOT EXISTS restock_sessions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            date         TEXT    NOT NULL,
            status       TEXT    NOT NULL DEFAULT 'pending',
            created_at   TEXT    DEFAULT (datetime('now')),
            submitted_at TEXT,
            completed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS restock_items (
            id                       INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id               INTEGER NOT NULL REFERENCES restock_sessions(id),
            product_id               INTEGER NOT NULL REFERENCES products(id),
            requested_qty            INTEGER NOT NULL,
            warehouse_stock_snapshot INTEGER NOT NULL DEFAULT 0,
            found_qty                INTEGER,
            pick_status              TEXT    NOT NULL DEFAULT 'pending',
            created_by               INTEGER,
            UNIQUE(session_id, product_id)
        );
        CREATE INDEX IF NOT EXISTS idx_ri_session ON restock_items(session_id);

        CREATE TABLE IF NOT EXISTS stock_movements (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id    INTEGER NOT NULL REFERENCES products(id),
            session_id    INTEGER REFERENCES restock_sessions(id),
            movement_type TEXT    NOT NULL,
            qty_change    INTEGER NOT NULL,
            location      TEXT    NOT NULL,
            created_at    TEXT    DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_sm_product ON stock_movements(product_id);

        CREATE TABLE IF NOT EXISTS inventory_checks (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            date            TEXT    NOT NULL,
            product_id      INTEGER NOT NULL REFERENCES products(id),
            theoretical_qty INTEGER NOT NULL,
            actual_qty      INTEGER NOT NULL,
            discrepancy     INTEGER NOT NULL,
            base_check_date TEXT    NOT NULL,
            created_by      INTEGER,
            created_at      TEXT    DEFAULT (datetime('now')),
            UNIQUE(date, product_id)
        );
    ''')

    # ── Shift scheduling tables ─────────────────────────────────────────────
    cur.executescript('''
        CREATE TABLE IF NOT EXISTS employees (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            auth0_id   TEXT UNIQUE NOT NULL,
            name       TEXT NOT NULL DEFAULT '',
            email      TEXT DEFAULT '',
            is_active  INTEGER NOT NULL DEFAULT 1,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS availability (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
            date        TEXT NOT NULL,
            start_time  TEXT NOT NULL,
            end_time    TEXT NOT NULL,
            notes       TEXT DEFAULT '',
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now')),
            UNIQUE(employee_id, date)
        );
        CREATE INDEX IF NOT EXISTS idx_availability_date ON availability(date);

        CREATE TABLE IF NOT EXISTS shifts (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
            date        TEXT NOT NULL,
            start_time  TEXT NOT NULL,
            end_time    TEXT NOT NULL,
            assigned_by TEXT NOT NULL,
            notes       TEXT DEFAULT '',
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now')),
            UNIQUE(employee_id, date)
        );
        CREATE INDEX IF NOT EXISTS idx_shifts_date     ON shifts(date);
        CREATE INDEX IF NOT EXISTS idx_shifts_employee ON shifts(employee_id);
    ''')

    _run_migrations(con, cur)

    cur.execute('''
        CREATE TABLE IF NOT EXISTS schedule_attendance (
            employee_id   INTEGER NOT NULL REFERENCES employees(id),
            business_date TEXT NOT NULL,
            store_id      INTEGER NOT NULL REFERENCES stores(id),
            shift_id      INTEGER REFERENCES shifts(id) ON DELETE SET NULL,
            punched_in_at TEXT NOT NULL,
            PRIMARY KEY (employee_id, business_date)
        )
    ''')

    # ── products.sheet_ref: learned stable key to the Google Sheet's 编号 ────
    # Added after _run_migrations so the legacy products-table rebuild
    # (drop_dan_per_xiang_column) can never drop it.
    cur.execute("PRAGMA table_info(products)")
    if 'sheet_ref' not in {r['name'] for r in cur.fetchall()}:
        cur.execute("ALTER TABLE products ADD COLUMN sheet_ref TEXT")
    cur.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_products_sheet_ref
        ON products(sheet_ref) WHERE sheet_ref IS NOT NULL AND sheet_ref != ''
    ''')

    con.commit()
    con.close()
