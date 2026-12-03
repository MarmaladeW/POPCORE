"""Each product fact is asked once (owner, 2026-12-02, popcore-work#209): the unit follows the form, the Dex 盲盒
switch follows the product, secret designs / release date / IP / pictures are read from the 图鉴 Dex, and nothing
stored is lost on the way ("make sure no data is lost during the process")."""
import io
import sqlite3
import sys
from contextlib import closing, redirect_stdout
from pathlib import Path

from support import APP_DIR, IsolatedApiCase  # first: it puts popcore_app on the path

import dex_book
import product_dex
from blueprints import dex

ROOT = APP_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.list_ip_blanks import main as _cli  # noqa: E402

SITE = 'https://shop.example/img'


def cli(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        report = _cli(argv)
    return report, out.getvalue()


class ProductDexFixture(IsolatedApiCase):
    def setUp(self):
        super().setUp()
        self.app.register_blueprint(dex.bp)
        with closing(self.connect()) as con:
            con.execute("INSERT INTO products(sku, jizhanming, name_cn_en) VALUES ('ZZ0001', '夜园', 'Night Garden')")
            box = con.execute("SELECT id FROM products WHERE sku='ZZ0001'").fetchone()[0]
            series = con.execute("INSERT INTO product_series(name, product_id) VALUES ('Night Garden', ?)", (box,)).lastrowid
            con.execute("""UPDATE products SET series_id=?, stock_form='random_box', stock_unit='box',
                           identity_status='verified', product_type='盲盒', boxes_per_dan=6, ip_series='',
                           hidden_count='1', hidden_has_small=1, hidden_has_large=0, hidden='old note',
                           release_date='2024-01-02' WHERE id=?""", (series, box))
            rows = (
                ('ZZ0001-01', '夜园 月', 'Moon', series, 'confirmed_design', 'piece', 'Moon', ''),
                ('ZZ0001-SET', '夜园 整端', 'Night Garden Whole Set', None, 'sealed_set', 'set', None, ''),
                ('ZZ0002', '大熊', 'Big Bear', None, 'ordinary', 'piece', None, 'Old Words'),
                ('ZZ0003', '没分类', 'Not sorted', None, None, None, None, ''),
                ('ZZ0004', '不在图鉴', 'Not in the book', None, None, None, None, ''),
            )
            for sku, shop, name, series_id, form, unit, design, ip in rows:
                con.execute("""INSERT INTO products(sku, jizhanming, name_cn_en, series_id, stock_form, stock_unit,
                                                    design_name, ip_series, identity_status)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'verified')""",
                            (sku, shop, name, series_id, form, unit, design, ip))
            self.items = {row[0]: row[1] for row in con.execute('SELECT sku, id FROM products')}
            con.execute("""INSERT INTO product_conversions(source_product_id, target_product_id, output_per_input, version)
                           VALUES (?, ?, 6, 1)""", (self.items['ZZ0001-SET'], self.items['ZZ0001']))
            con.commit()

    def add(self, kind, name, parent=None, **fields):
        response = self.client.post('/api/dex/entries', json={'kind': kind, 'name': name, 'parent_id': parent, **fields},
                                    headers=self.headers('manager'))
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()['id']

    def save(self, entry_id, **body):
        response = self.client.patch(f'/api/dex/entries/{entry_id}', json=body, headers=self.headers('manager'))
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def entry(self, entry_id):
        with closing(self.connect()) as con:
            return dict(con.execute('SELECT * FROM dex_entries WHERE id=?', (entry_id,)).fetchone())

    def product(self, sku):
        response = self.client.get(f"/api/products/{self.items[sku]}", headers=self.headers('staff'))
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def stored(self, sku, columns):
        with closing(self.connect()) as con:
            return tuple(con.execute(f'SELECT {columns} FROM products WHERE id=?', (self.items[sku],)).fetchone())

    def book(self):
        """Maker › Moonlings › Night Garden Series (2025-04-10) › Figures (the box) › Sun, Moon (secret), Star."""
        company = self.add('company', 'Maker')
        ip = self.add('ip', 'Moonlings', company)
        series = self.add('series', 'Night Garden Series', ip, extras={'release_date': '2025-04-10'})
        figures = self.add('product', 'Figures', series, product_id=self.items['ZZ0001'], extras={'format': 'Figures'})
        designs = [self.add('design', name, figures, rarity=rarity)
                   for name, rarity in (('Sun', 'normal'), ('Moon', 'secret'), ('Star', 'super_secret'))]
        return company, ip, series, figures, designs


class DexFactsTests(ProductDexFixture):
    def test_a_product_not_in_the_book_has_no_dex_block_and_keeps_its_own_values(self):
        product = self.product('ZZ0001')
        self.assertIsNone(product['dex'])
        self.assertIsNone(product['image_url'])
        self.assertEqual((product['hidden_count'], product['hidden_has_small'], product['release_date']),
                         ('1', 1, '2024-01-02'))

    def test_secrets_release_and_ip_come_from_the_book_product(self):
        company, ip, series, figures, designs = self.book()
        dex = self.product('ZZ0001')['dex']
        # No number typed: the secret and super secret designs entered are counted. The date is the series'.
        self.assertEqual(dex, {'entry_id': figures, 'secrets': 2, 'secret_odds': None, 'release': '2025-04-10',
                               'ip': {'id': ip, 'kind': 'ip', 'name': 'Moonlings'}})
        # The typed number is the announced one and wins; so does the product's own release label.
        self.save(figures, extras={'variants_secret': 1, 'secret_odds': '1:72', 'release_label': 'Spring 2025'})
        dex = self.product('ZZ0001')['dex']
        self.assertEqual((dex['secrets'], dex['secret_odds'], dex['release']), (1, '1:72', 'Spring 2025'))
        self.save(figures, extras={'variants_secret': 0})
        self.assertEqual(self.product('ZZ0001')['dex']['secrets'], 2)
        # The product's own typed values are still stored: nothing was blanked by reading the Dex.
        self.assertEqual(self.stored('ZZ0001', 'hidden_count, hidden_has_small, hidden_has_large, hidden, release_date'),
                         ('1', 1, 0, 'old note', '2024-01-02'))

    def test_a_design_and_a_sealed_set_read_through_their_box(self):
        company, ip, series, figures, (sun, moon, star) = self.book()
        for sku in ('ZZ0001-01', 'ZZ0001-SET'):
            dex = self.product(sku)['dex']
            self.assertEqual((dex['entry_id'], dex['secrets'], dex['ip']['name']), (figures, 2, 'Moonlings'), sku)
        # A design in the book whose box is not: it reads the book product its book design sits under.
        self.save(figures, product_id=None)
        self.save(moon, product_id=self.items['ZZ0001-01'])
        self.assertEqual(self.product('ZZ0001-01')['dex']['entry_id'], figures)
        self.assertIsNone(self.product('ZZ0001')['dex'])
        self.assertIsNone(self.product('ZZ0004')['dex'])

    def test_a_product_with_no_ip_above_reads_the_ip_it_names_or_its_partner(self):
        company = self.add('company', 'Maker')
        ip = self.add('ip', 'Moonlings', company)
        partner = self.add('partner', 'Outside Name')
        named = self.add('product', 'Big Bear', company, product_id=self.items['ZZ0002'], ip_id=ip, extras={'format': 'MEGA'})
        self.assertEqual(self.product('ZZ0002')['dex']['ip'], {'id': ip, 'kind': 'ip', 'name': 'Moonlings'})
        self.save(named, product_id=None)
        self.add('product', 'Bear', partner, product_id=self.items['ZZ0002'], extras={'format': 'MEGA'})
        dex = self.product('ZZ0002')['dex']
        self.assertEqual((dex['ip'], dex['secrets'], dex['release']),
                         ({'id': partner, 'kind': 'partner', 'name': 'Outside Name'}, 0, None))


class DexPictureTests(ProductDexFixture):
    def pictures(self, figures, moon):
        with closing(self.connect()) as con:
            con.execute('UPDATE dex_entries SET picture_url=?, thumb_url=? WHERE id=?',
                        (f'{SITE}/box.webp', f'{SITE}/box-thumb.webp', figures))
            con.execute('UPDATE dex_entries SET picture_url=?, product_id=? WHERE id=?',
                        (f'{SITE}/moon.webp', self.items['ZZ0001-01'], moon))
            con.commit()

    def test_a_product_shows_its_dex_picture_and_a_set_its_boxes(self):
        company, ip, series, figures, (sun, moon, star) = self.book()
        self.pictures(figures, moon)
        with closing(self.connect()) as con:
            every = product_dex.pictures(con)
            one = {sku: product_dex.picture(con, self.items[sku]) for sku in self.items}
        self.assertEqual({sku: url for sku, url in one.items() if url}, {
            'ZZ0001': f'{SITE}/box-thumb.webp', 'ZZ0001-SET': f'{SITE}/box-thumb.webp',
            'ZZ0001-01': f'{SITE}/moon.webp'})  # a design shows its own; with no thumbnail, the picture itself
        self.assertEqual(every, {self.items[sku]: url for sku, url in one.items() if url})
        self.assertEqual(self.product('ZZ0001-SET')['image_url'], f'{SITE}/box-thumb.webp')
        self.assertIsNone(self.product('ZZ0002')['image_url'])
        # An uploaded file is still named beside it, and the screens show the upload first.
        self.assertIsNone(self.product('ZZ0001')['image_filename'])
        with closing(self.connect()) as con:
            con.execute("INSERT INTO hidden_images(product_id, image_type, filename) VALUES (?, 'general', 'own.webp')",
                        (self.items['ZZ0001'],))
            con.commit()
        shown = self.product('ZZ0001')
        self.assertEqual((shown['image_filename'], shown['image_url']), ('own.webp', f'{SITE}/box-thumb.webp'))


class KindAndUnitTests(ProductDexFixture):
    def patch(self, sku, body):
        return self.client.patch(f"/api/products/{self.items[sku]}", json=body, headers=self.headers('manager'))

    def test_the_unit_follows_the_form(self):
        for form, unit in (('random_box', 'box'), ('ordinary', 'piece'), ('sealed_set', 'set'), ('confirmed_design', 'piece')):
            response = self.patch('ZZ0004', {'identity_status': 'unverified', 'stock_form': form})
            self.assertEqual(response.status_code, 200, response.get_json())
            self.assertEqual(self.stored('ZZ0004', 'stock_form, stock_unit'), (form, unit))
        # Clearing the form clears the unit; a pair that does not match is still refused.
        self.assertEqual(self.patch('ZZ0004', {'stock_form': None}).status_code, 200)
        self.assertEqual(self.stored('ZZ0004', 'stock_form, stock_unit'), (None, None))
        wrong = self.patch('ZZ0004', {'stock_form': 'random_box', 'stock_unit': 'piece'})
        self.assertEqual((wrong.status_code, wrong.get_json()['code']), (400, 'invalid_input'))
        self.assertEqual(self.stored('ZZ0004', 'stock_form, stock_unit'), (None, None))
        # Reviewing needs only the form now.
        self.assertEqual(self.patch('ZZ0004', {'identity_status': 'verified', 'stock_form': 'ordinary'}).status_code, 200)
        self.assertEqual(self.stored('ZZ0004', 'stock_form, stock_unit, identity_status'), ('ordinary', 'piece', 'verified'))

    def test_a_form_sent_as_it_already_is_never_rewrites_the_stored_unit(self):
        with closing(self.connect()) as con:  # an old row whose unit is not the form's
            con.execute("UPDATE products SET stock_form='ordinary', stock_unit='box', identity_status='unverified' "
                        "WHERE id=?", (self.items['ZZ0004'],))
            con.commit()
        response = self.patch('ZZ0004', {'stock_form': 'ordinary', 'notes': 'x'})
        self.assertEqual(response.status_code, 400)  # refused as before, not silently rewritten
        self.assertEqual(self.stored('ZZ0004', 'stock_form, stock_unit, notes'), ('ordinary', 'box', ''))

    def test_saving_one_field_leaves_every_other_stored_value(self):
        columns = ('hidden_count, hidden_has_small, hidden_has_large, hidden, release_date, stock_form, stock_unit, '
                   'boxes_per_dan, product_type, identity_status, series_id, ip_series')
        before = self.stored('ZZ0001', columns)
        self.assertEqual(before[:8], ('1', 1, 0, 'old note', '2024-01-02', 'random_box', 'box', 6))
        self.assertEqual(self.patch('ZZ0001', {'notes': 'only this'}).status_code, 200)
        self.assertEqual(self.stored('ZZ0001', columns), before)
        self.assertEqual(self.stored('ZZ0001', 'notes'), ('only this',))
        # The API still takes the fields 编辑 Edit no longer asks (the paste import and scripts send them).
        self.assertEqual(self.patch('ZZ0001', {'hidden_count': '2', 'release_date': '2024-02-03'}).status_code, 200)
        self.assertEqual(self.stored('ZZ0001', 'hidden_count, release_date, hidden_has_small'), ('2', '2024-02-03', 1))


class DexBlindBoxFollowsTests(ProductDexFixture):
    def test_a_linked_book_product_takes_the_items_kind_on_every_save(self):
        company = self.add('company', 'Maker')
        # Whatever is sent, a linked item with a form decides: a blind box is one, an ordinary item is not.
        box = self.add('product', 'Night Garden', company, blind_box=False, product_id=self.items['ZZ0001'],
                       extras={'format': 'Figures'})
        bear = self.add('product', 'Big Bear', company, blind_box=True, product_id=self.items['ZZ0002'],
                        extras={'format': 'MEGA'})
        self.assertEqual((self.entry(box)['blind_box'], self.entry(bear)['blind_box']), (1, 0))
        saved = self.save(box, blind_box=False, name='Night Garden Figures')
        self.assertEqual((saved['blind_box'], saved['product']['stock_form']), (True, 'random_box'))
        # Unlinked entries and items with no form yet keep the switch.
        loose = self.add('product', 'Loose', company, blind_box=True, extras={'format': 'Figures'})
        unsorted = self.add('product', 'Unsorted', company, blind_box=True, product_id=self.items['ZZ0003'],
                            extras={'format': 'Figures'})
        self.assertEqual((self.entry(loose)['blind_box'], self.entry(unsorted)['blind_box']), (1, 1))
        self.assertEqual(self.save(unsorted, blind_box=False)['blind_box'], False)
        self.assertIsNone(self.save(unsorted, name='Unsorted item')['product']['stock_form'])

    def test_nothing_changes_for_an_entry_nobody_saves_and_a_save_keeps_its_other_fields(self):
        company = self.add('company', 'Maker')
        entry_id = self.add('product', 'Unsorted', company, blind_box=True, product_id=self.items['ZZ0003'],
                            extras={'format': 'Figures', 'retail_price': 15.99, 'variants_normal': 12})
        with closing(self.connect()) as con:
            con.execute('UPDATE dex_entries SET picture_id=7, picture_url=?, thumb_url=?, website_id=31, sent_version=version '
                        'WHERE id=?', (f'{SITE}/a.webp', f'{SITE}/a-thumb.webp', entry_id))
            con.commit()
        before = self.entry(entry_id)
        # The item is sorted as an ordinary piece in 产品: the book row is not touched (no migration, no resend).
        response = self.client.patch(f"/api/products/{self.items['ZZ0003']}", json={'stock_form': 'ordinary'},
                                     headers=self.headers('manager'))
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.entry(entry_id), before)
        # The next save of the entry stores the item's kind, raises the version once and keeps everything else.
        self.save(entry_id, extras={'variants_normal': 13})
        after = self.entry(entry_id)
        self.assertEqual((after['blind_box'], after['version']), (0, before['version'] + 1))
        changed = {key for key in after if after[key] != before[key]} - {'updated_at', 'updated_by'}
        self.assertEqual(changed, {'blind_box', 'version', 'extras'})
        with closing(self.connect()) as con:
            kept = dex_book.detail(con, entry_id)['extras']
        self.assertEqual(kept, {'format': 'Figures', 'retail_price': 15.99, 'variants_normal': 13})
        # A save that changes nothing adds no version (nothing is sent to the website again).
        self.save(entry_id, name='Unsorted')
        self.assertEqual(self.entry(entry_id)['version'], after['version'])


