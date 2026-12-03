"""Products 整端·确认款 Sets & designs with synthetic APIs: product list, stock per location, adding designs on the
product, and editing one confirmed design from its row (name, price, other names, remove; owner, 2026-11-03)."""
import asyncio
import subprocess
from pathlib import Path
from playwright.async_api import async_playwright, expect
from check_foundation import BASE, FRONTEND, HERE, context_with_api, payload, wait_for_server

OUT = Path(__file__).resolve().parents[3] / '.local/products-series/browser'
LOCATIONS = [
    {'id': 11, 'store_id': 1, 'store_code': 'DT', 'code': 'floor', 'name': 'Floor', 'opening_verified': True},
    {'id': 12, 'store_id': 1, 'store_code': 'DT', 'code': 'upstairs', 'name': 'Upstairs', 'opening_verified': True},
]


def product(pid, form, name, design=None, floor=0, upstairs=0):
    return {'id': pid, 'sku': f'SKU-{pid}', 'name': name, 'jizhanming': name, 'series_id': 5, 'stock_form': form,
            'stock_unit': {'sealed_set': 'set', 'random_box': 'box'}.get(form, 'piece'), 'design_name': design,
            'identity_status': 'verified',
            'balances': [{'location_id': 11, 'disposition': 'saleable', 'quantity': floor, 'version': 1},
                         {'location_id': 12, 'disposition': 'saleable', 'quantity': upstairs, 'version': 1}]}


SERIES = {'mode': 'authoritative', 'locations': LOCATIONS, 'unassigned_count': 0, 'series': [
    {'id': 5, 'name': 'Dream Series', 'product_id': 52, 'products': [
        product(51, 'sealed_set', 'Dream 整端', floor=1, upstairs=3),
        product(52, 'random_box', 'Dream 盲盒', floor=2),
        product(53, 'confirmed_design', 'Dream Rabbit', 'Rabbit 兔子', floor=2, upstairs=1),
        product(54, 'confirmed_design', 'Dream Cat', 'Cat 猫', floor=0, upstairs=0),
    ]},
    {'id': 6, 'name': 'Empty Series', 'product_id': None, 'products': []},
    # 盒/端 = 6 typed in 编辑 Edit, no 整端 yet (TT0015 on 2 Dec): the set is offered with the number, not asked again.
    {'id': 7, 'name': 'Miffy Halloween', 'product_id': 70, 'products': [
        {**product(70, 'random_box', 'Miffy 盲盒', floor=4), 'series_id': 7, 'boxes_per_dan': 6},
        {**product(72, 'confirmed_design', 'Miffy Ghost', 'Ghost 幽灵'), 'series_id': 7},
    ]},
    # No 盒/端 typed: the set is added by typing its size.
    {'id': 8, 'name': 'Plain Box', 'product_id': 80, 'products': [
        {**product(80, 'random_box', 'Plain 盲盒'), 'series_id': 8, 'boxes_per_dan': None},
        {**product(82, 'confirmed_design', 'Plain One', 'One'), 'series_id': 8},
    ]},
]}


ADDED = []
RABBIT = {'id': 53, 'sku': 'SKU-53', 'design_name': 'Rabbit 兔子', 'jizhanming': 'Dream Rabbit 兔子', 'price': 26.99,
          'stock_form': 'confirmed_design', 'aliases': [{'id': 7, 'alias': '梦兔'}]}


async def until(check):
    for _ in range(50):
        if check():
            return
        await asyncio.sleep(0.1)
    raise AssertionError('the page never sent the expected request')


def api(path, query, request):
    if path == '/api/inventory/series':
        return SERIES
    if path == '/api/products/70/sealed-set':
        return {'product_id': 70, 'series_id': 7, 'set_product_id': 71}
    if path == '/api/products/52/designs':
        return {'product_id': 52, 'series_id': 5, 'product_ids': [60, 61]}
    if path == '/api/products/53':
        return {**RABBIT, 'aliases': RABBIT['aliases'] + [
            {'id': 8 + n, 'alias': r.post_data_json['alias']} for n, r in enumerate(ADDED)]}
    if path == '/api/products/53/design/edit':
        return {**RABBIT, **request.post_data_json}
    if path == '/api/products/aliases':
        ADDED.append(request)
        return {'ok': True}
    if path == '/api/products/53/design/remove':
        return {'ok': True}
    return payload(path, query, False)


