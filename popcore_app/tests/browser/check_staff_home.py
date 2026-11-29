"""Staff entrance and event recording, isolated synthetic API responses only."""
import asyncio
import re
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

from playwright.async_api import async_playwright, expect
from check_foundation import BASE, FRONTEND, HERE, context_with_api, wait_for_server
from check_attendance import at_store, fixture
from check_checkout_focus import checkout

OUT = Path(__file__).resolve().parents[3] / '.local/staff-home/browser'


async def actual_event_api(browser):
    """Exercise the real UI -> Flask -> SQLite cash boundary with disposable data."""
    from contextlib import closing
    from threading import Thread
    from urllib.parse import urlsplit
    from werkzeug.serving import make_server
    sys.path.insert(0, str(HERE.parent))
    from test_store_events import StoreEventsTests
    from closing_operations import cash_summary
    fixture_case = StoreEventsTests()
    fixture_case.setUp()
    server = make_server('127.0.0.1', 5058, fixture_case.app)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    config = OUT.parent / 'actual-vite.mjs'
    config.write_text(f"import config from {json.dumps(str(HERE/'vite.config.mjs'))}; export default {{...config,server:{{...config.server,port:5178,proxy:{{'/api':'http://127.0.0.1:5058'}}}}}}")
    vite = subprocess.Popen(['node', 'node_modules/vite/bin/vite.js', '--config', str(config)], cwd=FRONTEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                _, writer = await asyncio.open_connection('127.0.0.1', 5178)
                writer.close()
                await writer.wait_closed()
                break
            except OSError:
                await asyncio.sleep(.1)
        else:
            raise RuntimeError('Actual API browser server did not start')
        context = await browser.new_context(viewport={'width': 390, 'height': 844})
        await context.add_init_script("window.__FOUNDATION_AUTH={role:'staff',token:'staff'};localStorage.setItem('popcore_selected_store',JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
        page = await context.new_page()
        async def local_only(route):
            if urlsplit(route.request.url).hostname in ('127.0.0.1', 'localhost'):
                await route.continue_()
            else:
                await route.abort()
        await page.route('**/*', local_only)
        # 换现金 lives in 买单 Checkout now.
        await page.goto('http://127.0.0.1:5178/checkout/cash-exchange')
        await page.get_by_role('textbox', name='换出现金 Cash given (CAD)').fill('20.00')
        await page.get_by_role('textbox', name='付款参考号 Payment reference').fill('LOCAL-TEST-ONLY')
        await page.locator('.pc-exchange-tender').get_by_text('Card', exact=True).click()
        await expect(page.get_by_role('textbox', name='换出现金 Cash given (CAD)')).to_have_value('20.00')
        await page.get_by_role('checkbox', name='I received this digital payment and handed over the same amount in cash.').check()
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page).to_have_url('http://127.0.0.1:5178/')
        await expect(page.get_by_role('region', name='Recent records')).to_contain_text('$20.00')
        with closing(fixture_case.connect()) as con:
            assert con.execute('SELECT COUNT(*) FROM store_events').fetchone()[0] == 1
            assert con.execute('SELECT SUM(amount_cents) FROM cash_events').fetchone()[0] == 2000
            assert con.execute('SELECT COUNT(*) FROM sale_documents').fetchone()[0] == 0
            assert cash_summary(con, fixture_case.store_id, fixture_case.today, 0)['expected_drawer_cents'] == 63000
        await page.get_by_role('navigation', name='Store actions').get_by_role('link', name='汇总', exact=False).click()
        await expect(page.get_by_label('Summary text')).to_contain_text('LOCAL-TEST-ONLY')
        await page.screenshot(path=OUT / 'actual-summary-390.png', full_page=True)
        await context.close()
    finally:
        vite.terminate()
        vite.wait(timeout=10)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        fixture_case.tearDown()
        fixture_case.doCleanups()


async def flow(browser, width):
    state = {'day': '2026-09-16', 'events': []}
    original = fixture(state)

    def api(path, query, request):
        if path == '/api/store-events':
            if request.method == 'POST':
                body = dict(request.post_data_json)
                assert body['store_id'] == 1
                lines = body.pop('lines', None)   # a display arrival lists several products, one event each
                events = []
                for line in lines or [{}]:
                    events.append(dict(body, **line, id=len(state['events'])+1, actor_name='Cashier', created_at='2026-09-16T14:00:00Z',
                                       business_date=state['day'], product_name='Test Product'))
                    state['events'].append(events[-1])
                return {'events': events} if lines else events[0]
            return dict(business_date=state['day'], scope='personal', events=state['events'],
                        checkouts=[], receipts=[], transfers=[], summary_text='2026.9.16 DT\n娃娃机：\nTest Product*1')
        if path == '/api/products/search':
            return [dict(id=1, sku='TEST-1', jizhanming='Test Product', stock_unit='piece'),
                    dict(id=2, sku='TEST-2', jizhanming='Second Product', stock_unit='piece')]
        if path == '/api/inventory/locations':
            assert 'store_code=DT' in query, query
            return [dict(id=code_id, store_id=1, store_code='DT', code=code, name=name, is_active=1, opening_verified=1)
                    for code_id, code, name in ((5, 'claw', 'Claw machine'), (1, 'floor', 'Floor'), (2, 'upstairs', 'Upstairs'))]
        if path == '/api/checkouts/access':
            return dict(business_date=state['day'], role='staff',
                        live_stores=[dict(id=1, code='DT', name='Downtown')], history_stores=[])
        if path == '/api/checkouts':
            return dict(orders=[checkout()], staff=[], next_before_id=None, clover=dict(connected=False))
        if path == '/api/checkouts/1':
            return checkout()
        return original(path, query, request)

    state['api_payload'] = api
    context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 844}, auth={'role': 'staff'})
    await at_store(context)  # 打卡 sends the phone's location
    await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    await page.clock.install(time=datetime(2026, 9, 16, 14, tzinfo=timezone.utc))
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    async def open_claw():
        # The claw machine is a location inside 库存 Inventory now.
        await page.goto(BASE + '/stock/claw')
    try:
        await page.goto(BASE + '/')
        actions = page.get_by_role('navigation', name='Store actions')
        # 收工 (owner, 2026-11-28): 晚盘, 夜间补货 and the 审核, the night's jobs.
        await expect(actions.get_by_role('link')).to_have_count(5)
        for name in ['记一笔', '移货', '库存', '收工', '汇总']:
            await expect(actions.get_by_role('link', name=name, exact=False)).to_be_visible()
        # The big tile is 记一笔 now (owner, 2026-11-21: it replaces 随手记); 买单 stays in the menu.
        await expect(actions.get_by_role('link', name='记一笔', exact=False)).to_have_attribute('href', '/sales/quick')
        await expect(page.get_by_role('button', name='Punch in', exact=True)).to_be_visible()
        await page.get_by_role('button', name='Punch in', exact=True).click()
        await expect(page.get_by_role('region', name="Today's attendance")).to_have_count(0)
        await page.screenshot(path=OUT / f'home-{width}.png', full_page=True)
        await page.goto(BASE + '/checkout')
        await expect(page.get_by_role('heading', name='买单', exact=True)).to_be_visible()
        await page.get_by_role('button', name='Register 1', exact=False).click()
        # The order opens with its payment panel: every tender already priced by the server.
        await expect(page.get_by_role('group', name='How is the customer paying?')).to_be_visible()
        await page.get_by_role('link', name='首页 Home', exact=True).click()
        # 移货 (owner, 2026-11-24) took 入店's tile; the older screens keep their addresses and records.
        await expect(actions.get_by_role('link', name='移货', exact=False)).to_have_attribute('href', '/move')
        await page.goto(BASE + '/incoming')
        await expect(page.get_by_role('link', name='收货 Receive shipment', exact=False)).to_be_visible()
        await expect(page.get_by_role('navigation', name='Receiving options').get_by_role('link', name='调入 Receive transfer', exact=False)).to_have_attribute('href', '/goods/transfers')
        await page.get_by_role('link', name='首页 Home', exact=True).click()
        await open_claw()
        await page.get_by_role('button', name='出奖 / Prize won', exact=True).click()
        # Text fields first: after an option is chosen an Ant Design Select takes focus back,
        # and text filled into another field right then is lost or lands in its search box.
        await page.get_by_role('spinbutton', name='Quantity').fill('1')
        await page.get_by_role('combobox', name='Product').fill('Test')
        await page.get_by_title('TEST-1 · Test Product', exact=True).click()
        await expect(page.get_by_role('spinbutton', name='Quantity')).to_have_value('1')
        state['status_for_path'] = {'/api/store-events': (503, {'error': 'Synthetic connection failure'})}
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page.get_by_role('button', name='Retry', exact=True)).to_be_visible()
        state['status_for_path'] = {}
        await page.get_by_role('button', name='Retry', exact=True).click()
        await expect(page).to_have_url(BASE + '/')
        await expect(page.get_by_role('status').filter(has_text='Record saved')).to_be_visible()
        await expect(page.get_by_role('region', name='Recent records')).to_contain_text('Test Product')
        posts = [r for r in state['requests'] if r['path'] == '/api/store-events' and r['method'] == 'POST']
        assert len(posts) == 2 and posts[0]['idempotency_key'] == posts[1]['idempotency_key']
        assert posts[0]['post_data'] == posts[1]['post_data']
        await actions.get_by_role('link', name='汇总', exact=False).click()
        await expect(page.get_by_label('Summary text')).to_have_value('2026.9.16 DT\n娃娃机：\nTest Product*1')
        await expect(page.get_by_role('link', name='Import historical summaries', exact=True)).to_have_count(0)
        await page.screenshot(path=OUT / f'summary-{width}.png', full_page=True)
        await page.get_by_role('link', name='首页 Home', exact=True).click()
        # 换现金 is a row (phone) or tab (desktop) of 买单 Checkout.
        await page.get_by_role('link', name='买单 Checkout', exact=True).click()
        tools = page.get_by_role('navigation', name='Checkout tools' if width < 768 else 'Checkout sections')
        await tools.get_by_role('link', name='换现金 Cash exchange', exact=False).click()
        await page.get_by_role('textbox', name='换出现金 Cash given (CAD)').fill('20.00')
        await page.get_by_role('textbox', name='付款参考号 Payment reference').fill('Transfer received, cash handed over')
        await page.locator('.pc-exchange-tender').get_by_text('E-transfer', exact=True).click()
        await expect(page.get_by_role('textbox', name='换出现金 Cash given (CAD)')).to_have_value('20.00')
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page.get_by_text('Confirm the payment received and cash handed over.', exact=True)).to_be_visible()
        await page.get_by_role('checkbox', name='I received this digital payment and handed over the same amount in cash.').check()
        await page.screenshot(path=OUT / f'cash-exchange-{width}.png', full_page=True)
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page).to_have_url(BASE + '/')
        last = [r for r in state['requests'] if r['path'] == '/api/store-events' and r['method'] == 'POST'][-1]['post_data']
        assert last['amount_cents'] == 2000 and last['tender'] == 'e_transfer' and last['kind'] == 'cash_exchange'
        assert 'product_id' not in last and 'quantity' not in last
        await open_claw()
        await page.get_by_role('button', name='补货 / Refill', exact=True).click()
        await page.get_by_role('spinbutton', name='Quantity').fill('3')
        await page.get_by_role('combobox', name='Product').fill('Test')
        await page.get_by_title('TEST-1 · Test Product', exact=True).click()
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page.get_by_text('Choose where the stock came from.', exact=True)).to_be_visible()
        await page.get_by_role('combobox', name='从哪里拿 / Take from').click()
        await expect(page.get_by_title('Claw machine', exact=True)).to_have_count(0)
        await page.get_by_title('Upstairs', exact=True).click()
        await page.screenshot(path=OUT / f'claw-refill-{width}.png', full_page=True)
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page).to_have_url(BASE + '/')
        last = [r for r in state['requests'] if r['path'] == '/api/store-events' and r['method'] == 'POST'][-1]['post_data']
        assert (last['kind'], last['quantity'], last['source_location_id']) == ('claw_refill', 3, 2), last
        await page.goto(BASE + '/incoming')
        await page.get_by_role('link', name='入 display Display arrival', exact=False).click()
        await expect(page.get_by_text('This adds a record to the daily summary. Once inventory counts are live, it also puts the piece on display: taken from store stock, or added as an opened arrival.', exact=True)).to_be_visible()
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page.get_by_text('Add at least one product.', exact=True)).to_be_visible()
        # One entry lists several products; picking a listed product again adds one more to its line.
        for title in ('TEST-1 · Test Product', 'TEST-2 · Second Product', 'TEST-1 · Test Product'):
            await page.get_by_role('combobox', name='Product').fill('Test')
            await page.get_by_title(title, exact=True).click()
        await expect(page.get_by_role('spinbutton', name='Line 1 quantity')).to_have_value('2')
        await expect(page.get_by_role('spinbutton', name='Line 2 quantity')).to_have_value('1')
        await expect(page.get_by_role('spinbutton', name='Line 3 quantity')).to_have_count(0)
        # Where each piece came from is required: store stock or an opened arrival.
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page.get_by_text('Choose where the display piece came from.', exact=True).first).to_be_visible()
        await page.get_by_role('combobox', name='Line 1 where from').click()
        await page.get_by_title('新到 · 已拆开 Arrived opened', exact=True).click()
        await page.get_by_role('combobox', name='Line 2 where from').click()
        await page.get_by_title('从楼面拿 · Floor', exact=True).last.click()
        await page.screenshot(path=OUT / f'display-arrival-{width}.png', full_page=True)
        await page.get_by_role('button', name='保存记录 Save record', exact=True).click()
        await expect(page).to_have_url(BASE + '/')
        last = [r for r in state['requests'] if r['path'] == '/api/store-events' and r['method'] == 'POST'][-1]['post_data']
        assert last['kind'] == 'display_in' and last['lines'] == [
            {'product_id': 1, 'quantity': 2}, {'product_id': 2, 'quantity': 1, 'source_location_id': 1}], last
        await page.get_by_label('Operations store').select_option('ALL')
        await open_claw()
        await expect(page.get_by_role('button', name='保存记录 Save record', exact=True)).to_have_count(0)

        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        await page.get_by_label('Operations store').select_option('DT')
        await page.goto(BASE + '/summary')
        await page.get_by_label('Business date').fill('2026-09-15')
        # The copy text is folded away under the day's panels (popcore-work#157) until asked for.
        await page.get_by_text('汇总文字', exact=True).click()
        await expect(page.get_by_label('Summary text')).to_be_visible()
        state['get_status_for_path'] = {'/api/store-events': (403, {'error': 'Assignment revoked'})}
        await page.clock.fast_forward(24 * 60 * 60 * 1000)
        await expect(page.get_by_label('Summary text')).to_have_count(0)
        await expect(page.get_by_role('alert')).to_contain_text('Assignment revoked')
        assert not errors, errors
    finally:
        await context.close()


