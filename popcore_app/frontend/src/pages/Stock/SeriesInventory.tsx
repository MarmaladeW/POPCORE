import { Alert, Button, Drawer, Input, Skeleton, Space, Typography } from 'antd'
import { ArrowLeftOutlined, ArrowRightOutlined, DownOutlined, HistoryOutlined, ReloadOutlined, RightOutlined } from '@ant-design/icons'
import { memo, useEffect, useMemo, useState, useRef } from 'react'
import { useAuth0 } from '@auth0/auth0-react'
import { Link, useSearchParams } from 'react-router-dom'
import { useRole, type Role } from '../../auth/useRole'
import { useAppStore } from '../../store'
import { getInventorySeries, type InventorySeries, type SeriesInventoryResult, type SeriesProduct } from '../../api/inventorySeries'
import useCheckoutMutation from '../Sales/useCheckoutMutation'
import { torontoDate } from '../Dashboard/todayPresentation'
import SeriesHistory from './SeriesHistory'
import SeriesStockAction from './SeriesStockAction'
import InventoryPhoto from './InventoryPhoto'
import { inventoryAttention, type InventoryAttention } from '../../lib/inventoryAttention'
import './seriesInventory.css'
import PageHeader from '../../components/pc/PageHeader'
import { useIsPhone } from '../../components/pc/useIsPhone'
import InventoryNav, { useHasClaw } from './InventoryNav'
import RemoveDesigns from '../Products/RemoveDesigns'
import InventoryOverview from './InventoryOverview'
import { ProductCountMarks } from '../Count/CountMarks'
import Refreshing from '../../components/pc/Refreshing'
import { useKept } from '../../lib/useKept'
import { keepDrop } from '../../lib/keep'
import WindowedRows from '../../components/pc/WindowedRows'

const failure = (cause:unknown) => (cause as {_serverMessage?:string})?._serverMessage || 'Unable to load inventory. Please retry.'
const units = (amount:number, unit:string|null) => `${amount} ${unit === 'box' ? (amount===1?'box':'boxes') : `${unit||'unit'}${amount===1?'':'s'}`}`
const dispositionName = (value:string) => ({saleable:'Saleable',hold:'On hold',damaged:'Damaged',trade:'Trade eligible',transit:'In transit',display:'Display'}[value] || value.replaceAll('_',' '))
const saleable = (product:SeriesProduct|undefined, locationId:number|undefined) => product?.balances.find(balance=>balance.location_id===locationId&&balance.disposition==='saleable')

export default function SeriesInventory() {
  const store = useAppStore(state=>state.selectedStore)
  const {user} = useAuth0(), role = useRole()
  if (!store) return <Alert type="info" message="Select a store to view inventory." />
  return <InventoryScope key={`${store.id}|${user?.sub}|${role}`} storeCode={store.code} storeName={store.name} role={role} />
}

