"""List the products whose IP 系列 is blank while their 图鉴 Dex entry has an IP.

A product's IP 系列 (free text) and the Dex IP are different word lists, so a product that already has an IP 系列
is never listed and never changed: this only finds blanks the Dex can fill. The Dex IP is the one its book entry
shows (the IP above it, else the IP it names, else the partner it sits under); a sealed set and a confirmed design
read through their box.

Dry run is the default: the database is opened read-only and nothing is written. --apply prints the same table
first, takes a checked SQLite backup to --backup (a path that does not exist yet), then fills only those blanks in
one transaction, rebuilding each product's search text as 产品 → 编辑 does. A product whose IP 系列 is no longer
blank when the write runs is left as it is. A second run finds nothing left to fill.

    python scripts/list_ip_blanks.py --db /path/popcore.db                                  # the list
    python scripts/list_ip_blanks.py --db /path/popcore.db --apply --backup /path/before-ip-blanks.db
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'popcore_app'))

import product_dex  # noqa: E402


def print_table(rows):
    if not rows:
        print('No product has a blank IP 系列 that the Dex can fill.')
        return
    width = max(len(row['sku'] or '-') for row in rows) + 2
    print(f"{'SKU':<{width}}{'Dex IP':<28}记账名")
    for row in rows:
        print(f"{row['sku'] or '-':<{width}}{row['dex_ip']:<28}{row['jizhanming'] or '-'}")
    print(f'\n{len(rows)} products with a blank IP 系列 and a Dex IP.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--apply', action='store_true', help='fill the listed blanks with the Dex IP')
    parser.add_argument('--backup', type=Path, help='new SQLite backup path (required with --apply)')
    args = parser.parse_args(argv)
    database = args.db.resolve()
    if not database.is_file():
        raise SystemExit(f'database does not exist: {database}')
    if not args.apply:
        with closing(sqlite3.connect(f'file:{database}?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            rows = product_dex.ip_blanks(con)
        print('DRY RUN: nothing was changed. This is what --apply would fill.\n')
        print_table(rows)
        return {'applied': False, 'rows': rows, 'filled': 0}
    if args.backup is None or args.backup.exists():
        raise SystemExit('--apply needs a --backup path that does not exist yet')
    if args.backup.resolve() == database:
        raise SystemExit('--backup must be another file than --db')
    with closing(sqlite3.connect(database, isolation_level=None)) as con:
        con.row_factory = sqlite3.Row
        con.execute('BEGIN IMMEDIATE')  # nothing else writes between the list, the backup and the fill
        try:
            rows = product_dex.ip_blanks(con)
            print('WILL WRITE: the Dex IP into the blank IP 系列 of these products, nothing else.\n')
            print_table(rows)
            # A second reader sees exactly the committed state this lock protects.
            with closing(sqlite3.connect(f'file:{database}?mode=ro', uri=True)) as source, \
                    closing(sqlite3.connect(args.backup)) as target:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise SystemExit('the backup did not pass its check; nothing was changed')
            filled = product_dex.fill_ip_blanks(con, rows)
            con.execute('COMMIT')
        except BaseException:
            if con.in_transaction:
                con.execute('ROLLBACK')
            raise
    print(f'\nAPPLIED: {filled} of {len(rows)} filled. Backup taken first: {args.backup}')
    return {'applied': True, 'rows': rows, 'filled': filled, 'backup': str(args.backup)}


if __name__ == '__main__':
    main()