async def waiting_for_clover(browser, width):
    """Until DT's Clover is connected its sales come from the 日报, so staff see no 买单 anywhere (owner, 2026-11-20)."""
    state = {'day': '2026-09-16', 'events': []}
    original = fixture(state)

    def api(path, query, request):
        if path == '/api/stores':
            return [dict(id=1, code='DT', name='Downtown', color='#6366f1', inventory_visible=False, operations=True, checkout=False)]
        if path == '/api/checkouts/access':
            return dict(business_date=state['day'], role='staff', live_stores=[dict(id=1, code='DT', name='Downtown')],
                        checkout_stores=[], history_stores=[], cny_per_cad='')
        return original(path, query, request)

    state['api_payload'] = api
    context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 844}, auth={'role': 'staff'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    try:
        await page.goto(BASE + '/')
        actions = page.get_by_role('navigation', name='Store actions')
        await expect(actions.get_by_role('link')).to_have_count(3)
        for name in ['移货', '收工', '汇总']:
            await expect(actions.get_by_role('link', name=name, exact=False)).to_be_visible()
        await expect(page.get_by_role('link', name=re.compile('^买单'))).to_have_count(0)
        await page.screenshot(path=OUT / f'waiting-for-clover-home-{width}.png', full_page=True)
        # Opened by an old bookmark, 买单 says why it is closed.
        await page.goto(BASE + '/checkout')
        await expect(page.get_by_role('heading', name='买单要等这家店接上 Clover 才开')).to_be_visible()
        await expect(page.get_by_role('button', name=re.compile('手动开单'))).to_have_count(0)
        await expect(page.get_by_role('link', name=re.compile('补录'))).to_have_count(0)
        overflow = await page.evaluate('document.documentElement.scrollWidth - document.documentElement.clientWidth')
        assert overflow <= 1, overflow
        await page.screenshot(path=OUT / f'waiting-for-clover-checkout-{width}.png', full_page=True)
        assert not errors, errors
    finally:
        await context.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(['node', 'node_modules/vite/bin/vite.js', '--config', str(HERE/'vite.config.mjs')], cwd=FRONTEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        await wait_for_server(process)
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            for width in [390, 1280]:
                await flow(browser, width)
                await waiting_for_clover(browser, width)
            context, page = await context_with_api(browser, {'mode':'data'}, auth={'role':'viewer'})
            await page.goto(BASE + '/')
            await expect(page.get_by_role('navigation', name='Store actions')).to_have_count(0)
            await page.goto(BASE + '/claw')
            await expect(page.get_by_role('button', name='保存记录 Save record', exact=True)).to_have_count(0)
            await context.close()
            await actual_event_api(browser)
            await browser.close()
        print('PASS: staff home, 买单 waiting for Clover, checkout navigation, punch-in, event retries, summary privacy and mobile layout.')
    finally:
        process.terminate()
        process.wait(timeout=10)


if __name__ == '__main__':
    asyncio.run(main())
