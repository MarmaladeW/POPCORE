"""User access checkboxes with real Flask APIs, disposable data and mocked Auth0."""
import asyncio
from contextlib import closing
from datetime import date, timedelta
import json
import re
import socket
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect
from check_foundation import BASE, FRONTEND, HERE, context_with_api, wait_for_server

sys.path.insert(0, str(HERE.parent))
from support import IsolatedApiCase
from blueprints import users as users_blueprint
import checkout_access

OUT = HERE.parents[2] / '.local' / 'user-access' / 'browser'


async def pick(page, name):
    """Open one person from the 员工 list; their access lives in the detail beside it (or on its own page on phone)."""
    # Rows show the display name, then the username; match the username.
    await page.get_by_role('region', name='员工列表 People').get_by_role('button').filter(has_text=re.compile(rf'\b{name}\b')).click()


async def check(browser, case):
    state = {'fail_read': False, 'fail_write': False}
    context, page = await context_with_api(browser, {'mode': 'data'}, auth={'role': 'admin'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store',JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    async def users(route):
        await route.fulfill(json=[{'id': 'fixture|admin', 'username': 'Admin', 'role': 'admin', 'is_active': 1},
                                 {'id': 'fixture|staff', 'username': 'Staff', 'role': 'staff', 'is_active': 1},
                                 {'id': 'fixture|counter', 'username': 'Counter', 'role': 'viewer', 'is_active': 1}])
    async def api(route):
        parsed = urlparse(route.request.url)
        method = route.request.method
        if parsed.path == '/api/inventory/access' and method == 'GET' and state['fail_read']:
            await route.fulfill(status=503, json={'error': 'Access service unavailable'})
            return
        with patch('auth._decode_token', return_value={'sub': 'fixture|admin', 'https://popcore/role': 'admin'}):
            response = case.client.open(parsed.path + ('?' + parsed.query if parsed.query else ''), method=method,
                headers=case.headers('admin'), json=route.request.post_data_json if route.request.post_data else None)
        if method == 'POST' and state['fail_write']:
            # Server saved, but response was lost: reload must show the saved grant.
            await route.fulfill(status=503, json={'error': 'Could not confirm access change'})
        else:
            await route.fulfill(status=response.status_code, json=response.get_json())
    await page.route(BASE + '/api/users', users)
    await page.route(BASE + '/api/inventory/access', api)
    await page.route(BASE + '/api/inventory/viewers', api)
    await page.route(BASE + '/api/today*', api)
    await page.goto(BASE + '/')
    # Without store access the home's Today lists show only what is not tied to a store: no work lists, no stock
    # notices, no access error.
    await expect(page.get_by_role('heading', name='门店概览')).to_be_visible()
    await expect(page.get_by_text('待审核产品 Products to review', exact=True)).to_be_visible()
    await expect(page.get_by_role('region', name='Store tasks')).to_have_count(0)
    await expect(page.get_by_text('缺货 Out of stock', exact=True)).to_have_count(0)
    await expect(page.get_by_text('Today store access denied', exact=True)).to_have_count(0)
    await page.goto(BASE + '/users')
    await page.get_by_role('button', name='新建用户', exact=True).click()
    # 实习生 is gone (owner, 2026-11-04): a new account is just username, role and password.
    await expect(page.get_by_role('dialog').get_by_text('Promote trainee (optional)')).to_have_count(0)
    await expect(page.get_by_role('dialog').get_by_label('用户名')).to_be_visible()
    await page.get_by_role('button', name='取消', exact=True).click()
    dt = page.get_by_role('checkbox', name='Admin: DT operations access', exact=True)
    staff_dt = page.get_by_role('checkbox', name='Staff: DT operations access', exact=True)
    await expect(dt).not_to_be_checked()
    await dt.click()
    await expect(dt).to_be_checked()
    await pick(page, 'Staff')
    await expect(staff_dt).not_to_be_checked()
    await pick(page, 'Admin')
    await page.goto(BASE + '/')
    # With the store ticked, the home reads that store's Today lists (its stock notices count shows).
    await expect(page.get_by_text('缺货 Out of stock', exact=True)).to_be_visible()
    await expect(page.get_by_text('No inventory store access', exact=True)).to_have_count(0)
    await page.goto(BASE + '/users')
    await expect(dt).to_be_checked()
    await dt.click()
    await expect(dt).not_to_be_checked()
    state['fail_read'] = True
    await page.get_by_role('button', name='刷新', exact=True).click()
    await expect(page.get_by_role('alert')).to_contain_text('Access service unavailable')
    await expect(dt).to_have_count(0)
    state['fail_read'] = False
    await page.get_by_role('button', name='Retry access', exact=True).click()
    await expect(dt).not_to_be_checked()
    state['fail_write'] = True
    await dt.click()
    await expect(page.get_by_text('Could not confirm access change', exact=True)).to_be_visible()
    await expect(dt).to_be_checked()
    state['fail_write'] = False
    await dt.click()
    await expect(dt).not_to_be_checked()
    for width in (1440, 390):
        await page.set_viewport_size({'width': width, 'height': 980})
        if width < 768:
            await pick(page, 'Admin')
        await expect(dt).to_be_visible()
        assert await page.evaluate('document.body.scrollWidth') <= width + 2
        await page.screenshot(path=OUT/f'users-{width}.png', full_page=True, animations='disabled')
    with closing(case.connect()) as con:
        assert con.execute('SELECT COUNT(*) FROM inventory_access').fetchone()[0] == 0
    await store_computer(page, case)
    await page.goto(BASE + '/')
    # Without store access the home's Today lists show only what is not tied to a store: no work lists, no stock
    # notices, no access error.
    await expect(page.get_by_role('heading', name='门店概览')).to_be_visible()
    await expect(page.get_by_text('待审核产品 Products to review', exact=True)).to_be_visible()
    await expect(page.get_by_role('region', name='Store tasks')).to_have_count(0)
    await expect(page.get_by_text('缺货 Out of stock', exact=True)).to_have_count(0)
    await expect(page.get_by_text('Today store access denied', exact=True)).to_have_count(0)
    await delete_confirmation(page, case, api)
    await context.close()
    for role in ('manager', 'staff'):
        context, page = await context_with_api(browser, {'mode': 'data'}, auth={'role': role})
        await page.goto(BASE + '/users')
        await expect(page.get_by_text('这一页没有对你开放', exact=True)).to_be_visible()
        await expect(page.get_by_role('checkbox')).to_have_count(0)
        await context.close()


async def store_computer(page, case):
    """The 查看者 Viewer is the store computer (owner, 2026-11-24): one 店铺电脑 tick per store gives its web orders and
    its stock to look at together, and it has no schedule settings."""
    def grants():
        with closing(case.connect()) as con:
            return [con.execute(f"SELECT COUNT(*) FROM {table} WHERE auth0_sub='fixture|counter' AND store_id=?",
                                (case.store_id,)).fetchone()[0] for table in ('inventory_access', 'inventory_viewers')]
    for width in (1440, 390):
        await page.set_viewport_size({'width': width, 'height': 980})
        await page.goto(BASE + '/users')
        await pick(page, 'Counter')
        tick = page.get_by_role('checkbox', name='Counter: DT store computer', exact=True)
        await expect(tick).not_to_be_checked()
        await expect(page.get_by_role('columnheader', name='店铺电脑 Store computer')).to_be_visible()
        for gone in ('Counter: DT operations access', 'Counter: DT inventory view', 'Counter: DT scheduling',
                     '参与排班 Can be scheduled'):
            await expect(page.get_by_label(gone, exact=True)).to_have_count(0)
        await expect(page.get_by_text('排班设置在首次登录后出现', exact=False)).to_have_count(0)
        await tick.click()
        await expect(page.get_by_text('DT 店铺电脑 已勾选 · ticked', exact=True)).to_be_visible()
        await expect(tick).to_be_checked()
        assert grants() == [1, 1], grants()
        assert await page.evaluate('document.body.scrollWidth') <= width + 2
        await page.screenshot(path=OUT/f'store-computer-{width}.png', full_page=True, animations='disabled')
        await tick.click()
        await expect(tick).not_to_be_checked()
        assert grants() == [0, 0], grants()
    # Half saved (only one of the two): shown half ticked, and one click gives both.
    with closing(case.connect()) as con:
        con.execute("INSERT INTO inventory_access(auth0_sub, store_id) VALUES ('fixture|counter', ?)", (case.store_id,))
        con.commit()
    await page.set_viewport_size({'width': 1440, 'height': 980})
    await page.goto(BASE + '/users')
    await pick(page, 'Counter')
    tick = page.get_by_role('checkbox', name='Counter: DT store computer', exact=True)
    await expect(page.locator('.ant-checkbox-indeterminate')).to_have_count(1)
    await tick.click()
    await expect(tick).to_be_checked()
    assert grants() == [1, 1], grants()
    await tick.click()
    await expect(tick).not_to_be_checked()
    assert grants() == [0, 0], grants()


async def delete_confirmation(page, case, api):
    """Deleting keeps a person's shifts: the confirmation lists those still assigned from today on."""
    today = date.fromisoformat(checkout_access.business_date())
    day = lambda offset: (today + timedelta(days=offset)).isoformat()
    with closing(case.connect()) as con:
        staff = con.execute("INSERT INTO employees(auth0_id,name) VALUES ('fixture|staff','Staff')").lastrowid
        mk = con.execute("SELECT id FROM stores WHERE code='MK'").fetchone()[0]
        for offset, store, start, end in ((-1, case.store_id, '12:00', '20:00'), (2, case.store_id, '12:00', '20:00'),
                                          (5, mk, '10:00', '18:00')):
            con.execute("""INSERT INTO shifts(employee_id,date,start_time,end_time,assigned_by,store_id)
                           VALUES (?,?,?,?,'fixture|admin',?)""", (staff, day(offset), start, end, store))
        con.commit()
    await page.route(BASE + '/api/users/*/future-shifts', api)
    for width in (1440, 390):
        await page.set_viewport_size({'width': width, 'height': 980})
        await page.goto(BASE + '/users')
        await pick(page, 'Staff')
        await page.locator('button:not([disabled])', has_text='删除').click()
        confirm = page.locator('.ant-popconfirm')
        await expect(confirm).to_contain_text('These shifts stay on the schedule so you can reassign them')
        await expect(confirm.get_by_role('list', name='Staff future shifts').get_by_role('listitem')).to_have_text(
            [f'{day(2)} · DT · 12:00–20:00', f'{day(5)} · MK · 10:00–18:00'])
        await expect(confirm).not_to_contain_text(day(-1))
        await expect(confirm.get_by_role('button', name='OK', exact=True)).to_be_enabled()
        assert await page.evaluate('document.body.scrollWidth') <= width + 2
        await page.screenshot(path=OUT/f'delete-confirm-{width}.png', animations='disabled')
        await confirm.get_by_role('button', name='Cancel', exact=True).click()
        await expect(confirm).to_be_hidden()
    with closing(case.connect()) as con:
        assert con.execute('SELECT COUNT(*) FROM shifts WHERE employee_id=?', (staff,)).fetchone()[0] == 3


async def main():
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1', 5174)) == 0:
            raise RuntimeError('Port 5174 is already in use')
    OUT.mkdir(parents=True, exist_ok=True)
    case = IsolatedApiCase(); case.setUp()
    case.app.register_blueprint(users_blueprint.bp)  # the real future-shifts read
    with (OUT/'vite.log').open('w') as log:
        process = subprocess.Popen(['node', str(FRONTEND/'node_modules/vite/bin/vite.js'), '--config', str(HERE/'vite.config.mjs')], cwd=FRONTEND, stdout=log, stderr=subprocess.STDOUT)
        try:
            await wait_for_server(process)
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                try:
                    await check(browser, case)
                except Exception:
                    for context in browser.contexts:
                        if context.pages:
                            await context.pages[-1].screenshot(path=OUT/'failure.png', full_page=True)
                            break
                    raise
                finally:
                    await browser.close()
        finally:
            process.terminate(); process.wait(timeout=10); case.tearDown()


if __name__ == '__main__':
    asyncio.run(main())
    print('User operations access browser checks passed')
