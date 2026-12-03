"""员工 store access (the 在这家店 pick, 库存查看, the store computer tick) with real Flask APIs, disposable data and
mocked Auth0."""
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


# 在这家店 (owner, 2026-12-02, popcore-work#212): one pick per store instead of a 排班 tick and a 门店操作 tick.
NONE, BOTH, OPS = '不在 Not here', '排班 + 操作 Schedule + operations', '只操作 Operations only'
MISSING = BOTH + '：还没有门店操作，点一下补上 · Operations missing, tap to add'


def choice(page, who, code, option=None):
    group = page.get_by_role('radiogroup', name=f'{who}: {code} 在这家店 At this store', exact=True)
    return group.get_by_role('radio', name=option, exact=True) if option else group


def saved(case, subject='fixture|worker'):
    """What is stored for one account: its 排班 stores, 门店操作权限 and 库存查看, as store codes."""
    with closing(case.connect()) as con:
        codes = lambda sql: sorted(row[0] for row in con.execute(sql, (subject,)))
        return (codes("""SELECT s.code FROM employee_stores es JOIN employees e ON e.id=es.employee_id
                         JOIN stores s ON s.id=es.store_id WHERE e.auth0_id=?"""),
                codes('SELECT s.code FROM inventory_access a JOIN stores s ON s.id=a.store_id WHERE a.auth0_sub=?'),
                codes('SELECT s.code FROM inventory_viewers v JOIN stores s ON s.id=v.store_id WHERE v.auth0_sub=?'))


