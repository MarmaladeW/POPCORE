"""Role-aware store entry points with isolated synthetic APIs."""
import asyncio
import subprocess
from pathlib import Path
from playwright.async_api import async_playwright, expect
from check_foundation import BASE, FRONTEND, HERE, context_with_api, wait_for_server
from check_trades_today import api_for

OUT = Path(__file__).resolve().parents[3] / '.local/store-navigation/browser'

async def checks(browser):
    for width in (390, 1280):
        state = {'mode': 'data'}
        # The admin's Today payload stays for every role below: payment checks must not show to a manager even if sent.
        state['api_payload'] = api_for('admin', state)
        context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 900}, auth={'role': 'admin'})
        await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
        await page.goto(BASE + '/')
        await expect(page.get_by_role('heading', name='门店概览')).to_be_visible()
        await expect(page.get_by_role('link', name='Review sale #41', exact=True)).to_have_attribute('href', '/sales/documents/41')
        await expect(page.get_by_role('link', name='报表 Insights & reports').first).to_be_visible()
        await expect(page.get_by_role('link', name='核对旧销售名称 Review past sales names')).to_have_attribute('href', '/sales/names/past')
        # The admin's last tile is named as their menu names it, 销售; everyone else's says 汇总 (popcore-work#210).
        summary_tile = page.get_by_role('navigation', name='Store actions').locator('a[href="/summary"]')
        await expect(summary_tile).to_contain_text('销售')
        await expect(summary_tile).not_to_contain_text('汇总')
        # A manager keeps the store overview without payment checks, 报表 or past sales names (owner, 2026-11-26).
        await page.evaluate("window.__FOUNDATION_AUTH={role:'manager'};window.dispatchEvent(new Event('foundation-auth'))")
        await expect(page.get_by_role('heading', name='门店概览')).to_be_visible()
        await expect(page.get_by_role('link', name='Review sale #41', exact=True)).to_have_count(0)
        await expect(page.get_by_role('link', name='报表 Insights & reports')).to_have_count(0)
        await expect(page.get_by_role('link', name='核对旧销售名称 Review past sales names')).to_have_count(0)
        await expect(page.locator('a[href^="/sales/names"], a[href="/sales/matching"]')).to_have_count(0)
        await expect(page.locator('a[href="/activity"]')).to_have_count(0)
        actions = page.get_by_role('navigation', name='Store actions')
        for path in ('/sales/quick', '/move', '/stock', '/closeout', '/summary'):
            await expect(actions.locator(f'a[href="{path}"]')).to_be_visible()
        await expect(page.get_by_text('我的班次', exact=True)).to_be_visible()
        await expect(actions.locator('a[href="/summary"]')).to_contain_text('汇总')
        await page.screenshot(path=OUT / f'manager-home-{width}.png', full_page=True)
        await page.evaluate("window.__FOUNDATION_AUTH={role:'staff'};window.dispatchEvent(new Event('foundation-auth'))")
        await expect(page.get_by_role('heading', name='开始工作')).to_be_visible()
        await expect(page.get_by_role('link', name='Review sale #41', exact=True)).to_have_count(0)
        await expect(page.get_by_role('navigation', name='Store actions').get_by_role('link')).to_have_count(5)
        await expect(page.get_by_role('navigation', name='Store actions').locator('a[href="/summary"]')).to_contain_text('汇总')
        # 待处理 Store tasks: the whole list in the panel on desktop, a row that opens it in place on phone. Nothing
        # links to the old Today page, and its address opens 首页.
        tasks = page.get_by_role('region', name='Store tasks')
        if width == 390:
            await tasks.get_by_role('button', name='待处理 Store tasks', exact=False).click()
        await expect(tasks.get_by_role('link', name='Resume sale #41', exact=True)).to_be_visible()
        await expect(page.locator('a[href="/today"]')).to_have_count(0)
        # (A reload signs the check's first account, the admin, in again; moved_checks below goes role by role.)
        await page.goto(BASE + '/today')
        await expect(page).to_have_url(BASE + '/')
        await expect(page.get_by_role('heading', name='门店概览')).to_be_visible()
        await page.goto(BASE + '/stock')
        # 库存 no longer links to the pages that left the menus (owner, 2026-12-01): Trades and the old stock list.
        await expect(page.get_by_role('navigation', name='Inventory sections')).to_be_visible()
        for path in ('/trades', '/stock/products'):
            await expect(page.locator(f'a[href="{path}"]')).to_have_count(0)
        await page.goto(BASE + '/summary')
        # 收工 left the summary (owner, 2026-11-27: "Drop 收工 instead"): no Closing panel, no link to it.
        await expect(page.get_by_role('region', name='Closing')).to_have_count(0)
        await expect(page.locator('a[href="/closing"]')).to_have_count(0)
        await page.goto(BASE + '/checkout/history')
        nav = page.locator('.pc-bottom-nav' if width == 390 else '.pc-sidebar-menu')
        await expect(nav.locator('a[href="/checkout"]')).to_have_attribute('aria-current', 'page')
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
        await context.close()
    context, page = await context_with_api(browser, {'mode':'data', 'api_payload':api_for('viewer', {})}, auth={'role':'viewer'})
    await page.goto(BASE + '/')
    await expect(page.get_by_role('navigation', name='Store actions')).to_have_count(0)
    await expect(page.get_by_role('link', name='产品 Products', exact=True)).to_be_visible()
    await context.close()

