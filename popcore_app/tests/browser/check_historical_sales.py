"""Historical sales scope, saved-price truth and mapping UX against isolated APIs."""
import asyncio
import json
import subprocess
from urllib.parse import parse_qs
from playwright.async_api import async_playwright, expect
from check_foundation import FRONTEND, HERE, ROOT, context_with_api
from fixtures import payload as foundation_payload

BASE = 'http://127.0.0.1:5195'
OUT = ROOT / '.local' / 'historical-sales'


def api(path, query, request):
    params = parse_qs(query)
    store = params.get('store_code', ['DT'])[0]
    date = params.get('date', ['2026-09-18'])[0]
    if path == '/api/sales':
        return [{'id':1, 'product_id':1, 'date':date, 'qty_pos':2, 'qty_cash':0, 'qty_sold':2, 'notes':'', 'sku':f'{store}-RED', 'jizhanming':f'{store} Red design', 'name_cn_en':'', 'price':999, 'unit_price':10, 'ip_series':'Garden'},
                {'id':2, 'product_id':2, 'date':date, 'qty_pos':1, 'qty_cash':0, 'qty_sold':1, 'notes':'', 'sku':f'{store}-BLUE', 'jizhanming':f'{store} Blue design', 'name_cn_en':'', 'price':999, 'unit_price':None, 'ip_series':'Garden'}]
    if path == '/api/sales/summary': return [{'date':'2026-09-18','product_count':2,'total_pos':3,'total_cash':0,'total_sold':3},{'date':'2026-09-01','product_count':1,'total_pos':1,'total_cash':0,'total_sold':1}]
    if path == '/api/products/aliases' and request.method == 'GET':
        return [{'id':9,'alias':'garden mix','created_by':'system_seed','product_id':3,'jizhanming':'Generic garden','sku':'GARDEN-GREEN'}]
    if path == '/api/sales/name-picks': return {'picks':[],'days':[]}
    if path == '/api/sales/history-matches': return {'items':[],'total_rows':0,'page':1,'page_size':25}
    if path == '/api/products/search': return [{'id':3,'sku':'GARDEN-GREEN','jizhanming':'Generic garden','series_name':'Garden','design_name':'Green','stock_form':'confirmed_design'}]
    if request.method != 'GET': return {'ok':True}
    return foundation_payload(path,query)


async def setup(browser,width=1440):
    state={'api_payload':api}
    context,page=await context_with_api(browser,state,viewport={'width':width,'height':1000},auth={'role':'admin'})
    await context.add_init_script("localStorage.setItem('popcore_selected_store',JSON.stringify({id:1,code:'DT',name:'Downtown'}))")
    return context,page,state


async def detail_checks(browser,width):
    """The separate day page is gone (popcore-work#210): its address opens that day in 历史日报, with its top-ten chart."""
    context,page,state=await setup(browser,width)
    await page.goto(BASE+'/sales/day/2026-09-18')
    await expect(page).to_have_url(BASE+'/sales?date=2026-09-18')
    await expect(page.get_by_role('heading',name='销售',exact=True)).to_be_visible()
    await expect(page.get_by_text('DT Red design',exact=True).first).to_be_visible()
    assert any('date=2026-09-18' in req['query'] for req in state['requests'] if req['path']=='/api/sales')
    await page.get_by_label('Operations store',exact=True).select_option('MK')
    await expect(page.get_by_text('MK Red design',exact=True).first).to_be_visible()
    await expect(page.get_by_text('DT Red design',exact=True)).to_have_count(0)
    await expect(page.get_by_text('Saved-price estimate',exact=True).first).to_be_visible()
    await expect(page.get_by_text('1 product has no saved price.',exact=False)).to_be_visible()
    # 销量前十 Top 10 by units, the chart the day page had: folded until asked for, one bar per product, best first.
    top=page.locator('details.pc-hist-top')
    await expect(top.locator('svg')).to_have_count(0)
    await top.locator('summary').click()
    await expect(top.get_by_role('application').or_(top.locator('svg.recharts-surface')).first).to_be_visible()
    await expect(top.locator('.recharts-bar-rectangle')).to_have_count(2)
    labels=[text for text in await top.locator('svg text').all_text_contents() if 'design' in text]
    assert labels==['MK Red design','MK Blue design'],labels
    # A recorded date opens inside 历史日报; nothing links to the old day page.
    await expect(page.locator('a[href^="/sales/day/"]')).to_have_count(0)
    async with page.expect_request(lambda request: '/api/sales?' in request.url and 'date=2026-09-01' in request.url):
        await page.get_by_role('region',name='Recorded dates').get_by_role('button',name='2026-09-01',exact=False).click()
    await expect(page).to_have_url(BASE+'/sales?date=2026-09-01')
    # The day's lines and the list of recorded dates are both on the page once it has loaded, on a phone too.
    await expect(page.get_by_text('Report quantities for',exact=False)).to_contain_text('Sep 1, 2026' if width<768 else 'September 1, 2026')
    await expect(page.get_by_text('MK Blue design',exact=True).first).to_be_visible()
    await expect(page.get_by_role('region',name='Recorded dates',exact=True)).to_be_visible()
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    await page.screenshot(path=OUT/f'detail-{width}.png',full_page=True)
    await context.close()


