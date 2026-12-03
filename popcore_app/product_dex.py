"""What a POPCORE product reads from the 图鉴 Dex instead of holding its own typed copy (owner, 2026-12-02: each
fact is asked once). Read only: this module only SELECTs.

- book_product: the live Dex product entry that speaks for a POPCORE product. The Dex links a book product to a
  box (or an ordinary item) and a book design to a confirmed design, so a sealed set and a confirmed design read
  through their box.
- facts: the `dex` block of GET /api/products/<id> (secret designs, release date, IP), or None when the product is
  not in the book. The screens fall back to the product's own stored values, which nothing here touches.
- picture / pictures: the Dex thumbnail of a product (its own entry's, or for a sealed set its box's), shown where
  no picture was uploaded for it.
- ip_blanks / fill_ip_blanks: products whose IP 系列 is blank while the Dex has an IP (scripts/list_ip_blanks.py).
"""
import json

import dex_book

SECRET_RARITIES = ('secret', 'super_secret')
_ENTRY = 'SELECT id, kind, parent_id, extras FROM dex_entries WHERE deleted_at IS NULL'


def _entry_of(con, product_id):
    return con.execute(f'{_ENTRY} AND product_id=?', (product_id,)).fetchone()


def _box_id(con, product_id):
    """A sealed set's blind box, a confirmed design's box; any other product is its own."""
    row = con.execute('SELECT stock_form, series_id FROM products WHERE id=?', (product_id,)).fetchone()
    if row is None:
        return None
    if row['stock_form'] == 'sealed_set':
        box = con.execute('SELECT target_product_id FROM product_conversions WHERE source_product_id=? '
                          'ORDER BY version DESC, id DESC LIMIT 1', (product_id,)).fetchone()
        return box[0] if box else product_id
    if row['stock_form'] == 'confirmed_design' and row['series_id'] is not None:
        owner = con.execute('SELECT product_id FROM product_series WHERE id=?', (row['series_id'],)).fetchone()
        return owner[0] if owner and owner[0] else product_id
    return product_id


def book_product(con, product_id):
    """The live Dex product entry for this product: its own, else its box's, else the book product its own book
    design sits under. None when it is not in the book."""
    own = _entry_of(con, product_id)
    if own is not None and own['kind'] == 'product':
        return own
    box = _box_id(con, product_id)
    if box is not None and box != product_id:
        found = _entry_of(con, box)
        if found is not None and found['kind'] == 'product':
            return found
    if own is not None and own['kind'] == 'design':
        return con.execute(f"{_ENTRY} AND id=? AND kind='product'", (own['parent_id'],)).fetchone()
    return None


def _extras(row):
    try:
        found = json.loads(row['extras'] or '{}')
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _whole(value):
    """A typed count as a whole number, or 0."""
    try:
        return max(int(float(value)), 0) if value is not None and not isinstance(value, bool) else 0
    except (TypeError, ValueError):
        return 0


def _series_release(con, parent_id):
    """The release date of the nearest series above."""
    seen = set()
    while parent_id is not None and parent_id not in seen:
        seen.add(parent_id)
        row = con.execute(f'{_ENTRY} AND id=?', (parent_id,)).fetchone()
        if row is None:
            return ''
        if row['kind'] == 'series':
            return _text(_extras(row).get('release_date'))
        parent_id = row['parent_id']
    return ''


def _ip(con, entry_id):
    """The IP tag the Dex shows for an entry (the IP above, else the IP it names, else the partner it sits
    under), as the section count groups by it."""
    named = dex_book.names(con, [entry_id]).get(entry_id)
    return (named or {}).get('ip')


def facts(con, product_id):
    """What the product's page shows from the Dex, or None when it is not in the book:
    - secrets: the book product's typed 隐藏款数 when above 0, else how many of its book designs are secret or
      super secret; secret_odds as typed.
    - release: the book product's release label, else the release date of the nearest series above it.
    - ip: the Dex IP tag ({id, kind, name}), or None."""
    entry = book_product(con, product_id)
    if entry is None:
        return None
    extras = _extras(entry)
    secrets = _whole(extras.get('variants_secret')) or con.execute(
        f"""SELECT COUNT(*) FROM dex_entries WHERE parent_id=? AND kind='design' AND deleted_at IS NULL
            AND rarity IN ({','.join('?' * len(SECRET_RARITIES))})""", (entry['id'], *SECRET_RARITIES)).fetchone()[0]
    return {
        'entry_id': entry['id'],
        'secrets': secrets,
        'secret_odds': _text(extras.get('secret_odds')) or None,
        'release': _text(extras.get('release_label')) or _series_release(con, entry['parent_id']) or None,
        'ip': _ip(con, entry['id']),
    }