function InventoryScope({storeCode,storeName,role}:{storeCode:string;storeName:string;role:Role}) {
  const phone = useIsPhone()
  const hasClaw = useHasClaw()
  const [params,setParams] = useSearchParams()
  const rawId = params.get('series_id'), selectedId = rawId && /^\d+$/.test(rawId) && Number(rawId)>0 ? Number(rawId) : undefined
  // A plain product (no designs or sealed set, so no series) opens on its own.
  const rawProductId = params.get('product_id'), productId = rawProductId && /^\d+$/.test(rawProductId) && Number(rawProductId)>0 ? Number(rawProductId) : undefined
  const opened = selectedId ?? productId
  const [query,setQuery] = useState(''), [search,setSearch] = useState(''), [refresh,setRefresh] = useState(0)
  const productsRef = useRef<HTMLElement>(null)
  const [historyOpen,setHistoryOpen] = useState(false)
  const [panel,setPanel] = useState<'identify'>(), [saved,setSaved] = useState<'identify'|'stock'>()
  const [sourceId,setSourceId] = useState<number>(), [designId,setDesignId] = useState<number>(), [locationId,setLocationId] = useState<number>()
  const [openSetId,setOpenSetId] = useState<number>()
  const [detailId,setDetailId] = useState<number>()
  const [stockAction,setStockAction] = useState<{kind:'move'|'open_set';productId:number}>()
  const [stockFilter,setStockFilter] = useState<'all'|'attention'|InventoryAttention>('all')
  const [designQuery,setDesignQuery] = useState('')
  const [order,setOrder] = useState<ListOrder>(()=>{
    try{const saved=localStorage.getItem('pc-inventory-order');return saved==='oldest'||saved==='name'?saved:'newest'}catch{return 'newest'}
  })
  function chooseOrder(next:ListOrder){setOrder(next);try{localStorage.setItem('pc-inventory-order',next)}catch{/* private mode */}}
  const [showSideLocations,setShowSideLocations] = useState(false)
  const [quantity,setQuantity] = useState(1), [reason,setReason] = useState('')
  // Coming back to 库存 shows the last answer at once and reads it again (lib/useKept.ts). These are numbers people
  // act on, so the 正在更新 mark says they are the earlier ones until the new answer is in; after a change made here
  // the earlier answer is let go, and a failed read shows the error, not the earlier numbers.
  const inventory = useKept<SeriesInventoryResult>(`inventory|${storeCode}|${selectedId}|${productId}|${opened ? '' : search}`,
    signal=>getInventorySeries(storeCode,opened ? '' : search,selectedId,signal,productId))
  const data = inventory.data
  const current = inventory.loading||inventory.refreshing ? undefined : {error:inventory.error ? failure(inventory.error) : undefined}
  function reload(afterChange=false) {
    if (afterChange) {keepDrop('inventory|');keepDrop('overview|')}
    inventory.reload(afterChange);setRefresh(value=>value+1)
  }
  const plain = productId ? data?.products?.find(product=>product.id===productId) : undefined
  const selected = selectedId ? data?.series.find(series=>series.id===selectedId)
    : plain ? {id:0, name:plain.name, product_id:plain.id, products:[plain, ...(plain.variations ?? [])]} : undefined
  const standalone = !!plain
  // A 查看者 Viewer counter account only looks (owner, 2026-11-19).
  const staffRole = ['staff','manager','admin'].includes(role)
  const canWork = storeCode!=='ALL' && staffRole
  const manager = storeCode!=='ALL' && ['manager','admin'].includes(role)
  const mutation = useCheckoutMutation(()=>{
    setSaved('identify')
    setPanel(undefined); setSourceId(undefined); setDesignId(undefined); setLocationId(undefined); setOpenSetId(undefined); setQuantity(1); setReason('')
    reload(true)
  })
  const locked = mutation.pending || mutation.saving
  useEffect(()=>{
    window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:locked}))
    return ()=>{window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:false}))}
  },[locked])

  useEffect(()=>{setPanel(undefined);setHistoryOpen(false);setDetailId(undefined);setStockAction(undefined);setDesignQuery('');setSourceId(undefined);setDesignId(undefined);setLocationId(undefined);setOpenSetId(undefined)},[selectedId,productId])

  const source = selected?.products.find(product=>product.id===sourceId)
  const design = selected?.products.find(product=>product.id===designId)
  const sourceBalance = saleable(source,locationId), targetBalance = saleable(design,locationId)
  const location = data?.locations.find(item=>item.id===locationId)
  const openSets = source?.open_sets?.filter(item=>item.location_id===locationId&&item.remaining_qty>0) || []
  const selectedSet = openSets.find(item=>item.id===openSetId)
  const availableSource = openSetId ? selectedSet?.remaining_qty||0 : Math.max(0,(sourceBalance?.quantity||0)-openSets.reduce((total,item)=>total+item.remaining_qty,0))
  const identifyReady = canWork && data?.mode==='authoritative' && location?.opening_verified && source?.identity_status==='verified' && design?.identity_status==='verified'
    && sourceBalance?.quantity!=null && sourceBalance.version!=null && targetBalance?.quantity!=null && targetBalance.version!=null
    && Number.isInteger(quantity) && quantity>0 && quantity<=sourceBalance.quantity && quantity<=availableSource && !!reason.trim()

  function identify() {
    if (!identifyReady || !source || !design || !location || !sourceBalance || !targetBalance) return
    void mutation.run('/goods/identify',{source_product_id:source.id,design_product_id:design.id,location_id:location.id,quantity,
      source_version:sourceBalance.version,target_version:targetBalance.version,business_date:torontoDate(),reason:reason.trim(),...(openSetId?{open_set_id:openSetId}:{})})
  }

  const detail = selected?.products.find(product=>product.id===detailId)
  const detailName = detail?.design_name||detail?.name
  const actionProduct = selected?.products.find(product=>product.id===stockAction?.productId)
  function openStockAction(kind:'move'|'open_set',productId:number) {setDetailId(undefined);setStockAction({kind,productId});setSaved(undefined)}
  const designs = selected?.products.filter(product=>product.stock_form==='confirmed_design') || []
  // A series reads top-down: sealed sets, then single boxes, then each confirmed design. The product that owns the
  // series is its single box even before its stock type is reviewed.
  const isBox = (product:SeriesProduct) => product.stock_form==='random_box' || (product.stock_form===null && product.id===selected?.product_id)
  const sections = standalone && selected && !plain?.variations?.length ? [
    {key:'stock', title:'库存 Stock', note:'', label:'Product inventory', products:selected.products},
  ] : selected ? ([
    {key:'sealed_set', title:'整端 Sealed sets', note:'Unopened sets', label:'Sealed set inventory', products:selected.products.filter(product=>product.stock_form==='sealed_set')},
    {key:'random_box', title:'单盒 Single boxes', note:'Design not yet confirmed', label:'Single box inventory', products:selected.products.filter(isBox)},
    {key:'confirmed_design', title:'确认款 Confirmed designs', note:'Each design is stocked separately', label:'Confirmed design inventory', products:designs},
    {key:'ordinary', title:'Other products', note:'', label:'Other product inventory', products:selected.products.filter(product=>product.stock_form==='ordinary')},
    {key:'review', title:'Identity needs review', note:'', label:'Unreviewed inventory', products:selected.products.filter(product=>product.stock_form===null&&!isBox(product))},
  ] as const) : []
  function matchesStock(product:SeriesProduct, siblings:readonly SeriesProduct[]=[]) {
    const attention=inventoryAttention(product,data?.locations||[],sealedSetFor(product,siblings))
    const match=stockFilter==='all'||(stockFilter==='attention'?attention.length>0:attention.includes(stockFilter))
    const needle=designQuery.trim().normalize('NFKC').toLocaleLowerCase()
    return match&&(!selected||!needle||[product.name,product.design_name,product.sku,product.jizhanming,product.name_cn_en,product.alias_text].filter(Boolean).join(' ').normalize('NFKC').toLocaleLowerCase().includes(needle))
  }
  // One list: a series (product with designs or a sealed set) opens its sub-items; a plain product opens its own stock.
  // Newest added first by default (owner, 2026-11-02). Products are numbered in the order they were added, as in the
  // catalog, so a series sorts by its own product.
  // Worked out once per answer, stock view and order (popcore-work#199): typing in the search box changes none of
  // them, so the list below is not drawn again on every letter. matchesStock reads exactly what is listed at the end:
  // the answer, the stock view, and (inside one series only) the design search.
  const {entries,seriesCount} = useMemo(()=>{
    const visibleSeries=data?.series.filter(series=>stockFilter==='all'||series.products.some(product=>matchesStock(product,series.products)))||[]
    const visiblePlain=data?.products?.filter(product=>stockFilter==='all'||[product,...(product.variations??[])].some(item=>matchesStock(item)))||[]
    const entries:ListEntry[]=[
      ...visibleSeries.map(series=>({key:`s${series.id}`,name:series.name,added:series.product_id??Math.max(0,...series.products.map(product=>product.id)),series})),
      ...visiblePlain.map(product=>({key:`p${product.id}`,name:product.name,added:product.id,product}))]
      .sort((a,b)=>order==='name'?a.name.localeCompare(b.name,'zh-CN'):order==='newest'?b.added-a.added:a.added-b.added)
    return {entries,seriesCount:visibleSeries.length}
  },[data,stockFilter,order,designQuery,selected])

  const filterBar = data&&<div className="pc-series-filterbar"><label>库存状态<select aria-label="Inventory status" value={stockFilter} onChange={event=>setStockFilter(event.target.value as typeof stockFilter)} disabled={locked}>
          <option value="all">全部 All</option><option value="attention">待处理 Attention</option><option value="out_of_stock">缺货 Out of stock</option><option value="replenish">楼面要补 Refill floor</option><option value="unverified">未核对 Unverified</option><option value="condition">暂扣 · 损坏 Held</option>
        </select></label>{!opened&&<label>排序<select aria-label="List order" value={order} onChange={event=>chooseOrder(event.target.value as ListOrder)} disabled={locked}>
          <option value="newest">最新添加 Newest added</option><option value="oldest">最早添加 Oldest added</option><option value="name">名称 A–Z</option>
        </select></label>}{selected&&<Input aria-label="Find design in this series" placeholder="Find a design" value={designQuery} onChange={event=>setDesignQuery(event.target.value)} disabled={locked} allowClear/>}
          {selected&&data.locations.some(location=>SIDE_LOCATIONS.includes(location.code))&&<label className="pc-series-side-toggle"><input type="checkbox" checked={showSideLocations} onChange={event=>setShowSideLocations(event.target.checked)}/>陈列 · 娃娃机 Display &amp; claw</label>}</div>
  // 商品 Products comes after the dashboard (owner, 2026-11-03); a search brings its results into view.
  function runSearch(value:string) {
    setSearch(value.trim())
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    window.requestAnimationFrame(()=>productsRef.current?.scrollIntoView({behavior:reduce?'auto':'smooth',block:'start'}))
  }

  return <main className="pc-series-inventory">
    <PageHeader
      title={selected?.name || '库存'}
      sub={selected ? <>{storeName} · {data?.locations.length} stock locations</> : `Inventory${storeName ? ` · ${storeName}` : ''}`}
      back={opened ? { label: '全部商品', to: '/stock' } : undefined}
      actions={<>{!opened&&<InventoryNav hasClaw={hasClaw} phone={false}/>}<div className="pc-series-toolbar">
          <Button className="pc-series-refresh" aria-label="Refresh inventory" title="Refresh inventory" icon={<ReloadOutlined />} disabled={locked} onClick={()=>reload()} />
          {selected&&!standalone&&<Button aria-label="Show movement history" icon={<HistoryOutlined />} disabled={locked} onClick={()=>setHistoryOpen(true)}>记录 History</Button>}
          {selected&&!standalone&&canWork&&<Button disabled={locked} onClick={()=>{setPanel('identify');setSaved(undefined)}}>识别盲盒 Identify boxes</Button>}
        </div></>}
      phoneAction={undefined} />
    {phone&&!opened&&<InventoryNav hasClaw={hasClaw} phone/>}
    {/* 正在更新 floats low on the screen, so its place here changes nothing to the eye; it comes before the phone's
        refresh button so that it never sits between that button and the 概况 title whose line the button shares. */}
    {inventory.refreshing&&<Refreshing at={inventory.at}/>}
    {phone&&<div className="pc-series-phone-tools"><div className="pc-series-toolbar">
          <Button className="pc-series-refresh" aria-label="Refresh inventory" title="Refresh inventory" icon={<ReloadOutlined />} disabled={locked} onClick={()=>reload()} />
          {selected&&!standalone&&<Button aria-label="Show movement history" icon={<HistoryOutlined />} disabled={locked} onClick={()=>setHistoryOpen(true)}>记录 History</Button>}
          {selected&&!standalone&&canWork&&<Button disabled={locked} onClick={()=>{setPanel('identify');setSaved(undefined)}}>识别盲盒 Identify boxes</Button>}
        </div></div>}
    {storeCode==='ALL'&&<Alert type="info" showIcon message="Viewing all authorized stores. Select one store to receive, count, or identify stock." />}
    {!opened&&<InventoryOverview storeCode={storeCode} refresh={refresh}/>}
    {saved&&<Alert type="success" showIcon message={`${saved==='stock'?'Stock change':'Identification'} saved. ${current?.error?'Inventory refresh needed.':current?'Inventory refreshed.':'Refreshing inventory.'}`} />}
    {!panel&&mutation.notice}
    {inventory.loading?<Skeleton active paragraph={{rows:5}}/>:current?.error?<Alert type="error" showIcon message={current.error} action={<Button disabled={locked} onClick={()=>reload()}>Retry inventory</Button>}/>:
      data&&<>
        {data.mode!=='authoritative'&&<Alert type="warning" showIcon message="Not live yet: quantities stay Unknown until the store goes live. Counts saved in 盘点 Stocktake are kept and show here from then."/>}
        {opened&&filterBar}
        {(rawId&&!selectedId)||(rawProductId&&!productId)?<Alert type="error" message="Invalid inventory reference."/>:opened&&!selected?<Alert type="warning" message="This product is unavailable in the selected scope."/>:selected?<>
          {/* One 盘点 (owner, 2026-12-01): the Stocktake card, before and after go-live. New goods come in through 移货. */}
          {canWork&&(selected.product_id||selected.products[0])&&<div className="pc-series-batch pc-series-batch-top">
            <Link className="pc-btn pc-btn-ink" to={`/count?product=${selected.product_id||selected.products[0].id}`}>盘点 Count</Link>
            {data.mode==='authoritative'&&<Link className="pc-btn" to={`/move?from=new&product=${selected.product_id||selected.products[0].id}`}>新到货 New arrival</Link>}
          </div>}
          {sections.map(section=>{
            const products=section.products.filter(product=>matchesStock(product,selected.products))
            if(!section.products.length&&(section.key!=='confirmed_design'||standalone))return null
            const summary=inStockSummary(section.products)
            return <section className={'pc-series-section'+(section.key==='confirmed_design'?'':' pc-series-packaging')} key={section.key} aria-labelledby={`${section.key}-heading`}>
              <div className="pc-series-section-heading"><div><h3 id={`${section.key}-heading`}>{section.title}</h3>{section.note&&<p>{section.note}</p>}</div>{summary?<span className="pc-series-count">{summary}</span>:section.key==='confirmed_design'&&<span className="pc-series-count">{designs.length} designs</span>}</div>
              <StockTable products={products} data={data} fold={stockFilter==='all'&&!designQuery.trim()} onDetail={setDetailId} label={section.label}
                locations={visibleLocations(data.locations, products, showSideLocations, section.key==='confirmed_design')} />
            </section>
          })}
        </>:!rawId&&!rawProductId&&<>
          <section ref={productsRef} className="pc-inv-products" aria-labelledby="pc-inv-products-heading">
          <div className="pc-inv-products-head"><h2 id="pc-inv-products-heading">商品 <small>Products</small></h2><span>{entries.length} products · {seriesCount} with designs</span></div>
          <div className="pc-series-search"><Input.Search aria-label="Search series or design" placeholder="搜产品、系列、确认款或 SKU" value={query} onChange={event=>setQuery(event.target.value)} onSearch={runSearch} disabled={locked} allowClear /></div>
          {filterBar}
          {!entries.length?<p className="pc-series-empty">没有符合的产品。换个搜索词或库存状态试试。</p>
            :<ProductList entries={entries} locations={data.locations} live={data.mode==='authoritative'} phone={phone}/>}
          </section>
        </>}
        {selected?.product_id&&manager&&<footer className="pc-series-footer">
          <Link to={`/products?product_id=${selected.product_id}`}>添加确认款或整端 Add designs or a sealed set</Link>
          {!standalone&&<RemoveDesigns productId={selected.product_id} designCount={designs.length} onDone={()=>setParams({product_id:String(selected.product_id)})}/>}
        </footer>}
      </>}
    <Drawer rootClassName="pc-inventory-drawer" title="识别盲盒 Identify boxes" width="min(100%, 560px)" open={panel==='identify'} onClose={()=>{if(!locked)setPanel(undefined)}} keyboard={!locked} maskClosable={!locked} closable={!locked} destroyOnClose
      footer={<Space wrap><Button type="primary" disabled={locked||!identifyReady} loading={mutation.saving} aria-label="Confirm identification" onClick={identify}>确认 Confirm</Button><Button disabled={locked} aria-label="Cancel identification" onClick={()=>setPanel(undefined)}>取消 Cancel</Button></Space>}>
      {panel==='identify'&&selected&&data&&<div className="pc-series-form">{mutation.notice}
            <p>拆开确认是哪一款后，把盒数记到那一款名下，位置不变。整端不动。</p>
            <fieldset className="pc-series-identify-fields" disabled={locked}>
              <label>哪个盲盒 Boxes<select aria-label="Source boxes" value={sourceId||''} onChange={event=>{setSourceId(Number(event.target.value)||undefined);setOpenSetId(undefined)}}><option value="">选盲盒</option>{selected.products.filter(product=>product.stock_form==='random_box'&&product.identity_status==='verified').map(product=><option key={product.id} value={product.id}>{product.name}</option>)}</select></label>
              <label>是哪一款 Design<select aria-label="Named design" value={designId||''} onChange={event=>setDesignId(Number(event.target.value)||undefined)}><option value="">选确认款</option>{selected.products.filter(product=>product.stock_form==='confirmed_design'&&product.identity_status==='verified').map(product=><option key={product.id} value={product.id}>{product.design_name||product.name}</option>)}</select></label>
              <label>在哪里 Place<select aria-label="Location" value={locationId||''} onChange={event=>{setLocationId(Number(event.target.value)||undefined);setOpenSetId(undefined)}}><option value="">Choose a reviewed location</option>{data.locations.map(item=><option key={item.id} value={item.id} disabled={!item.opening_verified}>{item.name}{item.opening_verified?'':' · Opening unreviewed'}</option>)}</select></label>
              <label>从哪拆的 From<select aria-label="Box source" value={openSetId||''} disabled={!source||!location} onChange={event=>setOpenSetId(Number(event.target.value)||undefined)}><option value="">散盒 Loose boxes</option>{openSets.map(item=><option key={item.id} value={item.id}>Opened set #{item.id} · {units(item.remaining_qty,'box')} remaining · {item.purpose.replaceAll('_',' ')}</option>)}</select></label>
              <label>几盒 Boxes<input aria-label="Identification quantity" type="number" min="1" step="1" value={quantity} onChange={event=>setQuantity(Number(event.target.value))}/></label>
              <label>备注 Note<input aria-label="Identification reason" value={reason} onChange={event=>setReason(event.target.value)} maxLength={1000}/></label>
            </fieldset>
            <p className="pc-series-effect">−{quantity} {quantity===1?'box':'boxes'} → +{quantity} {design?.design_name||design?.name||'named design'} {quantity===1?'piece':'pieces'}</p>
            {sourceBalance?.quantity!=null&&<p>{units(availableSource,'box')} available from {selectedSet?`opened set #${selectedSet.id}`:'loose stock'} at {location?.name} before identification.</p>}
            {!mutation.pending&&/opened set|protected units/i.test(mutation.error)&&<Alert type="warning" showIcon message="This stock needs its retained opened-set record." description="Choose the correct opened set in Box source above. If it is missing, refresh inventory before continuing. The rejected identification did not change stock."/>}
      </div>}
    </Drawer>
    {stockAction&&actionProduct&&data&&canWork&&<SeriesStockAction kind={stockAction.kind} product={actionProduct} data={data} onClose={()=>setStockAction(undefined)} onSaved={()=>{setStockAction(undefined);setSaved('stock');reload(true)}}/>}
    {historyOpen&&selected&&<SeriesHistory series={selected} storeCode={storeCode} onClose={()=>setHistoryOpen(false)}/>}
    <Drawer rootClassName="pc-inventory-drawer" title="Stock details" width="min(100%, 480px)" open={!!detail} onClose={()=>setDetailId(undefined)} destroyOnClose>
      {detail&&data&&<div className="pc-series-stock-details"><InventoryPhoto key={detail.image_filename} filename={detail.image_filename} url={detail.image_url} name={detail.design_name||detail.name} large/><h2>{detail.design_name||detail.name}</h2><p>{detail.name_cn_en&&detail.name_cn_en!==(detail.design_name||detail.name)&&<>{detail.name_cn_en} · </>}{detail.sku} · {detail.identity_status==='verified'?'Reviewed identity':'Identity needs review'}</p>
        {canWork&&!locked&&(data.mode!=='authoritative'?(detail.stock_form!==null||isBox(detail))&&<Space wrap><Link className="pc-btn" aria-label={`盘点 Count ${detailName}`} to={`/count?product=${detail.id}`}>盘点 Count</Link></Space>
          :detail.identity_status==='verified'&&<Space wrap>{detail.stock_unit&&<><Link className="pc-btn" aria-label={`Move ${detailName}`} to={`/move?product=${detail.id}`}>移货 Move stock</Link><Link className="pc-btn" aria-label={`盘点 Count ${detailName}`} to={`/count?product=${detail.id}`}>盘点 Count</Link></>}
            {detail.stock_form==='sealed_set'&&<Button type="primary" onClick={()=>openStockAction('open_set',detail.id)}>拆整端 Open sealed set</Button>}</Space>)}
        {manager&&<ProductCountMarks key={detail.id} storeCode={storeCode} productId={detail.id} productName={detailName||detail.sku} sealedSet={detail.stock_form==='sealed_set'}/>}
        {data.locations.map(location=><section key={location.id}><h3>{location.store_code} · {location.name}</h3>{!location.opening_verified&&<p className="pc-series-warning">Opening count needs review</p>}<dl>{detail.balances.filter(balance=>balance.location_id===location.id).map(balance=><div key={balance.disposition}><dt>{dispositionName(balance.disposition)}:</dt> <dd>{balance.quantity===null?'Unknown':units(balance.quantity,detail.stock_unit)}</dd></div>)}</dl></section>)}
      </div>}
    </Drawer>
  </main>
}

type SeriesLocation = SeriesInventoryResult['locations'][number]
// Display and the claw machine are secondary in day-to-day work: hidden until asked for, except where they hold stock.
// Confirmed designs don't go into the claw machine, so it never shows for them unless stock is actually there.
const SIDE_LOCATIONS = ['display','claw']
function visibleLocations(locations:SeriesLocation[], products:SeriesProduct[], showSide:boolean, designs:boolean) {
  return locations.filter(location=>{
    if (!SIDE_LOCATIONS.includes(location.code)) return true
    if (products.some(product=>(saleable(product,location.id)?.quantity||0)>0)) return true
    return showSide && !(designs && location.code==='claw')
  })
}

// Saleable stock across every location; known only when each location has a count.
function stockOf(product:SeriesProduct) {
  const balances=product.balances.filter(balance=>balance.disposition==='saleable')
  return {known:balances.length>0&&balances.every(balance=>balance.quantity!==null), total:balances.reduce((sum,balance)=>sum+(balance.quantity||0),0)}
}
const exceptionsOf = (product:SeriesProduct) => product.balances.filter(balance=>balance.disposition!=='saleable'&&balance.quantity!==null&&balance.quantity>0)
// "2 of 11 in stock" once every product in the group has a known count.
function inStockSummary(products:readonly SeriesProduct[]) {
  if(products.length<2||!products.every(product=>stockOf(product).known))return undefined
  return `${products.filter(product=>stockOf(product).total>0).length} of ${products.length} in stock`
}
const BACK = ['upstairs','warehouse']
type ListOrder = 'newest'|'oldest'|'name'
type ListEntry = {key:string;name:string;added:number;series?:InventorySeries;product?:SeriesProduct}
// The local date a product was added ("10-31", with the year when it isn't this year); nothing before times were recorded.
function addedDate(text:string|null|undefined) {
  if(!text)return undefined
  const date=new Date(text.replace(' ','T')+'Z')
  if(Number.isNaN(date.getTime()))return undefined
  const day=`${date.getMonth()+1}-${date.getDate()}`
  return date.getFullYear()===new Date().getFullYear()?day:`${date.getFullYear()}-${day}`
}
// A blind box's sealed set: the plain box's variation, or the set in the box's own series.
function sealedSetFor(product:SeriesProduct, siblings:readonly SeriesProduct[]=[]) {
  if(product.stock_form!=='random_box')return undefined
  return product.variations?.find(item=>item.stock_form==='sealed_set') ?? siblings.find(item=>item.stock_form==='sealed_set')
}
// Floor and back stock on a list row; a blind box adds its whole sets upstairs. Words only when something needs doing.
function ListStock({head,sealedSet,locations,states}:{head?:SeriesProduct;sealedSet?:SeriesProduct;locations:SeriesLocation[];states:Set<string>}) {
  const sum = (product:SeriesProduct|undefined, codes:string[]) => {
    let total=0
    for(const location of locations.filter(item=>codes.includes(item.code))){const value=saleable(product,location.id)?.quantity;if(value==null)return null;total+=value}
    return total
  }
  if(!head)return null
  const floor=sum(head,['floor']), back=sum(head,BACK), sets=sealedSet?sum(sealedSet,BACK):0
  if(head.identity_status!=='verified'||floor==null||back==null||sets==null)
    return <span className="pc-series-list-stock pc-series-list-quiet">{head.stock_form?'Not counted':'No stock type'}</span>
  const backName=locations.some(item=>item.code==='upstairs')||!locations.some(item=>item.code==='warehouse')?'楼上':'仓库'
  return <span className="pc-series-list-stock">
    {states.has('replenish')&&<span className="pc-series-flag"><i className="pc-dot pc-dot-warn" aria-hidden="true"/>楼面空 Floor empty</span>}
    {states.has('condition')&&<span className="pc-series-flag pc-series-flag-out"><i className="pc-dot pc-dot-out" aria-hidden="true"/>暂扣 · 损坏 Held</span>}
    <span className={floor?undefined:'pc-series-nil'}>楼面 <b>{floor}</b></span>
    <span className={'pc-series-list-back'+(back||sets?'':' pc-series-nil')}>{backName} {(back>0||!sets)&&<b>{back}</b>}{back>0&&sets>0&&' · '}{sets>0&&<><b>{sets}</b> 端</>}</span>
  </span>
}
// The 商品 list. A store's whole list is long (hundreds of rows), so past WINDOW_FROM rows only the blocks near the
// screen are drawn (WindowedRows, as in 产品): each block is its own <ul> inside the one bordered box, in the same
// order. A short list (a search, a small store) stays the single <ul> it always was. A row keeps nothing of its own
// (it is a link to the series), so a block that scrolls away and back comes back the same.
const WINDOW_FROM = 60
const ProductList = memo(function ProductList({entries,locations,live,phone}:{entries:ListEntry[];locations:SeriesLocation[];live:boolean;phone:boolean}) {
  const rows = (items:ListEntry[]) => items.map(entry=>{
    const series=entry.series, products=series ? series.products : [entry.product!,...(entry.product!.variations??[])]
    const head=series ? series.products.find(product=>product.id===series.product_id) : entry.product!
    const states=new Set(products.flatMap(product=>inventoryAttention(product,locations,sealedSetFor(product,products))))
    const designs=products.filter(product=>product.stock_form==='confirmed_design')
    const stocked=designs.every(product=>stockOf(product).known)?designs.filter(product=>stockOf(product).total>0).length:undefined
    const added=addedDate(head?.created_at)
    const sub=[series?`${products.length} products`:entry.product!.sku,designs.length&&(stocked===undefined?`${designs.length} designs`:`${stocked} of ${designs.length} designs in stock`),added&&`添加 ${added}`].filter(Boolean).join(' · ')
    return <li key={entry.key}><Link to={series?`/stock?series_id=${series.id}`:`/stock?product_id=${entry.product!.id}`}>
      <span className="pc-series-list-name">{entry.name}<span>{sub}</span></span>
      {live&&<ListStock head={head} sealedSet={head&&sealedSetFor(head,products)} locations={locations} states={states}/>}
      <ArrowRightOutlined aria-hidden />
    </Link></li>
  })
  if(entries.length<=WINDOW_FROM)return <ul className="pc-series-list">{rows(entries)}</ul>
  // The height is a first guess (name and its line, plus the stock line a phone puts underneath); the first block's
  // real height replaces it.
  return <div className="pc-series-list"><WindowedRows items={entries} rowHeight={phone&&live?100:70} renderBlock={items=><ul className="pc-series-list-block">{rows(items)}</ul>}/></div>
})
const locationClass = (location:SeriesLocation) => 'pc-series-location'+(['upstairs','warehouse'].includes(location.code)?' pc-kraft-cell':'')

// Clearer stock (owner, 2026-11-01): what is in stock comes first with a total per location, zeros stay quiet,
// and designs known to be out of stock fold into one line. Acting on one design is in its stock details.
function StockTable({products,data,fold,onDetail,label,locations}:{products:SeriesProduct[];data:SeriesInventoryResult;fold:boolean;onDetail:(id:number)=>void;label:string;locations:SeriesLocation[]}) {
  const [showOut,setShowOut] = useState(false)
  const multipleStores = new Set(data.locations.map(item=>item.store_code)).size>1
  if(!products.length)return <p className="pc-series-empty">没有符合的产品。选「全部」或清空搜索试试。</p>
  const nameOf = (product:SeriesProduct) => product.design_name||product.name
  const placeName = (location:SeriesLocation) => `${multipleStores?`${location.store_code} · `:''}${location.name}`
  const out = (product:SeriesProduct) => {const stock=stockOf(product);return fold&&stock.known&&stock.total===0&&product.identity_status==='verified'&&!exceptionsOf(product).length}
  const stocked = products.filter(product=>!out(product)).sort((a,b)=>Number(stockOf(b).total>0)-Number(stockOf(a).total>0))
  const folded = products.filter(out)
  const unit = products[0].stock_unit
  const totals = products.length>1&&products.every(product=>product.stock_unit===unit&&stockOf(product).known)
    ? new Map(locations.map(location=>[location.id,products.reduce((sum,product)=>sum+(saleable(product,location.id)?.quantity||0),0)])) : undefined
  const quantity = (value:number|null|undefined) => value==null?<span className="pc-series-unknown">Unknown</span>:<span className={value?'pc-series-qty':'pc-series-nil'}>{value}</span>
  const row = (product:SeriesProduct, folded=false) => {
    const {known,total}=stockOf(product)
    const name=nameOf(product)
    const exceptions=exceptionsOf(product)
    return <tr className={'pc-series-product'+(folded?' pc-series-out':'')} key={product.id}>
      <th scope="row" className="pc-series-product-name"><button type="button" aria-label={`Stock details for ${name}`} onClick={()=>onDetail(product.id)}><InventoryPhoto key={product.image_filename} filename={product.image_filename} url={product.image_url} name={name}/><span>{name}</span></button>
        <div className="pc-series-mobile-locations">{locations.map(location=><span key={location.id}>{placeName(location)} <b>{saleable(product,location.id)?.quantity??'Unknown'}</b></span>)}</div>
        {product.identity_status!=='verified'&&<span className="pc-series-warning">Identity needs review</span>}
        {exceptions.length>0&&<span className="pc-series-exceptions">{exceptions.map(balance=>{const location=data.locations.find(item=>item.id===balance.location_id);return <span key={`${balance.location_id}|${balance.disposition}`}>{dispositionName(balance.disposition)}: {units(balance.quantity!,product.stock_unit)} · {location&&placeName(location)}</span>})}</span>}
      </th>
      {locations.map(location=><td key={location.id} className={locationClass(location)}>{quantity(saleable(product,location.id)?.quantity)}</td>)}
      <td className={`pc-series-available ${known&&total===0?'pc-series-zero':''}`}><strong>{known?units(total,product.stock_unit):'Unknown'}</strong>{known&&total===0&&<span>Out of stock</span>}{!known&&<span>Not yet verified</span>}</td>
    </tr>
  }
  return <div className="pc-series-table-wrap"><table className="pc-series-table" aria-label={label}>
    <thead><tr><th scope="col">Design / product</th>{locations.map(location=><th scope="col" key={location.id} className={locationClass(location)}>{multipleStores&&<span>{location.store_code} · </span>}{location.name}</th>)}<th scope="col" className="pc-series-available">Available</th></tr></thead>
    <tbody>
      {totals&&<tr className="pc-series-total">
        <th scope="row" className="pc-series-product-name">合计 Total<div className="pc-series-mobile-locations">{locations.map(location=><span key={location.id}>{placeName(location)} <b>{totals.get(location.id)}</b></span>)}</div></th>
        {locations.map(location=><td key={location.id} className={locationClass(location)}>{quantity(totals.get(location.id))}</td>)}
        <td className="pc-series-available"><strong>{units([...totals.values()].reduce((sum,value)=>sum+value,0),unit)}</strong></td>
      </tr>}
      {stocked.map(product=>row(product))}
      {folded.length>0&&<tr className="pc-series-folded"><td colSpan={locations.length+2}>
        <button type="button" aria-expanded={showOut} onClick={()=>setShowOut(value=>!value)}>
          {showOut?<DownOutlined aria-hidden/>:<RightOutlined aria-hidden/>}
          <span><span className="pc-series-folded-count">{folded.length} out of stock</span>{!showOut&&<span className="pc-series-folded-names"> · {folded.map(nameOf).join(', ')}</span>}</span>
        </button>
      </td></tr>}
      {showOut&&folded.map(product=>row(product,true))}
    </tbody>
  </table></div>
}