async def sales_checks(browser,width):
    context,page,state=await setup(browser,width)
    await page.goto(BASE+'/sales?date=2026-09-18')
    await expect(page.get_by_role('heading',name='销售',exact=True)).to_be_visible()
    await expect(page.get_by_text('DT Red design',exact=True).first).to_be_visible()
    assert any('date=2026-09-18' in req['query'] for req in state['requests'] if req['path']=='/api/sales')
    await expect(page.get_by_text('Saved-price estimate',exact=True).first).to_be_visible()
    await expect(page.get_by_text('CA$20.00',exact=True).first).to_be_visible()
    await expect(page.get_by_text('1 product has no saved price.',exact=False)).to_be_visible()
    await expect(page.get_by_text('Latest 7 recorded dates',exact=True)).to_be_visible()
    # One 名称 Names entry stands in for 名称记忆, 核对旧名称 and the 名称对应 panel (popcore-work#211).
    await expect(page.get_by_role('link',name='名称 Names',exact=True)).to_have_attribute('href','/sales/names')
    await expect(page.locator('a[href="/sales/name-picks"], a[href="/sales/matching"]')).to_have_count(0)
    await expect(page.get_by_role('button',name='Manage name mappings',exact=False)).to_have_count(0)
    await expect(page.get_by_role('link',name='历史日报 Historical reports',exact=True)).to_have_attribute('aria-current','page')
    qty=page.get_by_label('POS quantity for DT Red design',exact=True)
    await qty.fill('7')
    await page.get_by_role('heading',name='销售',exact=True).click()
    assert not [req for req in state['requests'] if req['method']=='POST']
    await expect(page.get_by_role('button',name='Save DT Red design',exact=True)).to_be_visible()
    state['status_for_path']={'/api/sales/upsert':(409,{'error':'This report requires reconciliation'})}
    await page.get_by_role('button',name='Save DT Red design',exact=True).click()
    await expect(page.get_by_role('alert').filter(has_text='This report requires reconciliation')).to_be_visible()
    await expect(qty).to_have_value('7')
    await page.get_by_role('button',name='Cancel changes to DT Red design',exact=True).click()
    await expect(qty).to_have_value('2')
    state['status_for_path']={}
    await qty.fill('5')
    blue=page.get_by_label('POS quantity for DT Blue design',exact=True)
    await blue.fill('4')
    await page.get_by_role('button',name='Save DT Red design',exact=True).click()
    await expect(page.get_by_role('button',name='Save DT Red design',exact=True)).to_have_count(0)
    await expect(qty).to_have_value('5')
    await expect(blue).to_have_value('4')
    saved=[req for req in state['requests'] if req['path']=='/api/sales/upsert'][-1]['post_data']
    assert saved=={'product_id':1,'date':'2026-09-18','qty_pos':5,'qty_cash':0,'notes':'','store_code':'DT'}
    await page.get_by_role('button',name='Cancel changes to DT Blue design',exact=True).click()
    await qty.fill('8')
    await page.get_by_label('Operations store',exact=True).select_option('MK')
    await expect(page.get_by_label('POS quantity for MK Red design',exact=True)).to_have_value('2')
    assert len([req for req in state['requests'] if req['method']=='POST'])==2
    await page.get_by_role('combobox',name='Add historical product',exact=True).fill('garden')
    await page.get_by_text('Garden · Green · Confirmed',exact=False).click()
    await page.get_by_label('Operations store',exact=True).select_option('DT')
    await expect(page.get_by_role('combobox',name='Add historical product',exact=True)).to_have_value('')
    await page.get_by_role('heading',name='销售',exact=True).click()
    await page.screenshot(path=OUT/f'historical-{width}.png')
    # 名称对应 is a tab of 名称 Names: the same list, the same add and the same delete as the panel 历史日报 had.
    await page.get_by_role('link',name='名称 Names',exact=True).click()
    await expect(page).to_have_url(BASE+'/sales/names')
    tabs=page.get_by_role('navigation',name='Names sections')
    await expect(tabs.get_by_role('link')).to_have_count(3)
    assert await tabs.get_by_role('link').evaluate_all('links=>links.map(link=>link.getAttribute("href"))')==['/sales/names','/sales/names/aliases','/sales/names/past']
    await tabs.get_by_role('link',name='名称对应',exact=False).click()
    await expect(page).to_have_url(BASE+'/sales/names/aliases')
    await expect(tabs.get_by_role('link',name='名称对应',exact=False)).to_have_attribute('aria-current','page')
    await expect(page.get_by_role('heading',name='名称',exact=True)).to_be_visible()
    # The rail (or the phone's bottom bar) keeps 销售 lit.
    nav=page.locator('.pc-bottom-nav' if width==390 else '.pc-sidebar-menu')
    await expect(nav.locator('a[href="/summary"]')).to_have_attribute('aria-current','page')
    mappings=page.get_by_role('region',name='Name mappings')
    row=mappings.get_by_role('row').filter(has_text='garden mix')
    await expect(row).to_contain_text('Generic garden');await expect(row).to_contain_text('GARDEN-GREEN');await expect(row).to_contain_text('预设 Preset')
    # A phone opens on the list: the add form is one closed line until it is tapped. A desktop shows it open.
    add=page.locator('details.pc-alias-add')
    if width==390:
        assert await add.get_attribute('open') is None
        assert (await mappings.bounding_box())['y']<300,await mappings.bounding_box()
        await add.locator('summary').click()
    await expect(add).to_have_attribute('open','')
    await page.get_by_label('Name as written',exact=True).fill('green garden')
    await page.get_by_role('combobox',name='Product for the name',exact=True).fill('garden')
    await page.get_by_text('Garden · Green · Confirmed',exact=False).click()
    await page.get_by_role('button',name='Save name mapping',exact=True).click()
    await expect(page.get_by_label('Name as written',exact=True)).to_have_value('')
    writes=[req for req in state['requests'] if req['path']=='/api/products/aliases' and req['method']=='POST']
    assert len(writes)==1 and writes[0]['post_data']=={'product_id':3,'alias':'green garden'}
    await row.get_by_role('button',name='Delete mapping for garden mix',exact=True).click()
    await page.get_by_role('tooltip').get_by_role('button',name='删除 Delete',exact=True).click()
    await expect(page.get_by_role('tooltip')).to_be_hidden()
    deletes=[req for req in state['requests'] if req['method']=='DELETE']
    assert [req['path'] for req in deletes]==['/api/products/3/aliases/9'],deletes
    # Compact and tappable: rows about 40-58 px, nothing to tap under 36 px, no text under 11 px, no sideways scroll.
    height=(await row.bounding_box())['height']
    assert 40<=height<=58,height
    small=await page.locator('.pc-names a:visible, .pc-names button:visible, .pc-names input:visible').evaluate_all(
        "els=>els.map(e=>[e.getAttribute('aria-label')||e.textContent.trim(),Math.round((e.closest('.ant-select')||e).getBoundingClientRect().height)]).filter(([,h])=>h>1&&h<36)")
    assert width!=390 or not small,small
    tiny=await page.locator('.pc-names *:visible').evaluate_all(
        "els=>els.filter(e=>[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())&&parseFloat(getComputedStyle(e).fontSize)<11).map(e=>e.textContent.trim())")
    assert not tiny,tiny
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    if width==390:await add.locator('summary').click()  # the picture is the screen as a phone opens it
    await page.screenshot(path=OUT/f'names-aliases-{width}.png')
    await context.close()