# Pictures ---------------------------------------------------------------------------------------------

_URL = "COALESCE(NULLIF(e.thumb_url, ''), NULLIF(e.picture_url, ''))"
_SET_BOX = """SELECT c.source_product_id, c.target_product_id FROM product_conversions c
              JOIN products s ON s.id=c.source_product_id WHERE s.stock_form='sealed_set'"""


def pictures(con):
    """{product id: Dex thumbnail address} for every product that has one: its own book entry's picture, or for a
    sealed set its box's."""
    urls = {row[0]: row[1] for row in con.execute(
        f'SELECT e.product_id, {_URL} FROM dex_entries e WHERE e.product_id IS NOT NULL AND e.deleted_at IS NULL')
        if row[1]}
    boxes = {}
    for set_id, box_id in con.execute(f'{_SET_BOX} ORDER BY c.version DESC, c.id DESC').fetchall():
        boxes.setdefault(set_id, box_id)  # the set's latest conversion names its box
    for set_id, box_id in boxes.items():
        if box_id in urls:
            urls.setdefault(set_id, urls[box_id])
    return urls


def picture(con, product_id):
    """One product's Dex thumbnail address (pictures(con).get(product_id), read for one product), or None."""
    own = con.execute(f'SELECT {_URL} FROM dex_entries e WHERE e.product_id=? AND e.deleted_at IS NULL',
                      (product_id,)).fetchone()
    if own is not None and own[0]:
        return own[0]
    box = con.execute(f'{_SET_BOX} AND c.source_product_id=? ORDER BY c.version DESC, c.id DESC LIMIT 1',
                      (product_id,)).fetchone()
    if box is None:
        return None
    found = con.execute(f'SELECT {_URL} FROM dex_entries e WHERE e.product_id=? AND e.deleted_at IS NULL',
                        (box[1],)).fetchone()
    return found[0] if found else None


# IP 系列 blanks ----------------------------------------------------------------------------------------

def ip_blanks(con):
    """Products whose IP 系列 is blank while their Dex entry has an IP: [{id, sku, jizhanming, dex_ip}], by ID.
    The two are different word lists, so a product that already has an IP 系列 is never listed."""
    found = []
    for row in con.execute("""SELECT id, sku, jizhanming FROM products WHERE TRIM(COALESCE(ip_series, ''))=''
                              ORDER BY sku COLLATE NOCASE, id""").fetchall():
        entry = book_product(con, row['id'])
        tag = _ip(con, entry['id']) if entry is not None else None
        if tag:
            found.append({'id': row['id'], 'sku': row['sku'], 'jizhanming': row['jizhanming'], 'dex_ip': tag['name']})
    return found


def fill_ip_blanks(con, rows):
    """Write each row's Dex IP into its product's IP 系列, only while that is still blank (the UPDATE says so
    itself), and rebuild search_blob as 产品 → 编辑 does. The caller holds the transaction. Returns how many
    products were filled."""
    filled = 0
    for row in rows:
        done = con.execute("UPDATE products SET ip_series=? WHERE id=? AND TRIM(COALESCE(ip_series, ''))=''",
                           (row['dex_ip'], row['id']))
        if not done.rowcount:
            continue
        filled += 1
        product = con.execute('SELECT sku, jizhanming, name_cn_en, brand, product_type, ip_series FROM products '
                              'WHERE id=?', (row['id'],)).fetchone()
        con.execute('UPDATE products SET search_blob=? WHERE id=?', (search_blob(product), row['id']))
    return filled


def search_blob(product):
    """The stored search text of a product, as PATCH /api/products/<id> builds it."""
    return ' '.join((product[key] or '').lower()
                    for key in ('sku', 'jizhanming', 'name_cn_en', 'brand', 'product_type', 'ip_series'))
