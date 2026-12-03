import { useState, useEffect, useCallback, useRef } from 'react'
import { Table, Button, Popconfirm, AutoComplete, Input, Alert } from 'antd'
import { DeleteOutlined } from '@ant-design/icons'
import { ChevronDown } from 'lucide-react'
import client from '../../api/client'
import RoleGuard from '../../components/RoleGuard'
import { Panel } from '../../components/pc/Panel'
import { useIsPhone } from '../../components/pc/useIsPhone'
import { productLabel } from '../../lib/productLabel'
import './names.css'

interface AliasRow {
  id:number; alias:string; created_by:string|null; product_id:number; jizhanming:string; sku:string
  series_name?:string; design_name?:string; stock_form?:string
}
interface ProductOption {value:string;label:string;product:{id:number}}

// 名称对应 Name mappings: a name staff write in a 日报 and the one product it means, at every store (the same list a
// product's own 别名 edits). A tab of 名称 Names (popcore-work#211).
export default function AliasManager() {
  const [aliases,setAliases] = useState<AliasRow[]>([])
  const [loading,setLoading] = useState(false)
  const [loadError,setLoadError] = useState('')
  const [error,setError] = useState('')
  const [aliasInput,setAliasInput] = useState('')
  const [productOpts,setProductOpts] = useState<ProductOption[]>([])
  const [selectedPid,setSelectedPid] = useState<number|null>(null)
  const [productSearch,setProductSearch] = useState('')
  const [saving,setSaving] = useState(false)
  const [denied,setDenied] = useState(false)
  // A phone opens on the list: the add form is one line until it is tapped. A desktop shows it open.
  const [adding,setAdding] = useState(!useIsPhone())
  const mounted = useRef(true), searchRequest = useRef(0), loadRequest = useRef(0), savingRef = useRef(false)

  const load = useCallback(async () => {
    const request = ++loadRequest.current
    setLoading(true); setLoadError('')
    try {
      const response = await client.get('/products/aliases')
      if (mounted.current && request === loadRequest.current) setAliases(response.data)
    } catch (cause:any) {
      if (mounted.current && request === loadRequest.current) setLoadError(cause?._serverMessage || '没读到名称对应 Unable to load the name mappings.')
    } finally { if (mounted.current && request === loadRequest.current) setLoading(false) }
  }, [])

  useEffect(() => {
    mounted.current = true; load()
    return () => { mounted.current = false; searchRequest.current += 1; loadRequest.current += 1; window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:false})) }
  }, [load])

  async function searchProducts(query:string) {
    setProductSearch(query); setSelectedPid(null); setProductOpts([])
    const request = ++searchRequest.current
    if (!query.trim()) return
    try {
      const response = await client.get('/products/search',{params:{q:query,limit:10}})
      if (mounted.current && request === searchRequest.current) setProductOpts(response.data.map((product:any) => ({value:String(product.id),label:`${productLabel(product)} (${product.sku})`,product})))
    } catch { if (mounted.current && request === searchRequest.current) setError('没搜到产品，再试一次 Unable to search products. Try again.') }
  }

  async function mutate(action:()=>Promise<unknown>,afterSave?:()=>void) {
    if (savingRef.current || denied) return
    savingRef.current = true; setSaving(true); setError('')
    window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:true}))
    try { await action(); if (mounted.current) { afterSave?.(); load() } }
    catch (cause:any) { if (mounted.current) { setError(cause?._serverMessage || '没保存，填的内容还在 That did not save. Your entries are still here.'); if (cause?.response?.status===403) setDenied(true) } }
    finally { if (mounted.current) { savingRef.current=false;setSaving(false);window.dispatchEvent(new CustomEvent('popcore:checkout-busy',{detail:false})) } }
  }

  async function handleAdd() {
    const alias=aliasInput.trim(), productId=selectedPid
    if (!alias || !productId) return
    await mutate(() => client.post('/products/aliases',{product_id:productId,alias}),() => {
      setAliasInput('');setProductSearch('');setSelectedPid(null);setProductOpts([]);searchRequest.current+=1
    })
  }

  const columns = [
    {title:<>日报里写的 <small>Name as written</small></>,dataIndex:'alias',render:(value:string,row:AliasRow)=><span className="pc-alias-cell"><strong>{value}</strong><small>{row.created_by==='system_seed'?'预设 Preset':'员工保存 Staff saved'}</small></span>},
    {title:<>产品 <small>Product</small></>,key:'product',render:(_:unknown,row:AliasRow)=><span className="pc-alias-cell"><span>{productLabel({...row,id:row.product_id})}</span><small>{row.sku}</small></span>},
    {title:'',key:'delete',width:52,render:(_:unknown,row:AliasRow)=><Popconfirm title={`删除 Delete “${row.alias}”?`} description="下次粘贴会重新匹配这个名字。 The next paste matches this name as new."
      okText="删除 Delete" okButtonProps={{danger:true}} cancelText="取消 Cancel" onConfirm={()=>mutate(()=>client.delete(`/products/${row.product_id}/aliases/${row.id}`))}><Button aria-label={`Delete mapping for ${row.alias}`} disabled={saving||denied} type="text" icon={<DeleteOutlined/>}/></Popconfirm>},
  ]

  return <RoleGuard minRole="manager"><div className="pc-alias">
    {(error||loadError)&&<Alert role="alert" type="error" showIcon message={error||loadError} action={loadError?<Button onClick={load} disabled={saving}>重试 Retry</Button>:undefined}/>}
    <details className="pc-panel pc-alias-add" open={adding} onToggle={event=>setAdding(event.currentTarget.open)}>
      <summary className="pc-panel-head"><h2><span>加一个名称对应</span> <small>所有门店 · Add a name mapping</small></h2><ChevronDown aria-hidden="true" size={16}/></summary>
      <div className="pc-alias-add-body">
        <label><span>日报里写的 <small>Name as written</small></span><Input aria-label="Name as written" value={aliasInput} disabled={saving||denied} onChange={event=>setAliasInput(event.target.value)} placeholder="smiski hipper" onPressEnter={handleAdd}/></label>
        <label><span>产品 <small>Product</small></span><AutoComplete aria-label="Product for the name" value={productSearch} disabled={saving||denied} options={productOpts} onSearch={searchProducts} placeholder="打字搜索 记账名、名称或 SKU" onSelect={(_:string,option:any)=>{searchRequest.current+=1;setSelectedPid(option.product.id);setProductSearch(option.label);setProductOpts([])}}/></label>
        <Button type="primary" aria-label="Save name mapping" loading={saving} disabled={saving||denied||!aliasInput.trim()||!selectedPid} onClick={handleAdd}>保存 Save</Button>
      </div>
    </details>
    <Panel zh="名称对应" en={`Name mappings · ${aliases.length}`} label="Name mappings">
      <Table rowKey="id" size="small" loading={loading} dataSource={aliases} columns={columns} locale={{emptyText:'还没有名称对应 No name mappings yet'}}
        pagination={{pageSize:20,showSizeChanger:false,hideOnSinglePage:true,showTotal:total=>`共 ${total} 条`}}/>
    </Panel>
  </div></RoleGuard>
}
