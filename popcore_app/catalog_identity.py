"""Explicit product identity, barcode, and fixed pack-conversion rules."""
import json
import sqlite3
import unicodedata

from validation import read_int


FORMS_TO_UNITS = {
    'random_box': 'box',
    'sealed_set': 'set',
    'confirmed_design': 'piece',
    'ordinary': 'piece',
}
IDENTITY_STATUSES = {'unverified', 'verified'}
BARCODE_KINDS = {'manufacturer', 'internal'}
BARCODE_PURPOSES = {'receive', 'move', 'confirmed'}


class CatalogConflict(ValueError):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def qualifies_for_fresh_set(quantity, set_size):
    quantity = read_int(quantity, 'quantity', minimum=0)
    set_size = read_int(set_size, 'set_size', minimum=1)
    return quantity * 2 > set_size

def receipt_units(boxes_per_pack, pack_count):
    boxes_per_pack = read_int(boxes_per_pack, 'boxes_per_pack', minimum=1)
    pack_count = read_int(pack_count, 'pack_count', minimum=1)
    return read_int(boxes_per_pack * pack_count, 'total_boxes', minimum=1)


def _product(con, product_id):
    row = con.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    if row is None:
        raise ValueError('product_id does not identify a product')
    return dict(row)


def _table_exists(con, name):
    return con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _has_product_reference(con, product_id):
    checks = (
        ('stock', 'product_id', 'upstairs_qty != 0 OR instore_qty != 0 OR claw_qty != 0'),
        ('stock_transactions', 'product_id', None),
        ('stock_movements', 'product_id', None),
        ('daily_sales', 'product_id', None),
        ('restock_items', 'product_id', None),
        ('inventory_checks', 'product_id', None),
        ('inventory_document_lines', 'product_id', None),
        ('trade_units', 'design_product_id', None),
        ('sale_lines', 'product_id', None),
        ('sale_lines', 'fresh_set_product_id', None),
    )
    for table, column, extra in checks:
        if not _table_exists(con, table):
            continue
        where = f'{column} = ?'
        if extra:
            where += f' AND ({extra})'
        if con.execute(f'SELECT 1 FROM {table} WHERE {where} LIMIT 1',
                       (product_id,)).fetchone():
            return True
    if _table_exists(con, 'checkout_orders'):
        # ponytail: scan open snapshots on identity edits; normalize lines if this becomes slow.
        for row in con.execute("SELECT payload FROM checkout_orders WHERE status='open'"):
            if any(product_id in (line['product_id'], line['fresh_set_product_id'])
                   for line in json.loads(row['payload'])['lines']):
                return True
    return False


def normalize_design_name(value):
    return unicodedata.normalize('NFKC', ' '.join(value.split())).casefold()


# Owner, 2026-11-09: the 记账名 can stay Chinese, the official name cannot. A design's name keeps the tags staff
# write (隐藏 finds secrets in a report paste; 旧版 / 特别色 mark another Dex edition, owner 2026-11-17), and its
# official name carries their English words instead.
_EDITION_TAGS = (('旧版', 'Original'), ('特别色', 'Special Color'))


def official_design_label(design):
    """A design's name as its official name reads it: 隐藏 X → X (Secret), 旧版 X → X (Original),
    特别色 X → X (Special Color), X异色 → X (Different Colour), full-width brackets → plain ones."""
    label = ' '.join(design.replace('（', ' (').replace('）', ')').split()).replace('( ', '(')
    if label.startswith('隐藏'):
        label = label[len('隐藏'):].strip()
        return label if 'secret' in label.casefold() else f'{label} (Secret)'.strip()
    for tag, word in _EDITION_TAGS:
        if label.startswith(tag):
            return f'{label[len(tag):].strip()} ({word})'
    if label.endswith('异色'):
        return f"{label[:-len('异色')].strip()} (Different Colour)"
    return label


