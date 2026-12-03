import { Alert, AutoComplete, Button, Drawer, Skeleton } from 'antd'
import { useEffect, useRef, useState } from 'react'
import { useAuth0 } from '@auth0/auth0-react'
import { Link, useSearchParams } from 'react-router-dom'
import dayjs from 'dayjs'
import client from '../../api/client'
import { getHistoricalMatches, type HistoricalMatch, type HistoricalMatches, type HistoryCandidate, type ProductReference } from '../../api/storeInsights'
import { useRole } from '../../auth/useRole'
import { useAppStore } from '../../store'
import { productLabel } from '../../lib/productLabel'
import { torontoDate } from '../Dashboard/todayPresentation'
import useCheckoutMutation from './useCheckoutMutation'
import './namePicks.css'
import './historicalMatchReview.css'

const failure=(cause:unknown)=>(cause as {_serverMessage?:string})?._serverMessage||'没读到旧名称 Unable to load past names.'
const snapshotPrice=(price:number|null)=>price==null?'没记 Not recorded':`CA$${price.toFixed(2)}`
// What the name check says about a saved row; the server's English label stays as the tag's title.
const STATUS:Record<string,{zh:string;tone:'warn'|'ok'|'quiet'}>={
  unmatched:{zh:'没匹配',tone:'quiet'},ambiguous:{zh:'多个可能',tone:'warn'},review:{zh:'看建议',tone:'warn'},
  matched_current:{zh:'对得上',tone:'ok'},suggested_change:{zh:'建议换',tone:'warn'},
}

