"""收工 Close out in a real browser against the real Flask routes and a disposable database (owner, 2026-11-28:
"补货, 晚盘, and some other feature all belong to the closeout", then "yes that list, build it"): staff see the night's
two jobs, open 晚盘 from it, count, come back and find it ticked with who counted; a 夜间补货 sheet left half-way opens
from its row; a manager also sees the 审核. At 390 and 1440 px."""
import asyncio
import subprocess
import sys
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

from check_foundation import FRONTEND, HERE, ROOT

PORT = 5193
BASE = f'http://127.0.0.1:{PORT}'
OUT = ROOT / '.local' / 'closeout'


async def open_page(browser, fixture, width, role):
    context = await browser.new_context(viewport={'width': width, 'height': 900})
    await context.add_init_script(
        f"window.__FOUNDATION_AUTH={{role:'{role}',token:'{role}'}};"
        f"localStorage.setItem('popcore_selected_store',JSON.stringify({{id:{fixture.dt},code:'DT',name:'Downtown'}}));")
    page = await context.new_page()

    async def flask_boundary(route):
        parsed = urlsplit(route.request.url)
        if parsed.hostname not in ('127.0.0.1', 'localhost'):
            await route.abort(); return
        if not parsed.path.startswith('/api/'):
            await route.continue_(); return
        body = route.request.post_data_json if route.request.post_data else None
        response = fixture.client.open(parsed.path + ('?' + parsed.query if parsed.query else ''),
                                       method=route.request.method, headers={'Authorization': f'Bearer {role}'}, json=body)
        await route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)
    await page.route('**/*', flask_boundary)
    return context, page


async def run(browser, width):
    sys.path.insert(0, str(ROOT / 'popcore_app/tests'))
    from test_staff_rollout import LiveEveningCountTests
    fixture = LiveEveningCountTests('test_staff_count_sets_and_loose_and_see_whether_it_matches')
    fixture.setUp()
    phone = width < 768
    try:
        context, page = await open_page(browser, fixture, width, 'staff')
        await page.goto(BASE + '/')
        # From Home, the 收工 tile.
        await page.get_by_role('navigation', name='Store actions').get_by_role('link', name='收工').click()
        await expect(page).to_have_url(BASE + '/closeout')
        steps = page.get_by_role('region', name='Tonight').get_by_role('listitem')
        await expect(steps).to_have_count(2)  # no 审核 for staff
        await expect(steps.nth(0)).to_contain_text('还没数 · 2 项热卖')
        await expect(steps.nth(1)).to_contain_text('今晚还没有补货单')
        await expect(page.get_by_role('status')).to_have_text('还差 2 项')
        await expect(steps.nth(0).get_by_role('link')).to_have_attribute('aria-current', 'step')

        await steps.nth(0).get_by_role('link').click()
        await expect(page).to_have_url(BASE + '/stock/count')
        await page.get_by_label('Echo sets').fill('2')
        await page.get_by_label('Echo loose boxes').fill('6')
        await page.get_by_label('Bear 吊卡 pieces').fill('2')
        await page.get_by_role('button', name='保存晚盘 Save').click()
        await expect(page.get_by_text('晚盘已保存，1 项不一样 🥲 Saved; 1 differ')).to_be_visible()
        # Back to 收工: the phone's back link (no 库存 page without 库存查看), the rail on desktop.
        if phone:
            await page.get_by_role('link', name='收工').first.click()
        else:
            await page.get_by_role('navigation').get_by_role('link', name='收工').first.click()
        await expect(page).to_have_url(BASE + '/closeout')
        await expect(steps.nth(0)).to_contain_text('2 项都数了 · 1 项不一样 🥲')
        await expect(steps.nth(0)).to_contain_text('Zimo')
        await expect(page.get_by_role('status')).to_have_text('还差 1 项')
        # Counted, 晚盘 goes quiet and 夜间补货 is the next job.
        await expect(steps.nth(1).get_by_role('link')).to_have_attribute('aria-current', 'step')
        await expect(steps.nth(0).get_by_role('link')).not_to_have_attribute('aria-current', 'step')

        # A sheet started and left half-way: its row opens that sheet.
        made = fixture.client.post('/api/restock/sessions', json={'store_code': 'DT'}, headers=fixture.headers('staff'))
        assert made.status_code == 201, made.get_json()
        # Desktop has 刷新; the phone reads the jobs again whenever it comes back to the page.
        if phone:
            await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        else:
            await page.get_by_role('button', name='Refresh').click()
        await expect(steps.nth(1)).to_contain_text('录入中 · 0 种 · 申请 0 箱')
        assert await steps.nth(1).get_by_role('link').get_attribute('href') == f"/restock?session_id={made.get_json()['id']}"
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.screenshot(path=OUT / f'closeout-staff-{width}.png', animations='disabled', full_page=True)
        await steps.nth(1).get_by_role('link').click()
        await expect(page).to_have_url(BASE + f"/restock?session_id={made.get_json()['id']}")
        await expect(page.get_by_role('dialog')).to_be_visible()
        await context.close()

        # A manager also has the day's 审核 in 记一笔; with no sales recorded today there is nothing to review.
        context, page = await open_page(browser, fixture, width, 'manager')
        await page.goto(BASE + '/closeout')
        steps = page.get_by_role('region', name='Tonight').get_by_role('listitem')
        await expect(steps).to_have_count(3)
        await expect(steps.nth(2)).to_contain_text('今天没有记一笔的销售')
        assert await steps.nth(2).get_by_role('link').get_attribute('href') == '/sales/quick'
        await expect(page.get_by_role('status')).to_have_text('还差 1 项')
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.screenshot(path=OUT / f'closeout-manager-{width}.png', animations='disabled', full_page=True)
        await context.close()
    finally:
        fixture.doCleanups()
        fixture.tearDown()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'vite.log').open('w') as log:
        process = subprocess.Popen(['node', str(FRONTEND / 'node_modules/vite/bin/vite.js'), '--config',
                                    str(HERE / 'vite.config.mjs'), '--port', str(PORT)],
                                   cwd=FRONTEND, stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError('Vite stopped')
                try:
                    _, writer = await asyncio.open_connection('127.0.0.1', PORT)
                    writer.close(); await writer.wait_closed(); break
                except OSError:
                    await asyncio.sleep(.1)
            else:
                raise RuntimeError('Vite did not start')
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                try:
                    for width in (390, 1440):
                        await run(browser, width)
                finally:
                    await browser.close()
        finally:
            process.terminate(); process.wait(timeout=10)


if __name__ == '__main__':
    asyncio.run(main())
    print('PASS: 收工 lists 晚盘 and 夜间补货 for staff (and 审核 for a manager), ticks 晚盘 once counted and opens a '
          'half-done sheet; at 390 and 1440 px')