def product_alias_text_sql(alias='p'):
    """SQL for every saved alias of one product (legacy shop names kept by merges)."""
    return (f"COALESCE((SELECT group_concat(a.alias, ' ') FROM product_aliases a "
            f"WHERE a.product_id={alias}.id), '')")


def product_search_text_sql(alias='p'):
    """SQL for one product's lowercase search text, read live so it never goes stale.

    Covers SKU, shop name (记账名), product name, the stored search_blob (brand,
    type, series text), design and series names, and every saved alias.
    """
    p = alias
    return ("LOWER(" + " || ' ' || ".join([
        f"COALESCE({p}.sku,'')", f"COALESCE({p}.jizhanming,'')", f"COALESCE({p}.name_cn_en,'')",
        f"COALESCE({p}.search_blob,'')", f"COALESCE({p}.design_name,'')",
        f"COALESCE((SELECT s.name FROM product_series s WHERE s.id={p}.series_id),'')",
        product_alias_text_sql(p),
    ]) + ")")


def _validate_identity(con, product):
    status = product.get('identity_status') or 'unverified'
    form = product.get('stock_form')
    unit = product.get('stock_unit')
    design_name = (product.get('design_name') or '').strip()

    if status not in IDENTITY_STATUSES:
        raise ValueError('identity_status must be unverified or verified')
    if form is not None and form not in FORMS_TO_UNITS:
        raise ValueError('stock_form is invalid')
    if unit is not None and unit not in set(FORMS_TO_UNITS.values()):
        raise ValueError('stock_unit is invalid')
    if form is not None and unit is not None and FORMS_TO_UNITS[form] != unit:
        raise ValueError(f'{form} products must use unit {FORMS_TO_UNITS[form]}')
    if status == 'verified':
        if form is None or unit is None:
            raise ValueError('verified identity requires stock_form and stock_unit')
        if form == 'confirmed_design':
            if not design_name or product.get('series_id') is None:
                raise ValueError('verified confirmed_design requires a series and design_name')
            named = normalize_design_name(design_name)
            for other in con.execute(
                "SELECT design_name FROM products WHERE series_id=? AND stock_form='confirmed_design' AND id!=?",
                (product['series_id'], product['id']),
            ):
                if other['design_name'] and normalize_design_name(other['design_name']) == named:
                    raise CatalogConflict('This series already contains that named design', 'design_conflict')
        if form == 'sealed_set':
            exists = con.execute(
                'SELECT 1 FROM product_conversions WHERE source_product_id=? LIMIT 1',
                (product['id'],),
            ).fetchone()
            if not exists:
                raise ValueError('verified sealed_set requires a reviewed conversion')


def update_product_identity(con, product_id, updates):
    allowed = {
        'series_id', 'stock_form', 'stock_unit', 'design_name', 'identity_status'
    }
    values = {key: updates[key] for key in allowed if key in updates}
    if not values:
        raise ValueError('No identity fields supplied')

    product = _product(con, product_id)
    if 'series_id' in values and values['series_id'] is not None:
        values['series_id'] = read_int(values['series_id'], 'series_id', minimum=1)
        if not con.execute('SELECT 1 FROM product_series WHERE id=?',
                           (values['series_id'],)).fetchone():
            raise ValueError('series_id does not identify a series')
    for key in ('stock_form', 'stock_unit', 'identity_status'):
        if key in values and values[key] is not None and not isinstance(values[key], str):
            raise ValueError(f'{key} must be text')
    if 'design_name' in values:
        if values['design_name'] is not None and not isinstance(values['design_name'], str):
            raise ValueError('design_name must be text')
        values['design_name'] = (values['design_name'] or '').strip() or None
    # The unit is never asked: it follows the form (FORMS_TO_UNITS). A form sent without a unit sets the unit, and
    # clearing the form clears it. A form sent as it already is leaves a stored unit alone, so no save rewrites it.
    if 'stock_form' in values and 'stock_unit' not in values and (
            values['stock_form'] != product.get('stock_form') or product.get('stock_unit') is None):
        values['stock_unit'] = FORMS_TO_UNITS.get(values['stock_form']) if values['stock_form'] else None

    semantic = {'series_id', 'stock_form', 'stock_unit', 'design_name'}
    changes_meaning = any(
        key in values and values[key] != product.get(key) for key in semantic
    )
    typed_identity = product.get('stock_form') is not None and product.get('stock_unit') is not None
    if (changes_meaning and (product.get('identity_status') == 'verified' or typed_identity)
            and _has_product_reference(con, product_id)):
        raise CatalogConflict(
            'Referenced product identity cannot be changed in place',
            'identity_locked',
        )

    candidate = dict(product)
    candidate.update(values)
    _validate_identity(con, candidate)
    set_clause = ', '.join(f'{key}=?' for key in values)
    con.execute(
        f'UPDATE products SET {set_clause} WHERE id=?',
        (*values.values(), product_id),
    )
    if candidate.get('identity_status') == 'verified' and product.get('identity_status') != 'verified':
        _clear_uncounted_legacy_stock(con, product_id)
    return candidate


