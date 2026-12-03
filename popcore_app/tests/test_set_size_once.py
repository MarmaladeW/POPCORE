"""盒/端 is asked once (owner, 2026-12-02, popcore-work#206): saving it on a blind box in 编辑 Edit or
新产品 Add makes the 整端 record, and changing it keeps the set, its box and the conversion in line."""
import unittest
from contextlib import closing

from support import IsolatedApiCase  # first: it puts popcore_app on the path

import test_stock_moves


def load_tests(loader, tests, pattern):
    """Only this file's tests: the stock fixture's own run from test_stock_moves."""
    suite = unittest.TestSuite()
    for case in (SetSizeOnceTests, UsedSetSizeTests):
        suite.addTests(case(name) for name in loader.getTestCaseNames(case) if name in case.__dict__)
    return suite


class SetSizeOnceTests(IsolatedApiCase):
    def setUp(self):
        super().setUp()
        with closing(self.connect()) as con:
            # TT0015 on 2 Dec: a reviewed blind box, 盒/端 = 6 typed, no TT0015-SET.
            self.box = con.execute(
                """INSERT INTO products (sku, jizhanming, name_cn_en, price, product_type, boxes_per_dan,
                                         stock_form, stock_unit, identity_status)
                   VALUES ('TT0015', '米菲万圣节', 'Miffy Halloween', 20.99, '', 6, 'random_box', 'box', 'verified')"""
            ).lastrowid
            # Typed 盲盒 in Products, never reviewed or counted.
            self.untyped = con.execute(
                """INSERT INTO products (sku, jizhanming, price, product_type, boxes_per_dan)
                   VALUES ('PM0900', '新盲盒', 10, '盲盒', 6)""").lastrowid
            self.plush = con.execute(
                """INSERT INTO products (sku, jizhanming, price, stock_form, stock_unit, identity_status)
                   VALUES ('PM0200', '大娃', 99, 'ordinary', 'piece', 'verified')""").lastrowid
            con.commit()

    def patch(self, pid, body, role='manager'):
        return self.client.patch(f'/api/products/{pid}', json=body, headers=self.headers(role))

    def row(self, sql, *args):
        with closing(self.connect()) as con:
            found = con.execute(sql, args).fetchone()
            return tuple(found) if found else None

    def set_of(self, box):
        return self.row("""SELECT s.id, s.sku, s.boxes_per_dan, s.price, c.id, c.output_per_input, c.version
                           FROM product_conversions c JOIN products s ON s.id=c.source_product_id
                           WHERE c.target_product_id=? ORDER BY c.version DESC LIMIT 1""", box)

    def one_tap(self, box, boxes, key='tap-1'):
        """子项 → + 整端 · 1 端 = N 盒."""
        return self.client.post(f'/api/products/{box}/sealed-set', json={'boxes_per_set': boxes},
                                headers={**self.headers('manager'), 'Idempotency-Key': key})

    def test_typing_the_number_on_a_reviewed_blind_box_makes_the_set(self):
        before = self.snapshot(['inventory_documents', 'inventory_balances', 'stock', 'stock_transactions'])
        response = self.patch(self.box, {'notes': '万圣节', 'boxes_per_dan': 8})
        self.assertEqual(response.status_code, 200, response.get_json())
        made = response.get_json()['sealed_set']
        self.assertEqual((made['change'], made['set_sku'], made['boxes_per_set']), ('created', 'TT0015-SET', 8))
        set_id, sku, boxes, price, _, per_set, version = self.set_of(self.box)
        self.assertEqual((set_id, sku, boxes, price, per_set, version), (made['set_product_id'], 'TT0015-SET', 8, 167.92, 8, 1))
        self.assertEqual(self.row('SELECT stock_form, stock_unit, identity_status, jizhanming FROM products WHERE id=?', set_id),
                         ('sealed_set', 'set', 'verified', '米菲万圣节 整端'))
        # The set is a record only: no stock anywhere.
        self.assertEqual(self.snapshot(['inventory_documents', 'inventory_balances', 'stock', 'stock_transactions']), before)
        # Saving again changes nothing and makes no second set.
        again = self.patch(self.box, {'notes': '万圣节', 'boxes_per_dan': 8})
        self.assertEqual((again.status_code, again.get_json()['sealed_set']), (200, None))
        self.assertEqual(self.row('SELECT COUNT(*) FROM product_conversions WHERE target_product_id=?', self.box), (1,))
        # 子项 → 整端 now says the set is there.
        twice = self.one_tap(self.box, 8)
        self.assertEqual((twice.status_code, twice.get_json()['code']), (409, 'sealed_set_exists'))

    def test_a_save_that_leaves_the_number_alone_makes_nothing(self):
        # The app is live: the edit window sends every field, and an edit of the notes must not make a set.
        everything = self.snapshot(['products', 'product_conversions', 'product_series', 'stock', 'inventory_balances'])
        response = self.patch(self.box, {'boxes_per_dan': 6})
        self.assertEqual((response.status_code, response.get_json()['sealed_set']), (200, None))
        self.assertEqual(self.snapshot(['products', 'product_conversions', 'product_series', 'stock', 'inventory_balances']),
                         everything)
        self.assertEqual(self.patch(self.box, {'notes': '万圣节', 'boxes_per_dan': 6}).get_json()['sealed_set'], None)
        self.assertIsNone(self.set_of(self.box))
        # The number already typed is one tap in 子项.
        self.assertEqual(self.one_tap(self.box, 6).status_code, 201)
        self.assertEqual(self.set_of(self.box)[1:6:2], ('TT0015-SET', 125.94, 6))

    def test_an_edit_save_never_reviews_a_product_by_itself(self):
        # Reviewing a product clears its uncounted legacy stock numbers: typing 盒/端 must not do that.
        with closing(self.connect()) as con:
            unreviewed = con.execute(
                """INSERT INTO products (sku, jizhanming, price, product_type, stock_form, stock_unit, identity_status)
                   VALUES ('PM0903', '没核对', 10, '盲盒', 'random_box', 'box', 'unverified')""").lastrowid
            con.commit()
        for pid, form in ((self.untyped, None), (unreviewed, 'random_box')):
            before = self.snapshot(['stock', 'stock_transactions', 'inventory_balances', 'product_conversions'])
            typed = self.patch(pid, {'notes': 'x', 'boxes_per_dan': 8})
            self.assertEqual((typed.status_code, typed.get_json()['sealed_set']), (200, None))
            self.assertEqual(self.row('SELECT stock_form, identity_status, boxes_per_dan FROM products WHERE id=?', pid),
                             (form, 'unverified', 8))
            self.assertEqual(self.snapshot(['stock', 'stock_transactions', 'inventory_balances', 'product_conversions']), before)
        # 子项 is where a manager makes it a blind box with its set, as before.
        self.assertEqual(self.one_tap(self.untyped, 8).status_code, 201)
        self.assertEqual(self.row('SELECT stock_form, stock_unit, identity_status FROM products WHERE id=?', self.untyped),
                         ('random_box', 'box', 'verified'))

    def test_other_products_keep_the_number_as_plain_text(self):
        saved = self.patch(self.plush, {'boxes_per_dan': 4})
        self.assertEqual((saved.status_code, saved.get_json()['sealed_set']), (200, None))
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.plush), (4,))
        self.assertIsNone(self.set_of(self.plush))
        # The edit window does not show 盒/端 for it, so it does not send it: the number stays.
        self.assertEqual(self.patch(self.plush, {'notes': 'x'}).status_code, 200)
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.plush), (4,))
        # Only a person clearing the field clears it.
        self.assertEqual(self.patch(self.plush, {'boxes_per_dan': None}).status_code, 200)
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.plush), (None,))
        self.assertEqual(self.patch(self.box, {'boxes_per_dan': None}).get_json()['sealed_set'], None)
        self.assertIsNone(self.set_of(self.box))

    def test_the_number_is_a_whole_number_from_1_to_100(self):
        for bad in (0, 101, -1, 2.5, 'six', True):
            response = self.patch(self.box, {'boxes_per_dan': bad})
            self.assertEqual((response.status_code, response.get_json()['code']), (400, 'invalid_input'), bad)
        self.assertIsNone(self.set_of(self.box))
        self.assertEqual(self.patch(self.box, {'boxes_per_dan': '12'}).get_json()['sealed_set']['boxes_per_set'], 12)
        self.assertEqual(self.patch(self.box, {'boxes_per_dan': 6}, role='staff').status_code, 403)

    def test_a_box_with_no_id_or_a_taken_set_id_keeps_the_number_alone(self):
        with closing(self.connect()) as con:
            con.execute("INSERT INTO products (sku, jizhanming) VALUES ('TT0015-SET', '别的东西')")
            bare = con.execute("""INSERT INTO products (jizhanming, stock_form, stock_unit, identity_status)
                                  VALUES ('没编号', 'random_box', 'box', 'verified')""").lastrowid
            con.commit()
        for pid in (self.box, bare):
            saved = self.patch(pid, {'boxes_per_dan': 9})
            self.assertEqual((saved.status_code, saved.get_json()['sealed_set']), (200, None))
            self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', pid), (9,))
            self.assertIsNone(self.set_of(pid))

    def test_changing_the_number_corrects_the_set_and_keeps_the_old_size_on_record(self):
        made = self.one_tap(self.box, 6).get_json()
        first = self.set_of(self.box)[4]
        changed = self.patch(self.box, {'boxes_per_dan': 12}).get_json()['sealed_set']
        self.assertEqual((changed['change'], changed['set_sku'], changed['was'], changed['boxes_per_set']),
                         ('resized', 'TT0015-SET', 6, 12))
        # A new version says 12; the line that said 6 is still there. The set's price was box price x 6: it follows.
        set_id, sku, boxes, price, conversion, per_set, version = self.set_of(self.box)
        self.assertEqual((set_id, sku, boxes, price, per_set, version), (made['set_product_id'], 'TT0015-SET', 12, 251.88, 12, 2))
        self.assertNotEqual(conversion, first)
        self.assertEqual(self.row('SELECT output_per_input, version FROM product_conversions WHERE id=?', first), (6, 1))
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.box), (12,))
        # The price it had is kept in the price history.
        self.assertEqual(self.row('SELECT old_cents, new_cents FROM product_price_history WHERE product_id=? ORDER BY id DESC',
                                  set_id), (12594, 25188))
        # A set price someone set by hand stays.
        with closing(self.connect()) as con:
            con.execute('UPDATE products SET price=199 WHERE id=?', (made['set_product_id'],))
            con.commit()
        self.patch(self.box, {'boxes_per_dan': 6})
        self.assertEqual(self.set_of(self.box)[2:4], (6, 199))

    def test_a_set_keeps_its_number(self):
        made = self.one_tap(self.box, 6).get_json()
        cleared = self.patch(self.box, {'boxes_per_dan': None})
        self.assertEqual((cleared.status_code, cleared.get_json()['code']), (409, 'set_size_required'))
        self.assertIn('TT0015-SET', cleared.get_json()['error'])
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.box), (6,))
        # The refused save wrote nothing else either.
        refused = self.patch(self.box, {'notes': '不该存', 'boxes_per_dan': None})
        self.assertEqual(refused.status_code, 409)
        self.assertNotEqual(self.row('SELECT notes FROM products WHERE id=?', self.box), ('不该存',))
        # The set's own edit window cannot part it from its box: the number is changed on the box.
        own = self.patch(made['set_product_id'], {'notes': '整端', 'boxes_per_dan': 24})
        self.assertEqual((own.status_code, own.get_json()['sealed_set']), (200, None))
        self.assertEqual(self.set_of(self.box)[2:6:3], (6, 6))
        # A box that never had the number its set has takes it on its next save; the set is not touched.
        with closing(self.connect()) as con:
            con.execute('UPDATE products SET boxes_per_dan=NULL WHERE id=?', (self.box,))
            con.commit()
        untouched = self.snapshot(['product_conversions'])
        healed = self.patch(self.box, {'notes': 'x', 'boxes_per_dan': None}).get_json()['sealed_set']
        self.assertEqual((healed['change'], healed['boxes_per_set']), ('aligned', 6))
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', self.box), (6,))
        self.assertEqual(self.snapshot(['product_conversions']), untouched)

    def test_a_number_that_already_differs_from_the_set_is_left_alone_until_someone_changes_it(self):
        # A box whose typed number and set size parted before this rule: an edit of something else resizes nothing.
        made = self.one_tap(self.box, 6).get_json()
        with closing(self.connect()) as con:
            con.execute('UPDATE products SET boxes_per_dan=10 WHERE id=?', (self.box,))
            con.execute('UPDATE products SET boxes_per_dan=9 WHERE id=?', (made['set_product_id'],))
            con.commit()
        before = self.snapshot(['product_conversions'])
        saved = self.patch(self.box, {'notes': 'x', 'boxes_per_dan': 10})
        self.assertEqual((saved.status_code, saved.get_json()['sealed_set']), (200, None))
        self.assertEqual(self.snapshot(['product_conversions']), before)
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', made['set_product_id']), (9,))
        # Typing the set's own size on the box puts the box right and replaces nothing on the set.
        fixed = self.patch(self.box, {'boxes_per_dan': 6}).get_json()['sealed_set']
        self.assertEqual((fixed['change'], self.snapshot(['product_conversions'])), ('aligned', before))
        self.assertEqual(self.row('SELECT boxes_per_dan FROM products WHERE id=?', made['set_product_id']), (9,))

    def test_a_new_blind_box_with_its_number_gets_its_set_in_the_same_save(self):
        headers = {**self.headers('manager'), 'Idempotency-Key': 'new-1'}
        body = {'sku': 'PM0901', 'jizhanming': '新系列', 'price': 15.99, 'product_type': '盲盒', 'boxes_per_dan': 12}
        created = self.client.post('/api/products', json=body, headers=headers)
        self.assertEqual(created.status_code, 201, created.get_json())
        result = created.get_json()
        self.assertEqual((result['sealed_set']['change'], result['sealed_set']['set_sku']), ('created', 'PM0901-SET'))
        self.assertEqual(self.row('SELECT stock_form, stock_unit, identity_status, boxes_per_dan FROM products WHERE id=?',
                                  result['id']), ('random_box', 'box', 'verified', 12))
        self.assertEqual(self.set_of(result['id'])[1:6:2], ('PM0901-SET', 191.88, 12))
        # Create pressed again after a lost answer: the same product and set, not a second pair.
        self.assertEqual(self.client.post('/api/products', json=body, headers=headers).get_json(), result)
        self.assertEqual(self.row("SELECT COUNT(*) FROM products WHERE sku LIKE 'PM0901%'"), (2,))
        # Not a blind box, or no number: no set, and a bad number is refused before anything is made.
        plain = self.client.post('/api/products', json={'sku': 'AC0900', 'jizhanming': '挂件', 'boxes_per_dan': 6},
                                 headers=self.headers('manager')).get_json()
        self.assertEqual((plain['sealed_set'], self.row('SELECT boxes_per_dan FROM products WHERE id=?', plain['id'])),
                         (None, (6,)))
        bad = self.client.post('/api/products', json={'sku': 'PM0902', 'product_type': '盲盒', 'boxes_per_dan': 0},
                               headers=self.headers('manager'))
        self.assertEqual(bad.status_code, 400)
        self.assertIsNone(self.row("SELECT 1 FROM products WHERE sku='PM0902'"))

    def test_the_activity_line_shows_the_set_the_save_made(self):
        self.patch(self.box, {'notes': '万圣节', 'boxes_per_dan': 8})
        with closing(self.connect()) as con:
            entry = con.execute("SELECT id FROM activity_log WHERE endpoint='products.update_product'").fetchone()[0]
        opened = self.client.get(f'/api/activity/{entry}', headers=self.headers('admin')).get_json()
        records = {(record['op'], record['label']) for record in opened['changes']['records']}
        self.assertEqual(records, {('edit', 'TT0015 米菲万圣节'), ('add', 'TT0015-SET 米菲万圣节 整端')})