MOVED = (('/today', '/', '开始工作'), ('/closing', '/closeout', '收工'), ('/sales/entry', '/checkout', '买单'),
         ('/incoming', '/move', '移货'), ('/incoming/display', '/move', '移货'), ('/claw', '/move', '移货'), ('/stock/claw', '/move', '移货'))

# 名称记忆 and 核对旧名称 are tabs of 名称 Names (popcore-work#211): the old address keeps what it asked for.
NAMES_MOVED = (('/sales/name-picks?tab=all', '/sales/names?tab=all', '名称记忆'),
               ('/sales/matching?from=2026-10-01&to=2026-10-22', '/sales/names/past?from=2026-10-01&to=2026-10-22', '核对旧名称'))

def with_names(api):
    def answer(path, query, request):
        if path == '/api/sales/name-picks': return {'picks': [], 'days': []}
        if path == '/api/sales/history-matches': return {'items': [], 'total_rows': 0, 'page': 1, 'page_size': 25}
        return api(path, query, request)
    return answer

async def moved_checks(browser):
    """Every old address opens the screen that took its place, for a role that can open it (popcore-work#210)."""
    closed = '这一页没有对你开放'
    for role in ('staff', 'manager', 'admin'):
        state = {'mode': 'data'}
        state['api_payload'] = with_names(api_for(role, state))
        context, page = await context_with_api(browser, state, auth={'role': role})
        await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
        for old, new, title in MOVED:
            await page.goto(BASE + old)
            await expect(page).to_have_url(BASE + new)
            heading = '门店概览' if new == '/' and role != 'staff' else title
            await expect(page.get_by_role('heading', name=heading, exact=True).first).to_be_visible()
            await expect(page.get_by_text(closed, exact=False)).to_have_count(0)
        # A day of 历史日报 opens inside 销售 for the admin; anyone else goes home, never to a page closed to them.
        await page.goto(BASE + '/sales/day/2026-10-22')
        if role == 'admin':
            await expect(page).to_have_url(BASE + '/sales?date=2026-10-22')
            await expect(page.get_by_role('navigation', name='Sales sections')).to_be_visible()
        else:
            await expect(page).to_have_url(BASE + '/')
        await expect(page.get_by_text(closed, exact=False)).to_have_count(0)
        # The two name screens open their tab of 名称 Names for the admin, with their dates or view; anyone else goes home.
        for old, new, tab in NAMES_MOVED:
            await page.goto(BASE + old)
            if role == 'admin':
                await expect(page).to_have_url(BASE + new)
                await expect(page.get_by_role('heading', name='名称', exact=True)).to_be_visible()
                await expect(page.get_by_role('navigation', name='Names sections').get_by_role('link', name=tab, exact=False)).to_have_attribute('aria-current', 'page')
                await expect(page.locator('.pc-sidebar-menu a[href="/summary"]')).to_have_attribute('aria-current', 'page')
            else:
                await expect(page).to_have_url(BASE + '/')
            await expect(page.get_by_text(closed, exact=False)).to_have_count(0)
        if role != 'admin':
            # The screen itself is the admin's, as each of its three tabs was.
            await page.goto(BASE + '/sales/names')
            await expect(page.get_by_text(closed, exact=False)).to_be_visible()
        await context.close()
    # The store computer's account has none of those screens: every old address takes it home.
    context, page = await context_with_api(browser, {'mode': 'data', 'api_payload': api_for('viewer', {})}, auth={'role': 'viewer'})
    for old in [old for old, _, _ in MOVED] + ['/sales/day/2026-10-22'] + [old for old, _, _ in NAMES_MOVED]:
        await page.goto(BASE + old)
        await expect(page).to_have_url(BASE + '/')
        await expect(page.get_by_role('heading', name='店铺电脑')).to_be_visible()
    await context.close()

async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'vite.log').open('w') as log:
        process = subprocess.Popen(['node', 'node_modules/vite/bin/vite.js', '--config', str(HERE/'vite.config.mjs')], cwd=FRONTEND, stdout=log, stderr=log)
        try:
            await wait_for_server(process)
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                try:
                    await checks(browser)
                    await moved_checks(browser)
                finally:
                    await browser.close()
            print('PASS: admin/manager/staff homes, secondary task access, role change, moved addresses, and navigation at 390/1280.')
        finally:
            process.terminate()
            process.wait(timeout=10)

if __name__ == '__main__':
    asyncio.run(main())