// 核对旧名称 Past names: re-point a saved 日报 row to the right product. A tab of 名称 Names (popcore-work#211), which
// draws the header; the dates, page and search stay in the address.
export default function HistoricalMatchReview() {
  const store=useAppStore(state=>state.selectedStore),{user}=useAuth0(),role=useRole()
  if(!store)return <Alert type="info" message="先选门店 Choose a store to review past names."/>
  return <ReviewScope key={`${store.code}|${user?.sub}|${role}`} storeCode={store.code}/>
}
function ReviewScope({storeCode}:{storeCode:string}) {
  const [params,setParams]=useSearchParams()
  const to=params.get('to')||torontoDate(),from=params.get('from')||dayjs(to).subtract(29,'day').format('YYYY-MM-DD')
  const requestedPage=Number(params.get('page')||1),page=Number.isSafeInteger(requestedPage)&&requestedPage>0?requestedPage:1,query=params.get('q')||''
  const [search,setSearch]=useState(query),[result,setResult]=useState<HistoricalMatches>(),[error,setError]=useState(''),[retry,setRetry]=useState(0)
  const [selected,setSelected]=useState<HistoricalMatch>(),[saved,setSaved]=useState(false)
  useEffect(()=>setSearch(query),[query])
  const rangeError=from>to?'开始日期不能晚于结束日期 From must be on or before To.':''
  useEffect(()=>{
    setResult(undefined);setError('');setSelected(undefined)
    if(rangeError)return
    const controller=new AbortController()
    getHistoricalMatches({store_code:storeCode,date_from:from,date_to:to,page,page_size:25,q:query},controller.signal)
      .then(data=>{if(!controller.signal.aborted)setResult(data)})
      .catch(cause=>{if(!controller.signal.aborted)setError(failure(cause))})
    return()=>controller.abort()
  },[storeCode,from,to,page,query,retry,rangeError])
  const update=(changes:Record<string,string>)=>{const next=new URLSearchParams(params);Object.entries(changes).forEach(([key,value])=>value?next.set(key,value):next.delete(key));setParams(next)}
  return <div className="pc-match-review">
    <form className="pc-match-filters" onSubmit={event=>{event.preventDefault();update({q:search.trim(),page:'1'})}}>
      <label><span>从 <small>From</small></span><input type="date" aria-label="From date" value={from} onChange={event=>update({from:event.target.value,page:'1'})}/></label>
      <label><span>到 <small>To</small></span><input type="date" aria-label="Through date" value={to} onChange={event=>update({to:event.target.value,page:'1'})}/></label>
      <label className="pc-match-search"><span>搜索 <small>Find a name or product</small></span><input type="search" aria-label="Find a name or product" value={search} placeholder="原名、产品或 SKU" onChange={event=>setSearch(event.target.value)}/></label>
      <Button htmlType="submit">搜索 <span className="pc-desk-only">Search</span></Button><Button onClick={()=>setRetry(value=>value+1)}>刷新 <span className="pc-desk-only">Refresh</span></Button>
    </form>
    {storeCode==='ALL'&&<p className="pc-notice">现在看的是所有门店；选一家店才能更正。 All stores are shown: choose one store to save a correction.</p>}
    {saved&&<Alert type="success" showIcon message="已更正，留了记录；库存和数量没变。 Corrected and audited. Stock and quantities were unchanged."/>}
    {rangeError||error?<Alert role="alert" type="error" showIcon message={rangeError||error} action={!rangeError&&<Button onClick={()=>setRetry(value=>value+1)}>重试 Retry</Button>}/>:!result?<div className="pc-panel"><div className="pc-quiet"><Skeleton active paragraph={{rows:4}}/></div></div>
      :<section className="pc-panel" aria-label="Saved report rows">
        <header className="pc-panel-head"><h2><span>已保存的日报行</span> <small>Saved rows · {result.total_rows} · 新的在前 newest first</small></h2></header>
        {!result.items.length?<p className="pc-quiet"><strong>这段时间没有已保存的日报行</strong>No saved rows in this period. <Link to={`/sales?date=${to}`}>打开历史日报 Open daily reports</Link></p>
          :<ul className="pc-match-rows">{result.items.map(row=>{
            const status=STATUS[row.match_status]
            return <li key={row.id} className="pc-row">
              <span className="pc-pick-status" data-tone={row.blocked_reason?'out':status?.tone} title={row.match_label||row.match_status.replaceAll('_',' ')}>
                <i className={`pc-dot pc-dot-${row.blocked_reason?'out':status?.tone??'quiet'}`} aria-hidden="true"/>{row.blocked_reason?'要对账':status?.zh??row.match_label}</span>
              <span className="pc-row-main">
                <strong>{row.raw_name||'没记原名 Original name not recorded'}</strong>
                <small>{row.date} · {row.store} · ×{row.qty_sold} · 记在 <b>{productLabel(row.current_product)}</b> {row.current_product.sku}{row.notes&&<> · {row.notes}</>}
                  {row.blocked_reason&&<em> · 要另外对账 Separate reconciliation required</em>}</small>
              </span>
              <Button aria-label={`Review ${row.raw_name||`row ${row.id}`}`} onClick={()=>{setSelected(row);setSaved(false)}}>核对 <span className="pc-desk-only">Review</span></Button>
            </li>})}</ul>}
        {(page>1||page*result.page_size<result.total_rows)&&<nav className="pc-match-pagination" aria-label="Past names pages"><Button disabled={page<=1} onClick={()=>update({page:String(page-1)})}>上一页 <span className="pc-desk-only">Previous</span></Button><span>第 {page} 页</span><Button disabled={page*result.page_size>=result.total_rows} onClick={()=>update({page:String(page+1)})}>下一页 <span className="pc-desk-only">Next</span></Button></nav>}
      </section>}
    {selected&&<ReviewRow key={selected.id} row={selected} canSave={storeCode!=='ALL'} onClose={()=>setSelected(undefined)} onSaved={()=>{setSelected(undefined);setSaved(true);setRetry(value=>value+1)}}/>}
  </div>
}
function ReviewRow({row,canSave,onClose,onSaved}:{row:HistoricalMatch;canSave:boolean;onClose:()=>void;onSaved:()=>void}) {
  const [candidates,setCandidates]=useState(row.candidates),[choice,setChoice]=useState<HistoryCandidate>(),[reason,setReason]=useState(''),[confirmed,setConfirmed]=useState(false)
  const [search,setSearch]=useState(''),[options,setOptions]=useState<Array<{value:string;label:string;product:ProductReference}>>([]),[searchError,setSearchError]=useState(''),[searching,setSearching]=useState(false),[denied,setDenied]=useState(false)
  const controller=useRef<AbortController>(),feedback=useRef<HTMLDivElement>(null)
  const mutation=useCheckoutMutation(onSaved),locked=mutation.pending||mutation.saving
  useEffect(()=>()=>controller.current?.abort(),[])
  useEffect(()=>{if(mutation.error)feedback.current?.focus()},[mutation.error])
  useEffect(()=>{const reject=()=>setDenied(true);window.addEventListener('popcore:checkout-access-denied',reject);return()=>window.removeEventListener('popcore:checkout-access-denied',reject)},[])
  useEffect(()=>{window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:locked}));return()=>{window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:false}))}},[locked])
  async function searchProducts(value:string) {
    setSearch(value);setChoice(undefined);setConfirmed(false);setOptions([]);setSearchError('');controller.current?.abort()
    if(!value.trim()){setSearching(false);return}
    const request=new AbortController();controller.current=request;setSearching(true)
    try {const response=await client.get<ProductReference[]>('/products/search',{params:{q:value,limit:8},signal:request.signal});if(!request.signal.aborted)setOptions(response.data.map(product=>({value:String(product.id),label:`${productLabel(product)} · ${product.sku}`,product})))}
    catch(cause){if(!request.signal.aborted)setSearchError(failure(cause))}
    finally{if(!request.signal.aborted)setSearching(false)}
  }
  async function chooseSearch(value:string) {
    controller.current?.abort();const request=new AbortController();controller.current=request;setChoice(undefined);setConfirmed(false);setSearching(true);setSearchError('');setOptions([])
    try {
      const data=await getHistoricalMatches({store_code:row.store,record_id:row.id,target_product_id:Number(value),date_from:row.date,date_to:row.date},request.signal)
      if(request.signal.aborted)return
      const current=data.items.find(item=>item.id===row.id),target=current?.candidates.find(product=>product.id===Number(value))
      if(current?.row_token!==row.row_token){setSearchError('这一行刚被改过：关掉再刷新。 This saved row changed. Close this review and refresh.');return}
      if(!target){setSearchError('这个产品不能选：换一个，或刷新。 This product is unavailable for review. Choose another or refresh.');return}
      setCandidates(items=>[target,...items.filter(product=>product.id!==target.id)]);setChoice(target);setConfirmed(false);setSearch(productLabel(target))
    }catch(cause){if(!request.signal.aborted)setSearchError(failure(cause))}finally{if(!request.signal.aborted)setSearching(false)}
  }
  const ready=canSave&&!row.blocked_reason&&!denied&&!locked&&!searching&&choice&&choice.id!==row.current_product.id&&reason.trim()&&confirmed
  function save(){if(!ready||!choice)return;void mutation.run(`/sales/record/${row.id}/remap`,{store_code:row.store,product_id:choice.id,row_token:row.row_token,target_identity_token:choice.target_identity_token,reason:reason.trim()})}
  return <Drawer rootClassName="pc-inventory-drawer pc-match-drawer" title="核对这一行 Review this row" width="min(100%, 680px)" open onClose={()=>{if(!locked)onClose()}} keyboard={!locked} maskClosable={!locked} closable={!locked}
    footer={<div className="pc-match-footer"><Button type="primary" aria-label="Save product correction" disabled={!ready} loading={mutation.saving} onClick={save}>保存更正 Save correction</Button><Button disabled={locked} onClick={onClose}>取消 Cancel</Button></div>}>
    <div ref={feedback} tabIndex={-1}>{mutation.notice}</div>
    <div className="pc-match-source"><p>{row.date} · {row.store}</p><h2>{row.raw_name||'没记原名 Original name not recorded'}</h2>{row.notes&&<p>{row.notes}</p>}<dl><dt>现在记在 <small>Currently linked</small></dt><dd>{productLabel(row.current_product)} · {row.current_product.sku}</dd><dt>日报数量 <small>Reported quantities</small></dt><dd>卡机 POS {row.qty_pos} · 随手记 Non-POS {row.qty_cash} · 娃娃机 Claw {row.qty_claw} · Display {row.qty_display} · 员工 Employee {row.qty_employee}</dd><dt>保存的单价 <small>Saved unit price</small></dt><dd>{snapshotPrice(row.unit_price)}</dd></dl></div>
    {row.last_review&&<p className="pc-match-last-review">上次更正 Last corrected {row.last_review.created_at} · {row.last_review.actor_sub}: {row.last_review.reason}</p>}
    {row.blocked_reason?<Alert type="warning" showIcon message="这一行要另外对账 This record needs separate reconciliation" description={row.blocked_reason}/>:<>
      {!canSave&&<Alert type="info" message="先选一家店再更正 Choose one store before correcting this row."/>}
      {denied&&<Alert type="error" message="没有权限：关掉再刷新门店权限。 Access was denied. Close this review and refresh your store access."/>}
      <fieldset disabled={locked||denied||!canSave}><legend>选对的产品 <small>Choose the exact product</small></legend><p>建议只看名字，没有预选；请核对系列、款式、包装和 SKU。 Suggestions go by name; none is preselected.</p>
        <label className="pc-match-product-search"><span>搜其他产品 <small>Search another product</small></span><AutoComplete aria-label="Search another product" value={search} options={options} onSearch={searchProducts} onSelect={chooseSearch} disabled={locked||denied||!canSave} placeholder="打字搜索 记账名、名称或 SKU"/></label>
        {searching&&<p role="status">正在核对产品… Checking product…</p>}{searchError&&<Alert type="error" message={searchError}/>}
        <div className="pc-match-candidates">{candidates.map(product=><label key={product.id}><input type="radio" name="historical-product" value={product.id} checked={choice?.id===product.id} disabled={product.id===row.current_product.id||searching} onChange={()=>{setChoice(product);setConfirmed(false)}}/><span><strong>{productLabel(product)}</strong><small>{product.sku} · {product.stock_unit||'单位未确认 Unit not reviewed'} · {product.reason}{product.id===row.current_product.id?' · 现在的产品 Current product':''}</small></span></label>)}</div>
        {!candidates.length&&<p>没有建议：按名称或 SKU 搜索。 No suggestions. Search by name or SKU.</p>}
        <label className="pc-match-reason"><span>更正原因 <small>Reason for correction</small></span><textarea aria-label="Reason for correction" value={reason} maxLength={1000} rows={3} onChange={event=>setReason(event.target.value)}/></label>
        <label className="pc-match-confirm"><input type="checkbox" checked={confirmed} onChange={event=>setConfirmed(event.target.checked)}/><span>我核对过原记录：这一整行（所有渠道）都是选中的产品。 I checked the original record: this whole saved row, every channel, belongs to the selected product.</span></label>
      </fieldset>
    </>}
    <p className="pc-match-limit">库存、收款和数量不变；更正会留记录，不会新增名称对应。 Stock, payments and quantities stay as saved. The correction is audited and adds no name mapping.</p>
  </Drawer>
}