class UsedSetSizeTests(test_stock_moves.StockMoveTests):
    """DT live: 30 Echo boxes on the floor, 2 Echo sets (12 boxes each) upstairs."""

    def test_a_set_already_opened_keeps_its_old_size_and_opens_at_the_new_one_from_now_on(self):
        self.move('upstairs', 'floor', [{'product_id': self.box, 'sets': 1}], 'm-1')
        self.assertEqual((self.at(self.set, 'upstairs'), self.at(self.box, 'floor')), (1, 42))
        with closing(self.connect()) as con:
            # A sale that opened a set records the conversion it used; that row can never be changed.
            conversion = con.execute('SELECT id FROM product_conversions WHERE source_product_id=?', (self.set,)).fetchone()[0]
            document = con.execute(
                """INSERT INTO inventory_documents(kind, request_key, payload_hash, actor_sub, business_date, status)
                   VALUES ('open_set', 'used-1', 'hash', 'auth0|staff', '2026-09-08', 'building')""").lastrowid
            con.execute(
                """INSERT INTO inventory_document_lines(document_id, line_no, product_id, native_unit, quantity,
                       to_location_id, to_disposition, to_version, conversion_id, conversion_factor)
                   VALUES (?, 1, ?, 'set', 1, ?, 'saleable', 0, ?, 12)""",
                (document, self.set, self.locations['floor'], conversion))
            con.commit()
        response = self.client.patch(f'/api/products/{self.box}', json={'boxes_per_dan': 6}, headers=self.headers('manager'))
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual((response.get_json()['sealed_set']['change'], response.get_json()['sealed_set']['was']), ('resized', 12))
        with closing(self.connect()) as con:
            versions = [tuple(row) for row in con.execute(
                'SELECT version, output_per_input FROM product_conversions WHERE source_product_id=? ORDER BY version',
                (self.set,))]
            sizes = [row[0] for row in con.execute('SELECT boxes_per_dan FROM products WHERE id IN (?, ?)',
                                                   (self.box, self.set))]
        # The conversion a stock document used is kept as it was; the correction is a new version.
        self.assertEqual((versions, sizes), ([(1, 12), (2, 6)], [6, 6]))
        # Stock did not move: one set upstairs, 42 boxes on the floor. The next set opens as 6.
        self.assertEqual((self.at(self.set, 'upstairs'), self.at(self.box, 'floor')), (1, 42))
        self.move('upstairs', 'floor', [{'product_id': self.box, 'sets': 1}], 'm-2')
        self.assertEqual((self.at(self.set, 'upstairs'), self.at(self.box, 'floor')), (0, 48))

    def test_move_stock_offers_the_typed_number_for_a_box_that_has_no_set_yet(self):
        with closing(self.connect()) as con:
            fresh = con.execute(
                """INSERT INTO products (sku, jizhanming, price, boxes_per_dan, stock_form, stock_unit, identity_status)
                   VALUES ('PM0950', '新到盲盒', 15, 8, 'random_box', 'box', 'verified')""").lastrowid
            con.commit()

        def asked(product):
            answer = self.client.get(f'/api/stock-moves/products/{product}?store_id={self.dt}', headers=self.headers())
            self.assertEqual(answer.status_code, 200, answer.get_json())
            return answer.get_json()

        # 移货 → 新到的货: 每端 starts at the 盒/端 already typed, so nobody types it twice.
        self.assertEqual((asked(fresh)['can_have_set'], asked(fresh)['set_size']), (True, 8))
        # A box that has its set is asked nothing: the set's own number is used.
        echo = asked(self.box)
        self.assertEqual((echo['can_have_set'], echo['set_size'], echo['per_set']), (False, None, 12))


if __name__ == '__main__':
    unittest.main()
