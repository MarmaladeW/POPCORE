"""产品 → 编辑 Edit asks each fact once (owner, 2026-12-02, popcore-work#209), in a real browser against the real
Flask app and a disposable database: one 这是什么 Kind control (no 产品类型 radio, no 形态, no 单位), no secret or
release-date fields, and no data lost ("make sure no data is lost during the process"): a product holding a value in
every field the window no longer asks is opened and saved, and every stored value is as it was. Changing the kind
away from 盲盒 keeps the stored 盒/端 and 类型. The product's page reads secret designs, the release date and the
picture from the 图鉴 Dex, and the Dex IP fills a blank IP 系列 only. A new product still stores no stock form.
Widths 390 and 1440, no sideways overflow, tap targets at least 36 px."""
import asyncio
import base64
import subprocess
import sys
from contextlib import closing
from urllib.parse import urlsplit
from playwright.async_api import async_playwright, expect
from check_foundation import FRONTEND, HERE, ROOT

PORT = 5204
BASE = f'http://127.0.0.1:{PORT}'
OUT = ROOT / '.local' / 'product-kind'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a11sAAAAASUVORK5CYII=')
THUMB = 'https://shop.example/img/night-garden-thumb.webp'
GONE = ('产品类型', '形态 Stock form', '单位 Unit', '隐藏款数', '小隐藏', '大隐藏', '发售日期')


