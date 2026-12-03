import { useEffect, useState, type ReactNode } from 'react'
import { Alert, Button, Input, Spin, Tag } from 'antd'
import { Link } from 'react-router-dom'
import client from '../../api/client'
import RoleGuard from '../../components/RoleGuard'
import { saveAlias, deleteAlias } from '../../api/matcher'
import DesignEditor from './DesignEditor'
import RemoveDesigns from './RemoveDesigns'
import SubItemAdd from './SubItemAdd'
import { useInventoryVisible } from '../../auth/useInventoryVisible'
import InventoryPhoto from '../Stock/InventoryPhoto'
import type { StockFigureValue } from '../../lib/inventoryView'

export interface ProductDetailData {
  id: number
  sku: string
  name_cn_en: string
  jizhanming: string
  price: number | null
  ip_series: string
  product_type: string
  brand: string
  release_date: string
  edition_size: string
  channel: string
  hidden: string
  style_notes: string
  notes: string
  boxes_per_dan: number | null
  hidden_count: string
  hidden_has_small: number
  hidden_has_large: number
  hidden_prob_small: string
  hidden_prob_large: string
  is_bestseller: number
  aliases?: { id: number; alias: string }[]
  stock_form?: string | null
  stock_unit?: string | null
  design_name?: string | null
  identity_status?: 'unverified' | 'verified'
  // 0 = 不计库存: sold at the counter, never counted (owner, 2026-11-21).
  stock_counted?: number
  barcodes?: { id: number; code: string; code_kind: string; input_unit: string; quantity_per_scan: number }[]
  conversions?: { id: number; target_sku: string; output_per_input: number; version: number }[]
  series_id?: number | null
  parent?: { id: number; sku: string; jizhanming: string | null; name_cn_en: string | null } | null
  sub_items?: { id: number; sku: string; jizhanming: string | null; name_cn_en: string | null
    stock_form: string | null; design_name: string | null; price: number | null
    aliases?: { id: number; alias: string }[] }[]
  // What the 图鉴 Dex holds for this product, read instead of typed again (a design and a set read their box's);
  // null when it is not in the book, and the product's own stored values are shown.
  dex?: { entry_id: number; secrets: number; secret_odds: string | null; release: string | null
    ip: { id: number; kind: 'ip' | 'partner'; name: string } | null } | null
  // Its picture: the uploaded file when there is one, else the Dex picture.
  image_filename?: string | null
  image_url?: string | null
}

/** 不计库存 (owner, 2026-11-21: "we are not going to count their stock. and yes we do sell them"): an accessory such as
 *  娃衣 or 购物袋 that sells at the counter but is never counted. A manager marks it here; an unreviewed product with no
 *  stock form is reviewed as an ordinary piece at the same time. Its sales and the 日报 then move no stock. */
function StockCounted({ product, onSaved }: { product: ProductDetailData; onSaved: () => void }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  const uncounted = product.stock_counted === 0
  const canMark = !uncounted && (product.stock_form === 'ordinary' || (!product.stock_form && product.identity_status !== 'verified'))
  async function save(counted: boolean) {
    setBusy(true); setError('')
    try {
      const review = !counted && !product.stock_form ? { identity_status: 'verified', stock_form: 'ordinary', stock_unit: 'piece' } : {}
      await client.patch(`/products/${product.id}`, { ...review, stock_counted: counted })
      onSaved()
    } catch (cause) {
      setError((cause as { _serverMessage?: string })?._serverMessage || '没存上，请再试。')
    } finally { setBusy(false) }
  }
  if (!uncounted && !canMark) return null
  return <RoleGuard minRole="manager">
    <div className="pc-prod-alias-add pc-prod-counted">
      {uncounted
        ? <Button loading={busy} onClick={() => save(true)}>改回计库存 Count its stock</Button>
        : <Button loading={busy} onClick={() => save(false)}>设为不计库存 Sell without counting</Button>}
      {error && <Alert type="error" showIcon message={error} />}
    </div>
  </RoleGuard>
}