async def flow(browser, width):
    ADDED.clear()
    state = {'mode': 'data', 'api_payload': api}
    context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 900}, auth={'role': 'manager'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    console = []
    page.on('console', lambda entry: console.append(f'{entry.type}: {entry.text}'))
    page.on('framenavigated', lambda frame: console.append(f'navigated: {frame.url}') if frame == page.main_frame else None)
    try:
        await page.goto(BASE + '/products/series')
        tabs = page.get_by_role('navigation', name='Products sections')
        await expect(tabs.locator('a[href="/products/series"]')).to_have_attribute('aria-current', 'page')
        # Clover 对应, the one-off review from before the opening count, left the tabs (popcore-work#211); 销售 → 名称
        # links to it and its address still opens (check_clover_matching.py).
        await expect(tabs.locator('a[href="/products/clover-matching"]')).to_have_count(0)
        await expect(tabs.get_by_role('link')).to_have_count(4)
        if width < 768:
            await page.get_by_role('button', name='Dream Series', exact=False).click()
        detail = page.get_by_role('region', name='Dream Series')
        await expect(detail.get_by_text('Rabbit 兔子', exact=True)).to_be_visible()
        # Figures: 2 confirmed designs, 1 sealed set, 1 single box, design stock 3 (floor 2 · upstairs 1).
        figures = detail.locator('.pc-figures > div')
        await expect(figures.nth(0).locator('strong')).to_have_text('2')
        await expect(figures.nth(1).locator('strong')).to_have_text('1')
        await expect(figures.nth(2).locator('strong')).to_have_text('1')
        await expect(figures.nth(3).locator('strong')).to_have_text('3')
        await expect(figures.nth(3).get_by_text('楼面 2 · 楼上 1', exact=True)).to_be_visible()
        rabbit = detail.get_by_role('row').filter(has_text='Rabbit 兔子')
        await expect(rabbit.locator('td').nth(-1)).to_contain_text('3')

        # The set already has its 整端, so only designs can be added.
        await expect(detail.get_by_role('button', name='+ 整端 Add sealed set')).to_have_count(0)
        await detail.get_by_role('button', name='+ 确认款 Add designs').click()
        names = page.get_by_role('textbox', name='Design names, one per line')
        save = detail.get_by_role('button', name='Save', exact=False)
        await names.fill('Bear 熊\nbear 熊')
        await expect(page.get_by_text('Each design name must be unique.', exact=True)).to_be_visible()
        await expect(save).to_be_disabled()
        await names.fill('Bear 熊\nFox 狐狸')
        await save.click()
        await expect(names).to_have_count(0)
        posts = [r for r in state['requests'] if r['path'] == '/api/products/52/designs' and r['method'] == 'POST']
        assert len(posts) == 1 and posts[0]['idempotency_key'], posts
        assert posts[0]['post_data'] == {'design_names': ['Bear 熊', 'Fox 狐狸']}, posts
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
        await page.screenshot(path=OUT / f'series-{width}.png', full_page=True)

        # Edit one confirmed design from its row: other names, then rename it (even with stock) and price it.
        await detail.get_by_role('button', name='Edit Rabbit 兔子').click()
        editor = page.get_by_role('group', name='Edit Rabbit 兔子')
        await expect(editor.get_by_text('梦兔', exact=True)).to_be_visible()
        await editor.get_by_label('Add other name', exact=True).fill('兔兔')
        await editor.get_by_role('button', name='添加 Add').click()
        await until(lambda: [r['post_data'] for r in state['requests'] if r['path'] == '/api/products/aliases']
                    == [{'product_id': 53, 'alias': '兔兔'}])
        await expect(editor.get_by_text('兔兔', exact=True)).to_be_visible()
        name = editor.get_by_label('Design name', exact=True)
        save = editor.get_by_role('button', name='保存 Save')
        await expect(save).to_be_disabled()
        await name.fill('')
        await expect(save).to_be_disabled()
        await name.fill('Rabbit Secret 隐藏兔')
        await editor.get_by_label('Design price', exact=True).fill('39.99')
        await expect(save).to_be_enabled()
        await page.wait_for_timeout(400)  # the button's colour fades in
        # Not full_page: capturing the whole page resizes the window, which in CI can cross the phone
        # breakpoint and remount the desktop series detail, closing the open editor.
        await editor.scroll_into_view_if_needed()
        await page.screenshot(path=OUT / f'design-edit-{width}.png')
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
        await save.click()
        await until(lambda: len([r for r in state['requests'] if r['path'] == '/api/products/53/design/edit']) == 1)
        edit = next(r for r in state['requests'] if r['path'] == '/api/products/53/design/edit')
        assert edit['post_data'] == {'design_name': 'Rabbit Secret 隐藏兔', 'price': 39.99}, edit
        await expect(page.get_by_role('group', name='Edit Rabbit 兔子')).to_have_count(0)
        # Remove one design (the server refuses one with stock or sales).
        await page.get_by_role('region', name='Dream Series').get_by_role('button', name='Edit Rabbit 兔子').click()
        await page.get_by_role('group', name='Edit Rabbit 兔子').get_by_role('button', name='删除 Remove').click()
        await page.get_by_role('button', name='Remove', exact=True).click()
        await until(lambda: len([r for r in state['requests'] if r['path'] == '/api/products/53/design/remove']) == 1)

        # A box whose 盒/端 is typed: 改 opens the number already filled in, and one tap on the offer saves the set.
        await page.goto(BASE + '/products/series?series_id=7')
        miffy = page.get_by_role('region', name='Miffy Halloween')
        offer = miffy.get_by_role('button', name='Add sealed set, 6 boxes per set')
        await expect(offer).to_have_text('+ 整端 · 1 端 = 6 盒')
        await expect(miffy.get_by_role('button', name='+ 整端 Add sealed set')).to_have_count(0)
        for button in (offer, miffy.get_by_role('button', name='Change boxes per sealed set')):
            box = await button.bounding_box()
            assert width >= 768 or box['height'] >= 36, f'tap target {box}'
        await miffy.get_by_role('button', name='Change boxes per sealed set').click()
        await expect(page.get_by_role('spinbutton', name='Boxes per sealed set')).to_have_value('6')
        await miffy.get_by_role('button', name='取消 Cancel').click()
        await page.screenshot(path=OUT / f'set-offer-{width}.png')
        await offer.click()
        await until(lambda: [r['post_data'] for r in state['requests'] if r['path'] == '/api/products/70/sealed-set']
                    == [{'boxes_per_set': 6}])
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
        # No 盒/端 typed: the size is asked, empty.
        await page.goto(BASE + '/products/series?series_id=8')
        plain = page.get_by_role('region', name='Plain Box')
        await plain.get_by_role('button', name='+ 整端 Add sealed set').click()
        await expect(page.get_by_role('spinbutton', name='Boxes per sealed set')).to_have_value('')
        await expect(plain.get_by_role('button', name='保存 Save')).to_be_disabled()
    except Exception:
        # What the page did, for a failure seen only in CI.
        await page.screenshot(path=OUT / f'failure-{width}.png', full_page=True)
        (OUT / f'failure-{width}.log').write_text('\n'.join(console + [f"{r['method']} {r['path']}" for r in state['requests']]))
        raise
    finally:
        await context.close()

    # Staff see the sets and designs but cannot add any.
    state = {'mode': 'data', 'api_payload': api}
    context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 900}, auth={'role': 'staff'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    try:
        await page.goto(BASE + '/products/series?series_id=5')
        await expect(page.get_by_role('region', name='Dream Series').get_by_text('Cat 猫', exact=True)).to_be_visible()
        await expect(page.get_by_role('button', name='+ 确认款 Add designs')).to_have_count(0)
        await expect(page.get_by_role('button', name='Edit Rabbit 兔子')).to_have_count(0)
        await expect(page.get_by_role('button', name='新建系列 New series')).to_have_count(0)
        await expect(page.get_by_role('navigation', name='Products sections').locator('a[href="/products/clover-matching"]')).to_have_count(0)
    finally:
        await context.close()


def catalog_product(pid, sku, name, boxes, sets=()):
    return {'id': pid, 'product_id': pid, 'sku': sku, 'jizhanming': name, 'name_cn_en': name, 'price': 20.99,
            'ip_series': 'Miffy', 'product_type': '盲盒', 'brand': 'TOP TOY', 'boxes_per_dan': boxes, 'notes': '',
            'hidden_count': '', 'hidden_has_small': 0, 'hidden_has_large': 0, 'upstairs_qty': 0, 'instore_qty': 4,
            'claw_qty': 0, 'series_id': None, 'stock_form': 'random_box', 'stock_unit': 'box', 'design_name': None,
            'identity_status': 'verified', 'aliases': [], 'barcodes': [], 'conversions': [], 'parent': None,
            'sub_items': [{'id': pid + 1, 'sku': f'{sku}-SET', 'jizhanming': f'{name} 整端', 'name_cn_en': None,
                           'stock_form': 'sealed_set', 'stock_unit': 'set', 'design_name': None, 'price': None,
                           'aliases': []} for _ in sets]}


# TT0015 on 2 Dec: 盒/端 = 6 typed and no 整端; PM0090 has its 整端 at 12.
CATALOG = {70: catalog_product(70, 'TT0015', '米菲万圣节', 6), 90: catalog_product(90, 'PM0090', '梦游', 12, sets=(1,))}


def catalog_api(path, query, request):
    if path == '/api/products/search':
        return list(CATALOG.values())
    for pid, item in CATALOG.items():
        if path == f'/api/products/{pid}':
            if request.method == 'PATCH':
                return {'ok': True, 'sealed_set': {'change': 'created', 'set_product_id': 71, 'set_sku': 'TT0015-SET',
                                                   'boxes_per_set': request.post_data_json['boxes_per_dan']}}
            return item
        if path == f'/api/products/{pid}/inventory-identity':
            return {key: item[key] for key in ('id', 'sku', 'series_id', 'stock_form', 'stock_unit', 'design_name',
                                               'identity_status')} | {'series_name': None, 'barcodes': [], 'conversions': []}
    if path == '/api/product-series':
        return []
    return payload(path, query, False)


async def set_size_flow(browser, width):
    """盒/端 is asked once (owner, 2026-12-02): the product's 子项 offers the set with the number already typed, and
    编辑 Edit says what saving does to the set."""
    state = {'mode': 'data', 'api_payload': catalog_api}
    context, page = await context_with_api(browser, state, viewport={'width': width, 'height': 900}, auth={'role': 'manager'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store', JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    phone = width < 768
    try:
        await page.goto(BASE + '/products')
        await page.get_by_text('米菲万圣节', exact=True).first.click()
        detail = page.locator('.ant-drawer') if phone else page.get_by_role('complementary', name='Product detail')
        offer = detail.get_by_role('button', name='Add sealed set, 6 boxes per set')
        await expect(offer).to_have_text('+ 整端 · 1 端 = 6 盒')
        change = detail.get_by_role('button', name='Change boxes per sealed set')
        for button in (offer, change):
            box = await button.bounding_box()
            assert not phone or min(box['height'], box['width']) >= 36, f'tap target {box}'
        await page.wait_for_timeout(400)  # the phone sheet slides in: picture it at rest
        await page.screenshot(path=OUT / f'detail-set-offer-{width}.png')
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')

        # 编辑 Edit: the number is there. Left alone, the save promises nothing about a set (the app is live: a
        # save changes only what the person changed); typed, the window says the save makes the set.
        await detail.get_by_role('button', name='编辑 Edit').click()
        modal = page.locator('.ant-modal').filter(has_text='编辑产品 Edit product')
        await expect(modal.get_by_label('盒/端 Boxes per set')).to_have_value('6')
        await expect(modal.get_by_role('status')).to_have_count(0)
        await modal.get_by_label('盒/端 Boxes per set').fill('8')
        await expect(modal.get_by_role('status')).to_have_text('保存后生成整端 TT0015-SET · 1 端 = 8 盒')
        await modal.get_by_role('status').scroll_into_view_if_needed()
        await page.screenshot(path=OUT / f'edit-set-line-{width}.png')
        await modal.get_by_role('button', name='保存 Save').click()
        await expect(page.get_by_text('已保存 Saved · 已生成整端 TT0015-SET（1 端 = 8 盒）')).to_be_visible()
        [saved] = [r for r in state['requests'] if r['method'] == 'PATCH']
        assert saved['path'] == '/api/products/70' and saved['post_data']['boxes_per_dan'] == 8, saved

        # A product that has its set: the window names it, and warns before the size changes.
        # (On a phone, 编辑 Edit closed the detail sheet.)
        await page.get_by_text('梦游', exact=True).first.click()
        await expect(detail.get_by_text('PM0090-SET', exact=True)).to_be_visible()
        await expect(detail.get_by_role('button', name='+ 确认款 Add designs')).to_be_visible()
        await expect(detail.get_by_role('button', name='Add sealed set')).to_have_count(0)
        await detail.get_by_role('button', name='编辑 Edit').click()
        line = modal.get_by_role('status')
        await expect(line).to_have_text('整端 PM0090-SET · 1 端 = 12 盒')
        await modal.get_by_label('盒/端 Boxes per set').fill('6')
        await expect(line).to_have_text('保存后 PM0090-SET 改成 1 端 = 6 盒（原来 12 盒）。已开的端不变。')
        await line.scroll_into_view_if_needed()
        await expect(page.locator('.ant-message-notice')).to_have_count(0, timeout=10000)  # the earlier "saved" toast
        await page.screenshot(path=OUT / f'edit-set-resize-{width}.png')
        await modal.get_by_role('button', name='取消 Cancel').click()
        assert len([r for r in state['requests'] if r['method'] == 'PATCH']) == 1
    except Exception:
        await page.screenshot(path=OUT / f'failure-set-size-{width}.png', full_page=True)
        raise
    finally:
        await context.close()


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'vite.log').open('w') as log:
        process = subprocess.Popen(['node', 'node_modules/vite/bin/vite.js', '--config', str(HERE / 'vite.config.mjs')], cwd=FRONTEND, stdout=log, stderr=log)
        try:
            await wait_for_server(process)
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                try:
                    for width in (390, 1280):
                        await flow(browser, width)
                        await set_size_flow(browser, width)
                finally:
                    await browser.close()
            print('PASS: Products sets & designs, stock per location, adding and editing designs, the set offered and '
                  'edited with its 盒/端, and staff limits at 390/1280.')
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == '__main__':
    asyncio.run(main())