async def run(browser, width):
    sys.path.insert(0, str(ROOT / 'popcore_app/tests'))
    from test_product_dex import ProductDexFixture
    fixture = ProductDexFixture()
    fixture.setUp()
    company, ip, series, figures, designs = fixture.book()
    with closing(fixture.connect()) as con:
        # 大熊: a value in every field the window no longer asks (and a 盒/端 its kind does not show).
        con.execute("""UPDATE products SET hidden_count='3', hidden_has_small=1, hidden_has_large=1, hidden='legacy text',
                       hidden_prob_small='1/72', release_date='2023-05-06', boxes_per_dan=4, product_type='大娃',
                       brand='Maker', price=99 WHERE sku='ZZ0002'""")
        # Typed 盲盒 in Products with its 盒/端, never reviewed: no stock form.
        con.execute("""INSERT INTO products(sku, jizhanming, name_cn_en, product_type, boxes_per_dan, ip_series, price)
                       VALUES ('ZZ0005', '新盲盒', 'New box', '盲盒', 8, 'Old Words', 15)""")
        con.execute("UPDATE products SET boxes_per_dan=6 WHERE sku='ZZ0001-SET'")
        con.execute('UPDATE dex_entries SET thumb_url=? WHERE id=?', (THUMB, figures))
        con.commit()
        ids = {row[0]: row[1] for row in con.execute('SELECT sku, id FROM products')}
    contexts, sent, pictures = [], [], []

    def row(sku):
        with closing(fixture.connect()) as con:
            return dict(con.execute('SELECT * FROM products WHERE sku=?', (sku,)).fetchone())

    context = await browser.new_context(viewport={'width': width, 'height': 900})
    contexts.append(context)
    await context.add_init_script("window.__FOUNDATION_AUTH={role:'manager',token:'manager'};"
                                  "localStorage.setItem('popcore_selected_store',JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    page = await context.new_page()

    async def flask_boundary(route):
        parsed = urlsplit(route.request.url)
        if parsed.hostname == 'shop.example':  # the website's picture, loaded by the browser as on the Dex pages
            pictures.append(route.request.url)
            await route.fulfill(status=200, content_type='image/png', body=PNG); return
        if parsed.hostname not in ('127.0.0.1', 'localhost'):
            await route.abort(); return
        if not parsed.path.startswith('/api/'):
            await route.continue_(); return
        body = route.request.post_data_json if route.request.post_data else None
        if route.request.method in ('PATCH', 'POST') and parsed.path.startswith('/api/products'):
            sent.append((route.request.method, parsed.path, body))
        key = route.request.headers.get('idempotency-key')
        response = fixture.client.open(parsed.path + ('?' + parsed.query if parsed.query else ''),
                                       method=route.request.method, json=body,
                                       headers={**fixture.headers('manager'), **({'Idempotency-Key': key} if key else {})})
        await route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)
    await page.route('**/*', flask_boundary)
    phone = width < 768
    detail = page.locator('.ant-drawer') if phone else page.get_by_role('complementary', name='Product detail')
    modal = page.locator('.ant-modal').filter(has_text='编辑产品 Edit product')
    kind = modal.get_by_role('radiogroup', name='这是什么 Kind')

    async def open_detail(sku):
        await page.goto(f'{BASE}/products?product_id={ids[sku]}')
        await expect(detail.get_by_text(sku, exact=True).first).to_be_visible()

    async def open_edit(sku):  # on a phone 编辑 Edit closes the detail sheet, so each edit starts from the product
        await open_detail(sku)
        await detail.get_by_role('button', name='编辑 Edit').click()
        await expect(modal).to_be_visible()

    async def save(note):
        await modal.get_by_role('button', name='保存 Save').click()
        await expect(page.get_by_text(note).first).to_be_visible()
        await expect(modal).to_have_count(0)

    async def fits(name):
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'), name
        await page.screenshot(path=OUT / name, animations='disabled')

    try:
        # 1. One kind control, nothing asked twice; the stored values of the fields that left are untouched.
        before = row('ZZ0002')
        await open_detail('ZZ0002')
        # Not in the book: its own stored secret count and release date are still shown.
        await expect(detail.get_by_text('隐藏款 Secrets (3)')).to_be_visible()
        await expect(detail.get_by_text('2023-05-06')).to_be_visible()
        await expect(detail.get_by_role('button', name='图片 Images')).to_have_count(0)
        await detail.get_by_role('button', name='编辑 Edit').click()
        await expect(kind.get_by_role('radio')).to_have_count(4)
        await expect(kind.get_by_role('radio', name='普通 Ordinary')).to_be_checked()
        for label in GONE:
            await expect(modal.get_by_text(label, exact=False)).to_have_count(0)
        await expect(modal.get_by_label('盒/端 Boxes per set')).to_have_count(0)  # not a blind box: hidden, kept stored
        await page.wait_for_timeout(400)  # the window zooms in: measure it at rest
        for button in await kind.locator('.ant-radio-button-wrapper').all():
            box = await button.bounding_box()
            assert box['height'] >= 36 and box['width'] >= 36, f'tap target {box}'
        for small in await kind.locator('small').all():
            assert float((await small.evaluate('e => getComputedStyle(e).fontSize')).removesuffix('px')) >= 11
        await fits(f'edit-kind-{width}.png')
        await modal.get_by_label('备注 Notes').fill('checked')
        await save('已保存 Saved')
        assert sent == [('PATCH', f"/api/products/{ids['ZZ0002']}", {'notes': 'checked'})], sent
        after = row('ZZ0002')
        # (search_blob is the search text the server rebuilds from the product's own name fields on every edit.)
        assert {key for key in after if after[key] != before[key]} == {'notes', 'search_blob'}, (before, after)
        assert (after['hidden_count'], after['hidden_has_small'], after['hidden_has_large'], after['hidden'],
                after['hidden_prob_small'], after['release_date'], after['stock_unit'], after['boxes_per_dan'],
                after['product_type']) == ('3', 1, 1, 'legacy text', '1/72', '2023-05-06', 'piece', 4, '大娃'), after
        # Saving with nothing changed sends nothing.
        await open_edit('ZZ0002')
        await modal.get_by_role('button', name='保存 Save').click()
        await expect(page.get_by_text('没有改动 Nothing was changed')).to_be_visible()
        assert len(sent) == 1 and row('ZZ0002') == after

        # 2. An unreviewed product typed 盲盒: shown as 盲盒, and opening and saving it gives it no form.
        sent.clear()
        before = row('ZZ0005')
        await open_edit('ZZ0005')
        await expect(kind.get_by_role('radio', name='盲盒 Blind box')).to_be_checked()
        await expect(modal.get_by_label('盒/端 Boxes per set')).to_have_value('8')
        await modal.get_by_role('button', name='保存 Save').click()
        await expect(modal).to_have_count(0)
        assert sent == [] and row('ZZ0005') == before, (sent, before, row('ZZ0005'))
        # Typing 盒/端 sends the number alone. It is not reviewed, so the window promises no 整端 and none is made.
        await open_edit('ZZ0005')
        await modal.get_by_label('盒/端 Boxes per set').fill('9')
        await expect(modal.get_by_role('status')).to_have_count(0)
        await save('已保存 Saved')
        assert sent == [('PATCH', f"/api/products/{ids['ZZ0005']}", {'boxes_per_dan': 9})], sent
        after = row('ZZ0005')
        assert {key for key in after if after[key] != before[key]} == {'boxes_per_dan'}, (before, after)
        with closing(fixture.connect()) as con:
            assert after['boxes_per_dan'] == 9 and con.execute("SELECT 1 FROM products WHERE sku='ZZ0005-SET'").fetchone() is None
        before = after
        # Changing the kind away from 盲盒 hides 盒/端 and keeps it, and the 类型, stored; the unit follows the kind.
        sent.clear()
        await open_edit('ZZ0005')
        await kind.get_by_text('普通', exact=False).click()
        await expect(modal.get_by_label('盒/端 Boxes per set')).to_have_count(0)
        await expect(modal.locator('.ant-form-item').filter(has_text='类型 Type').locator('.ant-select-selection-item')).to_have_text('盲盒')
        await save('已保存 Saved')
        assert sent == [('PATCH', f"/api/products/{ids['ZZ0005']}", {'stock_form': 'ordinary'})], sent
        after = row('ZZ0005')
        assert {key for key in after if after[key] != before[key]} == {'stock_form', 'stock_unit'}, (before, after)
        assert (after['stock_form'], after['stock_unit'], after['boxes_per_dan'], after['product_type'],
                after['identity_status']) == ('ordinary', 'piece', 9, '盲盒', 'unverified'), after

        # 3. In the book: secret designs, the release date and the picture are the Dex's; its blank IP 系列 is offered
        # the Dex IP, and nothing the product stored is blanked.
        sent.clear()
        before = row('ZZ0001')
        await open_detail('ZZ0001')
        await expect(detail.get_by_text('隐藏款 Secrets (2)')).to_be_visible()
        await expect(detail.get_by_text('2025-04-10')).to_be_visible()
        await expect(detail.get_by_text('2024-01-02')).to_have_count(0)
        picture = detail.get_by_role('img', name='Picture of 夜园')
        await expect(picture).to_have_attribute('src', THUMB)
        assert await picture.get_attribute('loading') == 'lazy'
        await expect(picture).to_have_js_property('complete', True)
        assert await picture.evaluate('image => image.naturalWidth') == 1 and pictures == [THUMB], pictures
        await page.wait_for_timeout(400)  # the phone sheet slides in: picture it at rest
        await fits(f'detail-dex-{width}.png')
        await detail.get_by_role('button', name='编辑 Edit').click()
        await expect(kind.get_by_role('radio', name='盲盒 Blind box')).to_be_checked()
        line = modal.locator('.ant-form-item').filter(has_text='IP 系列 IP line')
        await expect(line.get_by_role('combobox')).to_have_text('Moonlings')
        await expect(line.get_by_text('按图鉴填上，保存后写入 Filled from the Dex, saved with this window')).to_be_visible()
        await line.scroll_into_view_if_needed()
        await fits(f'edit-dex-ip-{width}.png')
        await save('已保存 Saved')
        assert sent == [('PATCH', f"/api/products/{ids['ZZ0001']}", {'ip_series': 'Moonlings'})], sent
        after = row('ZZ0001')
        assert {key for key in after if after[key] != before[key]} == {'ip_series', 'search_blob'}, (before, after)
        assert (before['ip_series'], after['ip_series'], after['hidden_count'], after['release_date']) == \
            ('', 'Moonlings', '1', '2024-01-02'), after
        # A product with its own IP 系列 keeps it; the Dex IP is only named beside it.
        with closing(fixture.connect()) as con:
            con.execute("UPDATE products SET ip_series='Old Words' WHERE sku='ZZ0001'")
            con.commit()
        await open_edit('ZZ0001')
        await expect(line.get_by_role('combobox')).to_have_text('Old Words')
        await expect(line.get_by_text('图鉴 Dex IP: Moonlings')).to_be_visible()
        await modal.get_by_role('button', name='取消 Cancel').click()

        # 4. A new product: only 盲盒 or not, kept in its 类型 as before; no stock form is stored.
        sent.clear()
        await page.get_by_role('button', name='Add Product').click()
        new = page.locator('.ant-modal').filter(has_text='新增产品 Add product')
        await expect(new.get_by_role('radio')).to_have_count(2)
        await expect(new.get_by_role('radio', name='普通 Ordinary')).to_be_checked()
        for label in GONE:
            await expect(new.get_by_text(label, exact=False)).to_have_count(0)
        await new.get_by_role('radiogroup', name='这是什么 Kind').get_by_text('盲盒', exact=False).click()
        await expect(new.locator('.ant-form-item').filter(has_text='类型 Type').locator('input')).to_have_value('盲盒')
        await new.get_by_label('POPCORE ID').fill('ZZ0900')
        await new.get_by_label('记账名 Name').fill('新来的')
        await new.get_by_label('盒/端 Boxes per set').fill('12')
        await expect(new.get_by_role('status')).to_have_text('保存后生成整端 ZZ0900-SET · 1 端 = 12 盒')
        await fits(f'new-kind-{width}.png')
        await new.get_by_role('button', name='创建 Create').click()
        await expect(page.get_by_text('已创建 Created · ZZ0900').first).to_be_visible()
        [(method, path, body)] = sent
        assert (method, path, body.get('product_type'), body.get('boxes_per_dan')) == ('POST', '/api/products', '盲盒', 12), body
        assert 'stock_form' not in body and 'stock_unit' not in body, body
        made = row('ZZ0900')
        # As before this change: the 盒/端 typed on a new 盲盒 makes its 整端, which reviews the box.
        assert (made['product_type'], made['boxes_per_dan'], made['stock_form'], row('ZZ0900-SET')['stock_form']) == \
            ('盲盒', 12, 'random_box', 'sealed_set'), made
    except Exception:
        await page.screenshot(path=OUT / f'failure-{width}.png', full_page=True)
        raise
    finally:
        for context in contexts:
            await context.close()
        fixture.tearDown()
        fixture.doCleanups()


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
    print('PASS: 编辑 Edit has one 这是什么 Kind control and no 单位, secret or release-date fields; a save sends only what '
          'changed and every stored value of the removed fields is as it was; an unreviewed 盲盒 gains no form by being '
          'saved; changing the kind keeps 盒/端 and 类型 stored; the product page reads secrets, release date and picture '
          'from the Dex; the Dex IP fills a blank IP 系列 only; a new product stores no stock form; at 390 and 1440 px')