async def check(browser, case):
    state = {'fail_read': False, 'fail_write': False, 'writes': []}
    with closing(case.connect()) as con:
        # Admin and Worker have signed in (a schedule record each); Staff and Counter never have.
        con.executemany('INSERT INTO employees(auth0_id, name) VALUES (?, ?)',
                        [('fixture|admin', 'Admin'), ('fixture|worker', 'Worker')])
        con.commit()
    context, page = await context_with_api(browser, {'mode': 'data'}, auth={'role': 'admin'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store',JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    async def users(route):
        await route.fulfill(json=[{'id': 'fixture|admin', 'username': 'Admin', 'role': 'admin', 'is_active': 1},
                                 {'id': 'fixture|staff', 'username': 'Staff', 'role': 'staff', 'is_active': 1},
                                 {'id': 'fixture|worker', 'username': 'Worker', 'role': 'staff', 'is_active': 1},
                                 {'id': 'fixture|counter', 'username': 'Counter', 'role': 'viewer', 'is_active': 1}])
    async def api(route):
        parsed = urlparse(route.request.url)
        method = route.request.method
        if parsed.path == '/api/inventory/access' and method == 'GET' and state['fail_read']:
            await route.fulfill(status=503, json={'error': 'Access service unavailable'})
            return
        if method != 'GET':
            state['writes'].append((method, parsed.path))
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
    await page.route(re.compile(r'/api/employees/(\d+/)?stores$'), api)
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
    dt, dt_none = choice(page, 'Admin', 'DT', OPS), choice(page, 'Admin', 'DT', NONE)
    await expect(dt_none).to_be_checked()
    await dt.click()
    await expect(dt).to_be_checked()
    await expect(page.get_by_text('DT 只操作 · 已保存 Saved', exact=True)).to_be_visible()
    assert saved(case, 'fixture|admin') == ([], ['DT'], []), saved(case, 'fixture|admin')
    # Someone who has never signed in has no schedule record: 不在 or 只操作 only.
    await pick(page, 'Staff')
    await expect(choice(page, 'Staff', 'DT').get_by_role('radio')).to_have_count(2)
    await expect(choice(page, 'Staff', 'DT', NONE)).to_be_checked()
    await expect(choice(page, 'Staff', 'DT', BOTH)).to_have_count(0)
    await pick(page, 'Admin')
    await page.goto(BASE + '/')
    # With the store ticked, the home reads that store's Today lists (its stock notices count shows).
    await expect(page.get_by_text('缺货 Out of stock', exact=True)).to_be_visible()
    await expect(page.get_by_text('No inventory store access', exact=True)).to_have_count(0)
    # An existing 只操作 survives being looked at: opening people, closing them and loading the page again saves
    # nothing and leaves what is stored as it was.
    writes = len(state['writes'])
    for width in (1440, 390):
        await page.set_viewport_size({'width': width, 'height': 980})
        await page.goto(BASE + '/users')
        for name in ('Worker', 'Admin'):
            await pick(page, name)
            if width < 768 and name == 'Worker':
                await page.go_back()
        await expect(dt).to_be_checked()
        await expect(choice(page, 'Admin', 'MK', NONE)).to_be_checked()
    assert len(state['writes']) == writes, state['writes'][writes:]
    assert saved(case, 'fixture|admin') == ([], ['DT'], []), saved(case, 'fixture|admin')
    await page.set_viewport_size({'width': 1280, 'height': 800})
    await page.goto(BASE + '/users')
    await expect(dt).to_be_checked()
    await dt_none.click()
    await expect(dt_none).to_be_checked()
    state['fail_read'] = True
    await page.get_by_role('button', name='刷新', exact=True).click()
    await expect(page.get_by_role('alert')).to_contain_text('Access service unavailable')
    await expect(choice(page, 'Admin', 'DT')).to_have_count(0)
    state['fail_read'] = False
    await page.get_by_role('button', name='Retry access', exact=True).click()
    await expect(dt_none).to_be_checked()
    state['fail_write'] = True
    await dt.click()
    await expect(page.get_by_text('Could not confirm access change', exact=True)).to_be_visible()
    await expect(dt).to_be_checked()
    state['fail_write'] = False
    await dt_none.click()
    await expect(dt_none).to_be_checked()
    with closing(case.connect()) as con:
        assert con.execute('SELECT COUNT(*) FROM inventory_access').fetchone()[0] == 0
    await store_pick(page, case)
    with closing(case.connect()) as con:
        for table in ('inventory_access', 'inventory_viewers', 'employee_stores'):
            assert con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0, table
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
        await expect(page.get_by_role('radio')).to_have_count(0)
        await context.close()


async def store_pick(page, case):
    """在这家店 for someone with a schedule record: 不在 / 排班 + 操作 / 只操作, saved at once into the two lists it
    replaces; 库存查看 stays its own tick."""
    none, both, ops = (choice(page, 'Worker', 'DT', option) for option in (NONE, BOTH, OPS))
    view = page.get_by_role('checkbox', name='Worker: DT inventory view', exact=True)
    for width in (1440, 390):
        await page.set_viewport_size({'width': width, 'height': 980})
        await page.goto(BASE + '/users')
        await pick(page, 'Worker')
        await expect(page.get_by_role('columnheader', name='在这家店 At this store')).to_be_visible()
        for gone in ('Worker: DT scheduling', 'Worker: DT operations access'):
            await expect(page.get_by_label(gone, exact=True)).to_have_count(0)
        await expect(choice(page, 'Worker', 'DT').get_by_role('radio')).to_have_count(3)
        await expect(none).to_be_checked()
        # 排班 gives 门店操作 at the same store; nothing at the other store, and no 库存查看.
        await both.click()
        await expect(both).to_be_checked()
        await expect(page.get_by_text('DT 排班 + 操作 · 已保存 Saved', exact=True)).to_be_visible()
        assert saved(case) == (['DT'], ['DT'], []), saved(case)
        await expect(choice(page, 'Worker', 'MK', NONE)).to_be_checked()
        await view.click()
        await expect(view).to_be_checked()
        # 只操作 takes the schedule away and keeps the grant; back again; the 库存查看 tick is never touched.
        await ops.click()
        await expect(ops).to_be_checked()
        assert saved(case) == ([], ['DT'], ['DT']), saved(case)
        await both.click()
        await expect(both).to_be_checked()
        assert saved(case) == (['DT'], ['DT'], ['DT']), saved(case)
        await expect(page.locator('.pc-ud-pick [data-warn]')).to_have_count(0)
        # Compact: rows about 40 px, nothing to tap under 36 px, no text under 11 px, nothing wider than the screen.
        sizes = await page.evaluate("""() => {
          const table = document.querySelector('.pc-ud-stores--pick'), box = el => el.getBoundingClientRect()
          const text = [...table.querySelectorAll('*'), table.parentElement.querySelector('.pc-ud-hint')]
            .filter(el => [...el.childNodes].some(node => node.nodeType === 3 && node.textContent.trim()))
          return {rows: [...table.querySelectorAll('tbody tr')].map(row => box(row).height),
                  taps: [...table.querySelectorAll('.pc-ud-pick button, .ant-checkbox-wrapper')].map(el => Math.min(box(el).height, box(el).width)),
                  fonts: text.map(el => parseFloat(getComputedStyle(el).fontSize))}
        }""")
        assert len(sizes['rows']) >= 2 and all(height <= 42 for height in sizes['rows']), sizes
        assert len(sizes['taps']) >= 8 and min(sizes['taps']) >= 36, sizes
        assert min(sizes['fonts']) >= 11, sizes
        assert await page.evaluate('document.body.scrollWidth') <= width + 2
        await page.screenshot(path=OUT/f'users-{width}.png', full_page=True, animations='disabled')
        # 不在: the schedule first, then the grant. 库存查看 is cleared by its own tick only.
        await none.click()
        await expect(none).to_be_checked()
        assert saved(case) == ([], [], ['DT']), saved(case)
        await view.click()
        await expect(view).not_to_be_checked()
        assert saved(case) == ([], [], []), saved(case)
    await page.set_viewport_size({'width': 1280, 'height': 800})
    # An older record, on the schedule without 门店操作: shown as 排班 + 操作 with a mark, unchanged by being looked at;
    # a tap gives what is missing.
    with closing(case.connect()) as con:
        mk = con.execute("SELECT id FROM stores WHERE code='MK'").fetchone()[0]
        con.execute("""INSERT INTO employee_stores(employee_id, store_id)
                       SELECT id, ? FROM employees WHERE auth0_id='fixture|worker'""", (mk,))
        con.commit()
    await page.goto(BASE + '/users')
    await pick(page, 'Worker')
    marked = choice(page, 'Worker', 'MK', MISSING)
    await expect(marked).to_be_checked()
    await expect(page.locator('.pc-ud-pick [data-warn] svg')).to_have_count(1)
    assert saved(case) == (['MK'], [], []), saved(case)
    await page.screenshot(path=OUT/'users-schedule-without-operations.png', full_page=True, animations='disabled')
    await marked.click()
    await expect(choice(page, 'Worker', 'MK', BOTH)).to_be_checked()
    await expect(page.locator('.pc-ud-pick [data-warn]')).to_have_count(0)
    assert saved(case) == (['MK'], ['MK'], []), saved(case)
    # Someone else put them on DT's schedule since this page was read: 不在 from 只操作 only asks to take the grant
    # away, the server keeps it, and the page shows what is really stored.
    await ops.click()
    await expect(ops).to_be_checked()
    with closing(case.connect()) as con:
        con.execute("""INSERT INTO employee_stores(employee_id, store_id)
                       SELECT id, ? FROM employees WHERE auth0_id='fixture|worker'""", (case.store_id,))
        con.commit()
    await none.click()
    await expect(page.get_by_text('先取消这家店的排班', exact=False)).to_be_visible()
    await expect(both).to_be_checked()
    assert saved(case) == (['DT', 'MK'], ['DT', 'MK'], []), saved(case)
    for code in ('DT', 'MK'):
        await choice(page, 'Worker', code, NONE).click()
        await expect(choice(page, 'Worker', code, NONE)).to_be_checked()
    assert saved(case) == ([], [], []), saved(case)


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