// One product's facts and aliases; the drawer (phone) and the pane beside the table (desktop) share it.
export function useProductDetail(productId: number | null) {
  const [product, setProduct] = useState<ProductDetailData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [aliases, setAliases] = useState<{ id: number; alias: string }[]>([])
  const [aliasInput, setAliasInput] = useState('')
  const [version, setVersion] = useState(0)
  useEffect(() => {
    setError('')
    if (!productId) { setProduct(null); setAliases([]); setLoading(false); return }
    let current = true
    setLoading(true)
    client.get(`/products/${productId}`)
      .then(r => { if (current) { setProduct(r.data); setAliases(r.data.aliases ?? []) } })
      .catch(() => { if (current) setError('Unable to load this product.') })
      .finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [productId, version])
  const reload = () => setVersion(value => value + 1)
  async function addAlias() {
    if (!aliasInput.trim() || !product) return
    try {
      await saveAlias(product.id, aliasInput.trim())
      const r = await client.get(`/products/${product.id}`)
      setAliases(r.data.aliases ?? [])
      setAliasInput('')
    } catch { /* duplicate or empty alias — ignore */ }
  }
  async function removeAlias(aliasId: number) {
    if (!product) return
    await deleteAlias(product.id, aliasId)
    setAliases(prev => prev.filter(a => a.id !== aliasId))
  }
  // Only the open product's facts are shown: never the previous product's (nor its Edit button) while
  // another loads or after its load failed.
  const shown = product?.id === productId ? product : null
  return { product: shown, loading, error, aliases, aliasInput, setAliasInput, addAlias, removeAlias, reload }
}

const forms: Record<string, string> = { sealed_set: '整端', random_box: '盲盒单盒', confirmed_design: '确认款', ordinary: '普通' }

function Fact({ label, value }: { label: ReactNode; value?: ReactNode }) {
  if (value == null || value === '') return null
  return <div><dt>{label}</dt><dd>{value}</dd></div>
}

export function StockFigure({ value }: { value: StockFigureValue }) {
  if (value == null) return <span className="pc-prod-muted">Unknown</span>
  // Without 库存查看 at this store: only whether it is out of stock.
  if (value === 'out') return <span className="pc-prod-stock pc-prod-stock-out"><i className="pc-dot pc-dot-out" aria-hidden="true" />缺货<span className="pc-sr"> Out of stock</span></span>
  if (value === 'in') return <span className="pc-prod-stock"><i className="pc-dot pc-dot-ok" aria-hidden="true" />有货<span className="pc-sr"> In stock</span></span>
  const tone = value === 0 ? 'out' : value <= 3 ? 'warn' : 'ok'
  return <span className={value === 0 ? 'pc-prod-stock pc-prod-stock-out' : 'pc-prod-stock'}><i className={`pc-dot pc-dot-${tone}`} aria-hidden="true" />{value}</span>
}

// A product's sub-items (整端 sealed set, confirmed designs), or the product a sub-item belongs to.
function SubItems({ product, onOpen, onSaved }: { product: ProductDetailData; onOpen?: (id: number) => void; onSaved: () => void }) {
  const inventory = useInventoryVisible()
  const [editing, setEditing] = useState<number | null>(null)
  const open = (id: number, label: ReactNode) => onOpen
    ? <button type="button" className="pc-prod-link" onClick={() => onOpen(id)}>{label}</button> : label
  if (product.parent) return <>
    <h3 className="pc-prod-section">属于 <small>Part of</small></h3>
    <p className="pc-sub-parent">{open(product.parent.id, product.parent.jizhanming || product.parent.name_cn_en || product.parent.sku)} <small>{product.parent.sku}</small></p>
  </>
  const items = product.sub_items ?? []
  const canAddSealedSet = !items.some(item => item.stock_form === 'sealed_set') && (!product.stock_form || product.stock_form === 'random_box')
  return <>
    <h3 className="pc-prod-section">子项 <small>Sealed set &amp; confirmed designs</small></h3>
    {items.length > 0 ? <ul className="pc-sub-list">
      {items.map(item => <li key={item.id} className={editing === item.id ? 'pc-sub-editing' : undefined}>
        <span className="pc-sub-row">
          <span className="pc-sub-kind">{item.stock_form === 'sealed_set' ? '整端' : '确认款'}</span>
          {open(item.id, item.stock_form === 'sealed_set' ? (item.jizhanming || item.sku) : (item.design_name || item.jizhanming || item.sku))}
          {item.stock_form === 'confirmed_design' && item.price != null && <span className="pc-sub-price">${item.price.toFixed(2)}</span>}
          <small>{item.sku}</small>
          {item.stock_form === 'confirmed_design' && editing !== item.id && <RoleGuard minRole="manager">
            <Button size="small" type="text" aria-label={`Edit ${item.design_name ?? item.sku}`}
              onClick={() => setEditing(item.id)}>编辑</Button>
          </RoleGuard>}
        </span>
        {editing === item.id && <DesignEditor design={item} onSaved={onSaved} onClose={() => setEditing(null)} />}
      </li>)}
    </ul> : <p className="pc-sub-empty">None yet. Add them when you count or open boxes.</p>}
    {items.length > 0 && inventory && <p className="pc-sub-stock"><Link to={product.series_id ? `/stock?series_id=${product.series_id}` : `/stock?product_id=${product.id}`}>各位置库存 Stock by location →</Link></p>}
    <RoleGuard minRole="manager"><SubItemAdd key={product.id} productId={product.id} canAddSealedSet={canAddSealedSet}
      boxesPerSet={product.boxes_per_dan} onSaved={onSaved} />
      <RemoveDesigns productId={product.id} designCount={items.filter(item => item.stock_form === 'confirmed_design').length} onDone={onSaved} /></RoleGuard>
  </>
}

export function ProductDetailBody({ detail, stockTotal, onOpen, onChanged }: {
  detail: ReturnType<typeof useProductDetail>; stockTotal: StockFigureValue; onOpen?: (id: number) => void
  onChanged?: () => void
}) {
  const { product, loading, error, aliases, aliasInput, setAliasInput, addAlias, removeAlias, reload } = detail
  const hasSecrets = product && product.hidden_count && product.hidden_count !== '0'
  // From the Dex when it has them; the product's own stored values otherwise, so nothing shown before is gone.
  const dexSecrets = product?.dex?.secrets || 0
  return <Spin spinning={loading}>
    {error && <Alert type="error" showIcon message={error} action={<Button size="small" onClick={reload}>Retry</Button>} />}
    {product && <div className="pc-prod-detail-body">
      {(product.image_filename || product.image_url) && <div className="pc-prod-photo">
        <InventoryPhoto key={product.id} filename={product.image_filename} url={product.image_url}
          name={product.jizhanming || product.name_cn_en || product.sku} large />
      </div>}
      <div className="pc-prod-facts">
        <div><span>价格 Price (CA$)</span><strong>{product.price != null ? `$${product.price.toFixed(2)}` : '—'}</strong></div>
        <div><span>库存 Stock</span><strong>{product.stock_counted === 0 ? '不计' : <StockFigure value={stockTotal} />}</strong></div>
      </div>
      <SubItems product={product} onOpen={onOpen} onSaved={reload} />
      <dl className="pc-prod-dl">
        <Fact label="全名 Full name" value={product.name_cn_en} />
        <Fact label="系列 · 类型" value={[product.ip_series, product.product_type].filter(Boolean).join(' · ')} />
        <Fact label="品牌 Brand" value={product.brand} />
      </dl>
      <h3 className="pc-prod-section">库存身份 <small>Inventory Identity</small></h3>
      <dl className="pc-prod-dl">
        <Fact label="状态" value={product.identity_status === 'verified' ? <>已核对 <span>Verified</span></> : <>未核对 <span>Unverified</span></>} />
        <Fact label="形态 · 单位" value={[product.stock_form ? forms[product.stock_form] || product.stock_form.replaceAll('_', ' ') : '', product.stock_unit ? `Unit: ${product.stock_unit}` : ''].filter(Boolean).join(' · ')} />
        <Fact label="确认款 Design" value={product.design_name} />
        {product.stock_counted === 0 && <Fact label="库存 Stock" value={<>不计库存 <span>Sold, not counted</span></>} />}
        {(product.conversions ?? []).map(c => <Fact key={`c${c.id}`} label="换算" value={`Conversion v${c.version}: 1 ${product.stock_unit} → ${c.output_per_input} boxes (${c.target_sku})`} />)}
        {(product.barcodes ?? []).map(b => <Fact key={`b${b.id}`} label="条码" value={`${b.code} · ${b.code_kind} · ${b.quantity_per_scan} ${b.input_unit}`} />)}
      </dl>
      <StockCounted product={product} onSaved={() => { reload(); onChanged?.() }} />
      <h3 className="pc-prod-section">详情 <small>Details</small></h3>
      <dl className="pc-prod-dl">
        <Fact label="发售日期" value={product.dex?.release || product.release_date} />
        <Fact label="盒/端 Boxes / Dan" value={product.boxes_per_dan} />
        <Fact label="限量 Edition" value={product.edition_size} />
        <Fact label="渠道 Channel" value={product.channel} />
        <Fact label="款式备注" value={product.style_notes} />
        {dexSecrets > 0 && <Fact label={`隐藏款 Secrets (${dexSecrets})`} value={<>
          {product.dex?.secret_odds ? `概率 ${product.dex.secret_odds} ` : ''}<span>图鉴 Dex</span>
          {product.hidden && <div>{product.hidden}</div>}
        </>} />}
        {!dexSecrets && hasSecrets && <Fact label={`隐藏款 Secrets (${product.hidden_count})`} value={<>
          {product.hidden_has_small ? <span className="pc-prod-secret">小隐藏{product.hidden_prob_small ? ` (${product.hidden_prob_small})` : ''}</span> : null}{' '}
          {product.hidden_has_large ? <span className="pc-prod-secret">大隐藏{product.hidden_prob_large ? ` (${product.hidden_prob_large})` : ''}</span> : null}
          {product.hidden && <div>{product.hidden}</div>}
        </>} />}
        <Fact label="备注 Notes" value={product.notes} />
      </dl>
      <h3 className="pc-prod-section">别名 <small>Also Known As</small></h3>
      <div className="pc-prod-aliases">
        {aliases.map(a => <RoleGuard key={a.id} minRole="manager" fallback={<Tag>{a.alias}</Tag>}>
          <Tag closable onClose={() => removeAlias(a.id)}>{a.alias}</Tag>
        </RoleGuard>)}
        {aliases.length === 0 && <span className="pc-prod-muted">None</span>}
      </div>
      <RoleGuard minRole="manager">
        <div className="pc-prod-alias-add">
          <Input aria-label="Add alias" placeholder="加别名 Add alias..." value={aliasInput} onChange={e => setAliasInput(e.target.value)} onPressEnter={addAlias} />
          <Button onClick={addAlias}>添加</Button>
        </div>
      </RoleGuard>
    </div>}
  </Spin>
}

// Desktop: the detail beside the catalog table (Figma Products · Catalog).
export function ProductDetailPane({ productId, stockTotal, onClose, onEdit, onOpen, onChanged }: {
  productId: number; stockTotal: StockFigureValue; onClose: () => void
  onEdit: (p: ProductDetailData) => void; onOpen?: (id: number) => void
  onChanged?: () => void
}) {
  const detail = useProductDetail(productId)
  const product = detail.product
  return <aside className="pc-prod-detail" aria-label="Product detail">
    <header className="pc-prod-detail-head">
      <span><strong>{product ? product.jizhanming || product.name_cn_en || '—' : 'Product Detail'}</strong>{product && <small>{product.sku}</small>}</span>
      {product && <RoleGuard minRole="manager"><Button type="primary" onClick={() => onEdit(product)}>编辑 Edit</Button></RoleGuard>}
      <Button type="text" aria-label="Close product detail" onClick={onClose}>×</Button>
    </header>
    <ProductDetailBody detail={detail} stockTotal={stockTotal} onOpen={onOpen} onChanged={onChanged} />
  </aside>
}
