"""POP MART sales on popcore.ca (owner, 2026-11-30, MarmaladeW/popcore-work#91): "find the things that we sell cheaper
than POPMART, and put them in sales, and mark the original price as POPMART's price, and we mark a sale that discounts
to our price". The website sync writes POP MART Canada's price as the regular price and POPCORE's price as the sale
price, only while an admin has the POP MART sales on and the newest Canada list is at most eight days old."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest import mock

from test_website_sync import WebsiteCase

import popmart_prices
import website_sync
from blueprints import popmart_prices as popmart_routes


def _sql(moment):
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


class PopmartSaleTests(WebsiteCase):

    def setUp(self):
        super().setUp()
        self.app.register_blueprint(popmart_routes.bp)
        self.popcore_price(self.box, 20.99, 'Echo Clover', boxes=12)
        self.popcore_price(self.set, 999.99, boxes=12)  # never read: the set is 12 x the box
        self.popcore_price(self.item, 15.00, 'Bear Clover')
        self.woo.set_price(11, '20.99')
        self.woo.set_price(12, '251.88')
        self.woo.set_price(20, '15.00')
        # POP MART Canada: Echo dearer for the box and the set, Bear cheaper.
        self.popmart({('Echo', 'Single box'): 2299, ('Echo', 'Whole Set'): 27588, ('Bear', ''): 1400})

    def popmart(self, prices, days_ago=1):
        """A good POP MART Canada read finished `days_ago` days ago, with these {(title, option): cents}."""
        finished = datetime.now(timezone.utc) - timedelta(days=days_ago)
        with closing(self.connect()) as con:
            con.execute('DELETE FROM popmart_items')
            read = con.execute("""INSERT INTO popmart_reads(region, trigger, started_at, finished_at, status, products, options)
                                  VALUES ('ca', 'manual', ?, ?, 'ok', ?, ?)""",
                               (_sql(finished), _sql(finished), len({title for title, _ in prices}), len(prices))).lastrowid
            for number, ((title, option), cents) in enumerate(prices.items()):
                con.execute("""INSERT INTO popmart_items(region, option_id, popmart_id, title, title_norm, option_title,
                                   price_cents, in_stock, read_id) VALUES ('ca', ?, ?, ?, ?, ?, ?, 1, ?)""",
                            (str(number), title, title, popmart_prices.norm(title), option, cents, read))
            con.commit()

    def sales(self, on, role='admin'):
        return self.client.post('/api/popmart-prices/sales', json={'on': on}, headers=self.headers(role))

    def written(self):
        return {update['id']: (update.get('regular_price'), update.get('sale_price'),
                               next((meta['value'] for meta in update.get('meta_data', ())
                                     if meta['key'] == website_sync.POPMART_META), None))
                for _, update in self.woo.writes if 'regular_price' in update}

    def test_cheaper_items_go_on_sale_with_popmart_price_as_the_regular_price(self):
        self.turn_on()
        self.assertEqual(self.woo.writes, [])  # the sales are off until an admin switches them on
        self.assertEqual(self.sales(True, role='manager').status_code, 403)
        response = self.sales(True)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(response.get_json()['sales']['on'])
        self.assertEqual(self.preview()['popmart_sales'], {'on': True, 'items': 2, 'changes': 2, 'ending': 0})
        self.run_sync()
        # The box and its Whole Set: POP MART's price above, POPCORE's as the sale. Bear is dearer here: untouched.
        self.assertEqual(self.written(), {11: ('22.99', '20.99', '2299'), 12: ('275.88', '251.88', '27588')})
        with closing(self.connect()) as con:
            log = [tuple(row) for row in con.execute(
                'SELECT wc_id, old_cents, new_cents, popmart_cents FROM website_price_writes ORDER BY wc_id')]
        self.assertEqual(log, [(11, 2099, 2099, 2299), (12, 25188, 25188, 27588)])  # our own price is unchanged
        self.woo.writes.clear()
        self.run_sync()
        self.assertEqual(self.woo.writes, [])  # nothing again once it is there
        # It holds after the website is read again, from the mark on each item.
        self.client.post('/api/website/refresh', headers=self.headers('admin'))
        self.run_sync()
        self.assertEqual(self.woo.writes, [])

        # POPCORE's price goes up: the sale follows it, and the Whole Set is still judged by its box's own price
        # (12 x 21.49), never by the POP MART price above the box's sale.
        self.popcore_price(self.box, 21.49, 'Echo Clover', boxes=12)
        self.run_sync()
        self.assertEqual(self.held_reasons(), {})
        self.assertEqual(self.written(), {11: ('22.99', '21.49', '2299'), 12: ('275.88', '257.88', '27588')})

        # POP MART's box comes down to our price: that sale ends, the regular price is ours again, and the Whole Set's
        # sale ends with its box's (owner, 2026-12-02), though POP MART's set is still dearer.
        self.woo.writes.clear()
        self.popmart({('Echo', 'Single box'): 2149, ('Echo', 'Whole Set'): 27588, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.written(), {11: ('21.49', '', ''), 12: ('257.88', '', '')})
        self.assertEqual(self.woo.item(11)['sale_price'], '')

        # Switched off: every POP MART sale ends at the next write.
        self.popmart({('Echo', 'Single box'): 2299, ('Echo', 'Whole Set'): 27588, ('Bear', ''): 1400})
        self.run_sync()
        self.woo.writes.clear()
        self.assertEqual(self.sales(False).status_code, 200)
        self.run_sync()
        self.assertEqual(self.written(), {11: ('21.49', '', ''), 12: ('257.88', '', '')})
        self.assertEqual(self.preview()['popmart_sales'], {'on': False, 'items': 0, 'changes': 0, 'ending': 0})

    def test_less_than_five_percent_off_is_no_sale(self):
        """Owner, 2026-12-02: "for the ones that are $0.04 lower than POPMART, dont list it", then, asked about $4.91
        off a $334.90 MEGA: "No, need 5% off". Our .95 against POP MART's .99 is no sale; a sale made that way before
        ends; 4.97% off is no sale, 5.01% is."""
        self.popcore_price(self.box, 22.95, 'Echo Clover', boxes=12)
        self.woo.set_price(11, '22.95')
        self.woo.set_price(12, '275.40')  # 12 x 22.95, against POP MART's 275.88: 48 cents, 4 a box
        self.turn_on()
        self.sales(True)
        # As the release of 1 Dec 2026 did, with no minimum: the box and its set went on sale for 4 cents.
        with mock.patch.object(website_sync, 'POPMART_SALE_MIN_PCT', 0):
            self.run_sync()
        self.assertEqual(self.written(), {11: ('22.99', '22.95', '2299'), 12: ('275.88', '275.40', '27588')})

        # Now both end at the next write: the regular price is ours again, the sale and the mark are emptied.
        self.woo.writes.clear()
        self.assertEqual(self.preview()['popmart_sales'], {'on': True, 'items': 0, 'changes': 0, 'ending': 2})
        self.run_sync()
        self.assertEqual(self.held_reasons(), {})
        self.assertEqual(self.written(), {11: ('22.95', '', ''), 12: ('275.40', '', '')})
        self.woo.writes.clear()
        self.run_sync()
        self.assertEqual(self.woo.writes, [])

        # POP MART at 24.15: 22.95 is 4.97% off, no sale.
        self.popmart({('Echo', 'Single box'): 2415, ('Echo', 'Whole Set'): 28980, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.woo.writes, [])

        # POP MART at 24.16: 5.01% off is a sale, and its Whole Set (12 x 24.16, 5.01% off too) goes with it.
        self.popmart({('Echo', 'Single box'): 2416, ('Echo', 'Whole Set'): 28992, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.written(), {11: ('24.16', '22.95', '2416'), 12: ('289.92', '275.40', '28992')})

    def test_the_same_price_is_no_sale_and_a_whole_set_goes_with_its_box(self):
        """Owner, 2026-12-02: "there are prices that are the same that are being listed too". On 2 Dec the CRYBABY
        Plush Card Holder was on /sales at $26.99 against $26.99: its box was POP MART's price and only its Whole Set
        (6 x $26.99) was under POP MART's set ($167.88). The shop shows the box's price, so the set waits for its box,
        however far under POP MART's set it is."""
        self.popcore_price(self.item, 14.00, 'Bear Clover')
        self.woo.set_price(20, '14.00')
        # The box at POP MART's price, the set 6.7% under POP MART's set, Bear at POP MART's price.
        self.popmart({('Echo', 'Single box'): 2099, ('Echo', 'Whole Set'): 27000, ('Bear', ''): 1400})
        self.turn_on()
        self.sales(True)
        self.run_sync()
        self.assertEqual(self.written(), {})
        self.assertEqual(self.preview()['popmart_sales']['items'], 0)

        # The box cheaper too: now both go on sale.
        self.popmart({('Echo', 'Single box'): 2299, ('Echo', 'Whole Set'): 27000, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.written(), {11: ('22.99', '20.99', '2299'), 12: ('270.00', '251.88', '27000')})

        # The box back at POP MART's price: the set's sale ends with the box's.
        self.woo.writes.clear()
        self.popmart({('Echo', 'Single box'): 2099, ('Echo', 'Whole Set'): 27000, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.written(), {11: ('20.99', '', ''), 12: ('251.88', '', '')})

        # The box 8.7% off but the set only 3.1% under POP MART's: the box alone is on sale.
        self.woo.writes.clear()
        self.popmart({('Echo', 'Single box'): 2299, ('Echo', 'Whole Set'): 26000, ('Bear', ''): 1400})
        self.run_sync()
        self.assertEqual(self.written(), {11: ('22.99', '20.99', '2299')})

    def test_never_over_a_sale_set_on_the_website_and_never_on_an_old_list(self):
        self.woo.set_price(11, '20.99', '18.99')  # someone's own sale on the box
        self.turn_on()
        self.sales(True)
        self.run_sync()
        self.assertEqual(self.written(), {12: ('275.88', '251.88', '27588')})
        self.assertEqual(self.woo.item(11)['sale_price'], '18.99')

        # The newest Canada list is nine days old: POP MART's price is no longer shown, the sale ends.
        self.woo.writes.clear()
        self.popmart({('Echo', 'Single box'): 2299, ('Echo', 'Whole Set'): 27588}, days_ago=9)
        self.run_sync()
        self.assertEqual(self.written(), {12: ('251.88', '', '')})
        self.assertEqual(self.woo.item(11)['sale_price'], '18.99')  # the website's own sale stays

    def test_a_sale_cleared_on_the_website_is_set_again(self):
        """Clearing a POP MART sale on the website would leave POP MART's price as the price customers pay. It is set
        again at the next write after the website is read."""
        self.turn_on()
        self.sales(True)
        self.run_sync()
        self.woo.writes.clear()
        self.woo.set_price(11, sale='')
        self.client.post('/api/website/refresh', headers=self.headers('admin'))
        self.run_sync()
        self.assertEqual(self.written(), {11: ('22.99', '20.99', '2299')})

    def test_listing_shows_the_switch_and_how_fresh_the_list_is(self):
        listing = self.client.get('/api/popmart-prices', headers=self.headers('manager')).get_json()
        self.assertEqual(listing['sales'], {'on': False, 'fresh': True, 'max_age_days': 8})
        self.popmart({('Echo', 'Single box'): 2299}, days_ago=9)
        with closing(self.connect()) as con:
            self.assertFalse(popmart_prices._fresh(con))
            popmart_prices.set_sales(con, True)
            self.assertEqual(popmart_prices.sale_prices(con), {})