class IpBlanksScriptTests(ProductDexFixture):
    def setUp(self):
        super().setUp()
        import db
        self.database = db.DB_PATH
        self.backup = str(Path(self.tempdir.name) / 'before.db')
        company, ip, series, figures, designs = self.book()
        self.add('product', 'Big Bear', ip, product_id=self.items['ZZ0002'], extras={'format': 'MEGA'})

    def test_the_list_is_only_blanks_the_dex_can_fill_and_reads_only(self):
        before = self.snapshot(['products', 'dex_entries'])
        report, printed = cli(['--db', self.database])
        self.assertEqual(self.snapshot(['products', 'dex_entries']), before)
        # The box, its design and its set are blank and in the book; ZZ0002 has its own words and is never listed.
        self.assertEqual([(row['sku'], row['dex_ip']) for row in report['rows']],
                         [('ZZ0001', 'Moonlings'), ('ZZ0001-01', 'Moonlings'), ('ZZ0001-SET', 'Moonlings')])
        self.assertIn('DRY RUN', printed)
        self.assertIn('夜园', printed)
        self.assertNotIn('ZZ0002', printed)

    def test_apply_needs_a_new_backup_and_fills_only_the_blanks(self):
        with self.assertRaises(SystemExit):
            cli(['--db', self.database, '--apply'])
        with self.assertRaises(SystemExit):
            cli(['--db', self.database, '--apply', '--backup', self.database])
        before = self.snapshot(['products'])
        with closing(self.connect()) as con:  # closed before the folder goes: Windows keeps an open file
            columns = [row[1] for row in con.execute('PRAGMA table_info(products)')]
        report, printed = cli(['--db', self.database, '--apply', '--backup', self.backup])
        self.assertLess(printed.index('WILL WRITE'), printed.index('APPLIED'))  # said before it is written
        self.assertEqual((report['filled'], len(report['rows'])), (3, 3))
        filled = {self.items[sku] for sku in ('ZZ0001', 'ZZ0001-01', 'ZZ0001-SET')}
        ip_at, blob_at = columns.index('ip_series'), columns.index('search_blob')
        for old, new in zip(before['products'], self.snapshot(['products'])['products']):
            if old[0] not in filled:
                self.assertEqual(new, old)  # ZZ0002 keeps 'Old Words'; nothing else is touched
                continue
            self.assertEqual((old[ip_at], new[ip_at]), ('', 'Moonlings'))
            self.assertEqual([i for i, (a, b) in enumerate(zip(old, new)) if a != b], sorted([ip_at, blob_at]))
        # The search text is what 产品 → 编辑 builds for the same product.
        blob = self.stored('ZZ0001', 'search_blob')
        self.assertEqual(blob, ('zz0001 夜园 night garden  盲盒 moonlings',))
        self.assertEqual(self.client.patch(f"/api/products/{self.items['ZZ0001']}", json={'ip_series': 'Moonlings'},
                                           headers=self.headers('manager')).status_code, 200)
        self.assertEqual(self.stored('ZZ0001', 'search_blob'), blob)
        with closing(sqlite3.connect(self.backup)) as copy:  # the backup is the state from before
            self.assertEqual(copy.execute("SELECT ip_series FROM products WHERE sku='ZZ0001'").fetchone()[0], '')
        report, printed = cli(['--db', self.database])
        self.assertEqual(report['rows'], [])

    def test_a_value_typed_in_the_meantime_is_never_overwritten(self):
        with closing(self.connect()) as con:
            rows = product_dex.ip_blanks(con)
            con.execute("UPDATE products SET ip_series='Typed since' WHERE sku='ZZ0001'")
            self.assertEqual(product_dex.fill_ip_blanks(con, rows), 2)
            con.commit()
        self.assertEqual(self.stored('ZZ0001', 'ip_series'), ('Typed since',))
        self.assertEqual(self.stored('ZZ0001-01', 'ip_series'), ('Moonlings',))