# Legacy stock columns and the inventory locations each one stands for at a live store.
_LEGACY_COLUMNS = (('instore_qty', ('floor',)), ('upstairs_qty', ('upstairs', 'warehouse')),
                   ('claw_qty', ('claw',)))


def _clear_uncounted_legacy_stock(con, product_id):
    """A store that went live without counting this product trusts none of its legacy numbers
    there: clear them with a history row, as its opening does for a count of 0, so the stock
    screens match the ledger and the next store's opening reconciles."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo('America/Toronto')).date().isoformat()
    for store_id, in con.execute(
        """SELECT DISTINCT l.store_id FROM inventory_locations l
           JOIN inventory_scope_state ss ON ss.location_id=l.id
           WHERE l.is_active=1 AND ss.opening_verified=1""").fetchall():
        row = con.execute('SELECT * FROM stock WHERE product_id=? AND store_id=?',
                          (product_id, store_id)).fetchone()
        for column, codes in _LEGACY_COLUMNS:
            if row is None or not row[column]:
                continue
            marks = ','.join('?' for _ in codes)
            locations = [loc[0] for loc in con.execute(
                f'SELECT id FROM inventory_locations WHERE store_id=? AND is_active=1 AND code IN ({marks})',
                (store_id, *codes))]
            if not locations or con.execute(
                    f"""SELECT 1 FROM inventory_balances WHERE product_id=?
                        AND location_id IN ({','.join('?' for _ in locations)})""",
                    (product_id, *locations)).fetchone():
                continue
            con.execute(f'UPDATE stock SET {column}=0, last_updated=? WHERE product_id=? AND store_id=?',
                        (today, product_id, store_id))
            con.execute(
                """INSERT INTO stock_transactions (product_id, txn_type, qty, location, date, notes, store_id)
                   VALUES (?, 'inventory_opening', 0, ?, ?, ?, ?)""",
                (product_id, codes[0], today,
                 f'Verified after the store went live without an opening count; legacy {column} '
                 f'{row[column]} is not trusted. Count it to record stock.', store_id))


def add_conversion(con, source_product_id, target_product_id,
                   output_per_input, version=None):
    source_product_id = read_int(source_product_id, 'source_product_id', minimum=1)
    target_product_id = read_int(target_product_id, 'target_product_id', minimum=1)
    output_per_input = read_int(output_per_input, 'output_per_input', minimum=1)
    if source_product_id == target_product_id:
        raise ValueError('conversion products must be different')
    source = _product(con, source_product_id)
    target = _product(con, target_product_id)
    if source.get('stock_form') != 'sealed_set' or source.get('stock_unit') != 'set':
        raise ValueError('conversion source must be a sealed_set measured in sets')
    if target.get('stock_form') != 'random_box' or target.get('stock_unit') != 'box':
        raise ValueError('conversion target must be a random_box measured in boxes')
    # A sealed set is its box's variation and needs no series (owner, 2026-10-26); it may never sit in another series.
    if source.get('series_id') is not None and source.get('series_id') != target.get('series_id'):
        raise ValueError('a sealed set cannot belong to a different series than its blind box')
    if version is None:
        version = con.execute(
            'SELECT COALESCE(MAX(version), 0) + 1 FROM product_conversions '
            'WHERE source_product_id=?', (source_product_id,)
        ).fetchone()[0]
    version = read_int(version, 'version', minimum=1)
    try:
        cur = con.execute(
            """INSERT INTO product_conversions
               (source_product_id, target_product_id, output_per_input, version)
               VALUES (?, ?, ?, ?)""",
            (source_product_id, target_product_id, output_per_input, version),
        )
    except sqlite3.IntegrityError as exc:
        raise CatalogConflict('Conversion version already exists',
                              'conversion_conflict') from exc
    return {
        'id': cur.lastrowid,
        'source_product_id': source_product_id,
        'target_product_id': target_product_id,
        'output_per_input': output_per_input,
        'version': version,
    }


def _normalize_barcode(code):
    if not isinstance(code, str):
        raise ValueError('code must be text')
    code = code.rstrip('\r\n')
    if not code:
        raise ValueError('code is required')
    return code


def assign_barcode(con, product_id, code, code_kind,
                   input_unit, quantity_per_scan):
    product_id = read_int(product_id, 'product_id', minimum=1)
    code = _normalize_barcode(code)
    if code_kind not in BARCODE_KINDS:
        raise ValueError('code_kind must be manufacturer or internal')
    product = _product(con, product_id)
    if input_unit != product.get('stock_unit') or input_unit not in set(FORMS_TO_UNITS.values()):
        raise ValueError('input_unit must match the product stock_unit')
    quantity_per_scan = read_int(quantity_per_scan, 'quantity_per_scan', minimum=1)

    mappings = con.execute(
        'SELECT product_id, code_kind FROM product_barcodes WHERE code=?',
        (code,),
    ).fetchall()
    if code_kind == 'internal':
        if any(row['product_id'] != product_id or row['code_kind'] != 'internal'
               for row in mappings):
            raise CatalogConflict('Internal barcode is already assigned',
                                  'barcode_conflict')
    elif any(row['code_kind'] == 'internal' for row in mappings):
        raise CatalogConflict('Barcode is reserved by an internal label',
                              'barcode_conflict')

    existing = con.execute(
        """SELECT id FROM product_barcodes
           WHERE code=? AND product_id=? AND code_kind=? AND input_unit=?""",
        (code, product_id, code_kind, input_unit),
    ).fetchone()
    if existing:
        return {'id': existing['id'], 'code': code, 'product_id': product_id}
    cur = con.execute(
        """INSERT INTO product_barcodes
           (code, product_id, code_kind, input_unit, quantity_per_scan)
           VALUES (?, ?, ?, ?, ?)""",
        (code, product_id, code_kind, input_unit, quantity_per_scan),
    )
    return {'id': cur.lastrowid, 'code': code, 'product_id': product_id}


def resolve_barcode(con, code, purpose):
    code = _normalize_barcode(code)
    if purpose not in BARCODE_PURPOSES:
        raise ValueError('purpose must be receive, move, or confirmed')
    rows = con.execute(
        """SELECT pb.product_id, p.stock_unit, pb.quantity_per_scan,
                  pb.code_kind
           FROM product_barcodes pb
           JOIN products p ON p.id=pb.product_id
           WHERE pb.code=?
           ORDER BY pb.product_id""",
        (code,),
    ).fetchall()
    candidates = [dict(row) for row in rows]
    if not candidates:
        return {'status': 'unknown', 'candidates': []}
    if len(candidates) == 1 and not (
        purpose == 'confirmed' and candidates[0]['code_kind'] == 'manufacturer'
    ):
        return {'status': 'exact', 'candidates': candidates}
    return {'status': 'ambiguous', 'candidates': candidates}
