"""A product's designs and its 整端 follow it (owner, 2026-12-02, popcore-work#207 A4): renaming a box no longer
leaves them on the old words, and a design renamed in 编辑 Edit takes its 记账名 and full name with it."""
from contextlib import closing

from support import IsolatedApiCase


class NamesFollowTests(IsolatedApiCase):
    def setUp(self):
        super().setUp()
        with closing(self.connect()) as con:
            self.box = con.execute(
                """INSERT INTO products (sku, jizhanming, name_cn_en, price, ip_series, product_type, brand,
                                         stock_form, stock_unit, identity_status)
                   VALUES ('TT0900', '南瓜节', 'Pumpkin Party', 20.99, 'Miffy', '盲盒', 'TOP TOY',
                           'random_box', 'box', 'verified')""").lastrowid
            con.commit()
        made = self.post(f'/api/products/{self.box}/designs', {'design_names': ['南瓜', '隐藏 幽灵']}, 'd-1')
        self.assertEqual(made.status_code, 201, made.get_json())
        self.pumpkin, self.ghost = made.get_json()['product_ids']
        made = self.post(f'/api/products/{self.box}/sealed-set', {'boxes_per_set': 6}, 's-1')
        self.assertEqual(made.status_code, 201, made.get_json())
        self.set = self.one('SELECT id FROM products WHERE sku=?', 'TT0900-SET')[0]

    def post(self, path, body, key):
        return self.client.post(path, json=body, headers={**self.headers('manager'), 'Idempotency-Key': key})

    def patch(self, pid, body):
        return self.client.patch(f'/api/products/{pid}', json=body, headers=self.headers('manager'))

    def one(self, sql, *args):
        with closing(self.connect()) as con:
            return tuple(con.execute(sql, args).fetchone())

    def names(self, pid):
        return self.one('SELECT jizhanming, name_cn_en FROM products WHERE id=?', pid)

    def test_renaming_the_box_renames_its_designs_and_its_set(self):
        self.assertEqual(self.names(self.ghost), ('南瓜节 隐藏 幽灵', 'Pumpkin Party · 幽灵 (Secret)'))
        prices = self.one('SELECT GROUP_CONCAT(price) FROM products WHERE id IN (?, ?, ?)', self.pumpkin, self.ghost, self.set)
        response = self.patch(self.box, {'jizhanming': '南瓜派对', 'name_cn_en': 'Pumpkin Party 2026',
                                         'ip_series': 'Miffy 米菲', 'brand': 'TOP TOY', 'product_type': '盲盒'})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.names(self.pumpkin), ('南瓜派对 南瓜', 'Pumpkin Party 2026 · 南瓜'))
        self.assertEqual(self.names(self.ghost), ('南瓜派对 隐藏 幽灵', 'Pumpkin Party 2026 · 幽灵 (Secret)'))
        self.assertEqual(self.names(self.set), ('南瓜派对 整端', 'Pumpkin Party 2026 · Whole Set'))
        for pid in (self.pumpkin, self.ghost, self.set):
            ip, blob = self.one('SELECT ip_series, search_blob FROM products WHERE id=?', pid)
            self.assertEqual(ip, 'Miffy 米菲')
            self.assertIn('南瓜派对', blob)
            self.assertNotIn('南瓜节', blob)
        # Prices are their own: nothing here moves them.
        self.assertEqual(self.one('SELECT GROUP_CONCAT(price) FROM products WHERE id IN (?, ?, ?)',
                                  self.pumpkin, self.ghost, self.set), prices)
        # A save that renames nothing touches nothing.
        self.patch(self.box, {'notes': 'x', 'jizhanming': '南瓜派对'})
        self.assertEqual(self.names(self.set), ('南瓜派对 整端', 'Pumpkin Party 2026 · Whole Set'))

    def test_a_name_somebody_typed_by_hand_is_left_alone(self):
        self.assertEqual(self.patch(self.pumpkin, {'jizhanming': '南瓜头'}).status_code, 200)
        self.assertEqual(self.patch(self.set, {'name_cn_en': 'Pumpkin Party Display', 'brand': 'Miffy Studio'}).status_code, 200)
        response = self.patch(self.box, {'jizhanming': '南瓜派对', 'name_cn_en': 'Pumpkin Party 2026', 'brand': 'Dreams'})
        self.assertEqual(response.status_code, 200, response.get_json())
        # Each field on its own: the typed one stays, the one still as the box gave it follows.
        self.assertEqual(self.names(self.pumpkin), ('南瓜头', 'Pumpkin Party 2026 · 南瓜'))
        self.assertEqual(self.names(self.set), ('南瓜派对 整端', 'Pumpkin Party Display'))
        self.assertEqual(self.one('SELECT brand FROM products WHERE id=?', self.set), ('MIFFY STUDIO',))  # brands are kept in one spelling
        self.assertEqual(self.one('SELECT brand FROM products WHERE id=?', self.ghost),
                         self.one('SELECT brand FROM products WHERE id=?', self.box))

    def test_a_design_renamed_in_edit_takes_its_two_names_with_it(self):
        # The window sends every field: the two names still read the old words.
        old = dict(zip(('jizhanming', 'name_cn_en'), self.names(self.pumpkin)))
        response = self.patch(self.pumpkin, {**old, 'design_name': '南瓜灯', 'notes': ''})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.one('SELECT design_name, jizhanming, name_cn_en FROM products WHERE id=?', self.pumpkin),
                         ('南瓜灯', '南瓜节 南瓜灯', 'Pumpkin Party · 南瓜灯'))
        self.assertIn('南瓜灯', self.one('SELECT search_blob FROM products WHERE id=?', self.pumpkin)[0])
        # A 记账名 typed in the same save is the person's own word.
        response = self.patch(self.pumpkin, {'design_name': '大南瓜', 'jizhanming': '大南瓜头',
                                             'name_cn_en': 'Pumpkin Party · 南瓜灯'})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(self.names(self.pumpkin), ('大南瓜头', 'Pumpkin Party · 大南瓜'))
        # A name the series already has is refused, and nothing is renamed.
        taken = self.patch(self.pumpkin, {'design_name': '隐藏 幽灵'})
        self.assertEqual(taken.status_code, 409, taken.get_json())
        self.assertEqual(self.one('SELECT design_name FROM products WHERE id=?', self.pumpkin), ('大南瓜',))

    def test_a_pasted_rename_is_followed_once_the_whole_paste_is_in(self):
        text = 'SKU,记账名,产品名称\nTT0900,南瓜派对,Pumpkin Party 2026\nTT0900-02,幽灵本人,Pumpkin Party · 幽灵 (Secret)\n'
        preview = self.client.post('/api/products/import/preview', headers=self.headers('manager'), json={'text': text})
        self.assertEqual(preview.status_code, 200, preview.get_json())
        confirm = self.client.post('/api/products/import/confirm', headers=self.headers('manager'),
                                   json={'rows': preview.get_json()['rows']})
        self.assertEqual(confirm.status_code, 200, confirm.get_json())
        # The design the paste did not name follows; the one it named keeps the pasted 记账名.
        self.assertEqual(self.names(self.pumpkin), ('南瓜派对 南瓜', 'Pumpkin Party 2026 · 南瓜'))
        self.assertEqual(self.names(self.ghost), ('幽灵本人', 'Pumpkin Party 2026 · 幽灵 (Secret)'))
        self.assertEqual(self.names(self.set), ('南瓜派对 整端', 'Pumpkin Party 2026 · Whole Set'))

    def test_the_activity_line_shows_what_followed(self):
        self.patch(self.box, {'jizhanming': '南瓜派对'})
        with closing(self.connect()) as con:
            changes = con.execute("SELECT changes FROM activity_log WHERE endpoint='products.update_product' "
                                  'ORDER BY id DESC LIMIT 1').fetchone()[0]
        self.assertIn('南瓜派对 整端', changes)
        self.assertIn('南瓜派对 南瓜', changes)

    def test_the_old_name_of_a_followed_product_still_finds_it(self):
        with closing(self.connect()) as con:
            # Another product already answers to the set's old name: that name is left to it.
            other = con.execute("INSERT INTO products (sku, jizhanming) VALUES ('AC0901', '别的')").lastrowid
            con.execute("INSERT INTO product_aliases (product_id, alias, alias_norm) VALUES (?, '南瓜节 整端', ?)",
                        (other, self.norm('南瓜节 整端')))
            con.commit()
        self.assertEqual(self.patch(self.box, {'jizhanming': '南瓜派对'}).status_code, 200)
        with closing(self.connect()) as con:
            kept = {(row[0], row[1]) for row in con.execute('SELECT product_id, alias FROM product_aliases')}
        self.assertEqual(kept, {(self.pumpkin, '南瓜节 南瓜'), (self.ghost, '南瓜节 隐藏 幽灵'), (other, '南瓜节 整端')})
        # A design renamed in the edit window keeps the 记账名 it had as an other name too.
        old = dict(zip(('jizhanming', 'name_cn_en'), self.names(self.pumpkin)))
        self.assertEqual(self.patch(self.pumpkin, {**old, 'design_name': '南瓜灯'}).status_code, 200)
        self.assertEqual(self.one('SELECT COUNT(*) FROM product_aliases WHERE product_id=? AND alias=?',
                                  self.pumpkin, '南瓜派对 南瓜'), (1,))

    @staticmethod
    def norm(text):
        from matcher import clean_name, normalize
        return normalize(clean_name(text))

    def test_an_edit_save_that_touches_nothing_changes_nothing(self):
        """The app is in production (owner, 2026-12-02): opening 编辑 Edit and pressing Save must write nothing."""
        with closing(self.connect()) as con:
            plush = con.execute(
                """INSERT INTO products (sku, jizhanming, price, brand, boxes_per_dan, release_date, hidden_count,
                                         stock_form, stock_unit, identity_status)
                   VALUES ('PM0960', '大娃', 99, 'POPMART', 4, '2025/01/16', 2, 'ordinary', 'piece', 'verified')""").lastrowid
            untyped = con.execute(
                """INSERT INTO products (sku, jizhanming, price, product_type, boxes_per_dan, release_date)
                   VALUES ('PM0961', '没核对盲盒', 10, '盲盒（杂项）', 6, '2025-03-01')""").lastrowid
            con.commit()

        def stored():
            with closing(self.connect()) as con:
                rows = {}
                for table in ('products', 'product_conversions', 'product_series', 'product_aliases', 'stock',
                              'inventory_balances', 'product_price_history', 'design_price_history'):
                    try:
                        found = [dict(row) for row in con.execute(f'SELECT * FROM {table} ORDER BY 1')]
                    except Exception:  # a table this build does not have
                        continue
                    for row in found:
                        row.pop('search_blob', None)  # rebuilt from the names on every save, never typed
                    rows[table] = found
                return rows

        # What the window sends: every field it shows, each with the value it loaded. (A brand not in the house
        # spelling is put into it on any save, by the brand clean-up of 2026-11-21: these are already in it.)
        shown = ('jizhanming', 'name_cn_en', 'ip_series', 'product_type', 'price', 'brand', 'release_date', 'notes',
                 'series_id', 'identity_status', 'stock_form', 'stock_unit', 'design_name')
        blind = ('boxes_per_dan', 'hidden_count', 'hidden_has_small', 'hidden_has_large')
        before = stored()
        for pid in (self.box, self.pumpkin, self.ghost, self.set, plush, untyped):
            with closing(self.connect()) as con:
                row = dict(con.execute('SELECT * FROM products WHERE id=?', (pid,)).fetchone())
            is_set, is_box = row['stock_form'] == 'sealed_set', row['stock_form'] == 'random_box' or row['product_type'] == '盲盒'
            fields = shown + (blind if is_box and not is_set else ())
            response = self.patch(pid, {key: row[key] for key in fields})
            self.assertEqual(response.status_code, 200, (row['sku'], response.get_json()))
            self.assertEqual(response.get_json()['sealed_set'], None, row['sku'])
            self.assertEqual(stored(), before, row['sku'])