async def pending_and_race_checks(browser):
    context,page,state=await setup(browser)
    await page.goto(BASE+'/sales?date=2026-09-18')
    await expect(page.get_by_label('POS quantity for DT Red design',exact=True)).to_be_visible()
    await page.get_by_label('POS quantity for DT Red design',exact=True).fill('6')
    # Another admin signs in on the same page (销售 is the admin's since 2026-11-26): the unsaved edit does not carry over.
    await page.evaluate("window.__FOUNDATION_AUTH={role:'admin',sub:'fixture|admin-2'};window.dispatchEvent(new Event('foundation-auth'))")
    await expect(page.get_by_label('POS quantity for DT Red design',exact=True)).to_have_value('2')
    await page.get_by_role('link',name='名称 Names',exact=True).click()
    await page.get_by_role('navigation',name='Names sections').get_by_role('link',name='名称对应',exact=False).click()
    search_release=asyncio.Event()
    first_search=asyncio.Event()
    async def search(route):
        query=parse_qs(route.request.url.split('?',1)[1]).get('q',[''])[0]
        if query=='old':first_search.set();await search_release.wait()
        product={'id':7 if query=='old' else 8,'sku':query.upper(),'jizhanming':query+' product'}
        await route.fulfill(content_type='application/json',body=json.dumps([product]))
    await page.route('**/api/products/search?**',search)
    combo=page.get_by_role('combobox',name='Product for the name',exact=True)
    await combo.fill('old');await first_search.wait();await combo.fill('new')
    await expect(page.get_by_text('new product (NEW)',exact=True)).to_be_visible()
    search_release.set()
    await page.wait_for_timeout(150)
    await expect(page.get_by_text('old product (OLD)',exact=True)).to_have_count(0)
    await page.get_by_text('new product (NEW)',exact=True).click()
    await page.get_by_label('Name as written',exact=True).fill('garden shorthand')
    write_release=asyncio.Event();write_started=asyncio.Event();writes=[]
    async def save(route):
        if route.request.method=='GET':return await route.fallback()
        writes.append(route.request.post_data_json);write_started.set();await write_release.wait()
        await route.fulfill(status=403,content_type='application/json',body='{"error":"Mapping access denied"}')
    await page.route('**/api/products/aliases',save)
    await page.get_by_role('button',name='Save name mapping',exact=True).click();await write_started.wait()
    await expect(page.get_by_label('Name as written',exact=True)).to_be_disabled()
    await expect(combo).to_be_disabled()
    await expect(page.get_by_label('Operations store',exact=True)).to_be_disabled()
    write_release.set()
    await expect(page.get_by_role('alert').filter(has_text='Mapping access denied')).to_be_visible()
    await expect(page.get_by_label('Name as written',exact=True)).to_have_value('garden shorthand')
    await expect(page.get_by_role('button',name='Save name mapping',exact=True)).to_be_disabled()
    assert writes==[{'product_id':8,'alias':'garden shorthand'}]
    await context.close()


async def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'vite.log').open('w') as log:
        process=subprocess.Popen(['node',str(FRONTEND/'node_modules/vite/bin/vite.js'),'--config',str(HERE/'vite.config.mjs'),'--port','5195'],cwd=FRONTEND,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                if process.poll() is not None:raise RuntimeError('Vite test server exited')
                try:
                    _,writer=await asyncio.open_connection('127.0.0.1',5195);writer.close();await writer.wait_closed();break
                except OSError:await asyncio.sleep(.1)
            else:raise RuntimeError('Vite test server did not start')
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(headless=True)
                try:
                    for width in (390,1440):
                        await detail_checks(browser,width)
                        await sales_checks(browser,width)
                    await pending_and_race_checks(browser)
                finally:await browser.close()
        finally:process.terminate();process.wait(timeout=10)

if __name__=='__main__':
    asyncio.run(main())
    print('PASS historical sales scope, estimates, deliberate edits and name mappings at 390/1440')
