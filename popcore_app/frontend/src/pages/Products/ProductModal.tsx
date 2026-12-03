import { useEffect, useRef, useState } from 'react'
import { Modal, Form, Input, InputNumber, Select, Divider, Radio, message } from 'antd'
import { useIsMobile } from '../../hooks/useIsMobile'
import client from '../../api/client'
import { newRequestKey } from '../../api/salesDocuments'
import { useAppStore } from '../../store'
import {
  Select as ShadcnSelect,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

/** Bridges antd Form.Item (onChange) ↔ shadcn Select (onValueChange). */
function SeriesSelect({
  value,
  onChange,
  options,
}: {
  value?: string
  onChange?: (v: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <ShadcnSelect
      value={value || '__none__'}
      onValueChange={v => onChange?.(v === '__none__' ? '' : v)}
    >
      <SelectTrigger className="w-full">
        <SelectValue placeholder="选一个，或留空 Choose or leave blank" />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="__none__">—</SelectItem>
        {options.map(o => (
          <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
        ))}
      </SelectContent>
    </ShadcnSelect>
  )
}

type StockForm = 'sealed_set' | 'random_box' | 'confirmed_design' | 'ordinary'

// Each fact is asked once (owner, 2026-12-02): the unit follows the kind, and secret designs, the release date and
// pictures are the 图鉴 Dex's, shown on the product's page. Their stored values stay: this window never sends them.
interface Product {
  id?: number
  sku?: string
  jizhanming?: string
  name_cn_en?: string
  price?: number | null
  ip_series?: string
  product_type?: string
  brand?: string
  notes?: string
  boxes_per_dan?: number | null
  series_id?: number | null
  stock_form?: StockForm | null
  design_name?: string | null
  identity_status?: 'unverified' | 'verified'
  // Edit opens with the whole product, so its 整端 (if it has one) is known here.
  sub_items?: { id: number; sku: string; stock_form: string | null }[]
  // What the Dex holds for it (GET /products/<id>); null when it is not in the book.
  dex?: { ip: { name: string } | null } | null
}

interface Props {
  open: boolean
  product: Product | null
  onClose: () => void
  // A new product comes back with its id and POPCORE ID (the 图鉴 Dex links it to a book product).
  onSaved: (created?: { id: number; sku: string }) => void
}

// 这是什么 Kind: one question where 产品类型, 形态 and 单位 used to ask the same thing three ways.
const KINDS: { value: StockForm; zh: string; en: string }[] = [
  { value: 'random_box', zh: '盲盒', en: 'Blind box' },
  { value: 'sealed_set', zh: '整端', en: 'Whole set' },
  { value: 'confirmed_design', zh: '确认款', en: 'Design' },
  { value: 'ordinary', zh: '普通', en: 'Ordinary' },
]
// A new product is created unreviewed, with no stock form: only 盲盒 or not, kept in 类型 as before.
const NEW_KINDS = KINDS.filter(kind => kind.value === 'random_box' || kind.value === 'ordinary')
const isBlindType = (type: unknown) => typeof type === 'string' && type.trim().startsWith('盲盒')
// The kind shown: the product's stock form; with none yet, 盲盒 when its 类型 says so.
const kindOf = (product: Pick<Product, 'stock_form' | 'product_type'> | null | undefined): StockForm | undefined =>
  product?.stock_form ?? (isBlindType(product?.product_type) ? 'random_box' : undefined)
const same = (a: unknown, b: unknown) => (a ?? '') === (b ?? '')
const validBoxes = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 1 && (value as number) <= 100

const IDENTITY_FIELDS = ['series_id', 'identity_status', 'stock_form', 'design_name'] as const

export default function ProductModal({ open, product, onClose, onSaved }: Props) {
  const [form] = Form.useForm()
  const { series, productTypes } = useAppStore()
  const isEdit = !!product?.id
  const isMobile = useIsMobile()
  const [catalogSeries, setCatalogSeries] = useState<{ id: number; name: string }[]>([])

  const [saving, setSaving] = useState(false)
  // What the product holds now. A save sends only what differs from it: a field nobody touched is never sent, so
  // nothing stored is blanked or rewritten by opening and saving (owner, 2026-12-02: no data is lost).
  const [stored, setStored] = useState<Record<string, unknown>>({})
  // The Kind control was picked in this window (not just shown).
  const [kindPicked, setKindPicked] = useState(false)
  // One key per new product: pressing Create again after a lost response returns the product
  // the first press made instead of adding it twice.
  const createKey = useRef('')
  // 盒/端 is asked once (owner, 2026-12-02): typing or changing it on a reviewed blind box makes its 整端
  // <ID>-SET, and with a set it is the set's size. A save that leaves the number alone touches no set (the app
  // is live: nothing changes as a side effect). The line under the field says what this save will do.
  const boxes = Form.useWatch('boxes_per_dan', form)
  const kind: StockForm | undefined = Form.useWatch('stock_form', form)
  const reviewStatus = Form.useWatch('identity_status', form)
  const typedId = Form.useWatch('sku', form)
  const ipNow = Form.useWatch('ip_series', form)
  const existingSet = isEdit ? product?.sub_items?.find(item => item.stock_form === 'sealed_set') : undefined
  // The set size follows the kind, never the 类型. A sealed set's number is its box's: it is changed on the box.
  const hasSetSize = kind === 'random_box'
  const storedForm = (stored.stock_form ?? null) as StockForm | null
  // The form is sent only when it was picked here, or the product is being reviewed (已核对 needs one): an
  // unreviewed product never gains a form by being opened and saved.
  const reviewing = reviewStatus === 'verified' && stored.identity_status !== 'verified'
  const sendsForm = isEdit && !!kind && kind !== storedForm && (kindPicked || reviewing)
  const formAfter = sendsForm ? kind : storedForm
  const sizeWas = product?.boxes_per_dan ?? null
  const setId = `${(typedId || product?.sku || '').trim().toUpperCase()}-SET`
  // A new blind box's 类型 is 盲盒 itself: with no stock form stored, it is the only place the kind is kept.
  const typeLocked = !isEdit && hasSetSize
  // As the server decides it (save_set_size). 编辑 Edit: only a reviewed blind box, and only when the number was
  // typed or changed here; an Edit save never reviews a product by itself. 新增 Add: a new blind box always.
  const makesSet = hasSetSize && !existingSet && validBoxes(boxes)
    && (!isEdit || (formAfter === 'random_box' && reviewStatus === 'verified' && boxes !== sizeWas))
  const setLine = !hasSetSize || !validBoxes(boxes) ? null
    : existingSet
      ? boxes === sizeWas || sizeWas == null
        ? { warn: false, text: `整端 ${existingSet.sku} · 1 端 = ${boxes} 盒` }
        : { warn: true, text: `保存后 ${existingSet.sku} 改成 1 端 = ${boxes} 盒（原来 ${sizeWas} 盒）。已开的端不变。` }
      : makesSet ? { warn: false, text: `保存后生成整端${setId === '-SET' ? '' : ` ${setId}`} · 1 端 = ${boxes} 盒` } : null
  // IP 系列 is the product's own word; the Dex IP only fills a blank, and is shown beside a word already there.
  const dexIp = isEdit ? product?.dex?.ip?.name : undefined
  const ipBlank = !String(stored.ip_series ?? '').trim()
  const ipHint = !dexIp ? null
    : ipBlank ? (ipNow === dexIp ? '按图鉴填上，保存后写入 Filled from the Dex, saved with this window' : `图鉴 Dex IP: ${dexIp}`)
    : dexIp !== stored.ip_series ? `图鉴 Dex IP: ${dexIp}` : null

  useEffect(() => {
    if (open) {
      setKindPicked(false)
      setStored({ ...product })
      const fill = product?.id && !(product.ip_series ?? '').trim() ? product.dex?.ip?.name : undefined
      form.setFieldsValue({
        ...product,
        stock_form: kindOf(product) ?? (product?.id ? undefined : 'ordinary'),
        ...(fill ? { ip_series: fill } : {}),
      })
    } else {
      form.resetFields()
      setKindPicked(false)
      createKey.current = ''
    }
  }, [open, product, form])

  useEffect(() => {
    if (!open || !isEdit) return
    let current = true
    Promise.all([
      client.get(`/products/${product!.id}/inventory-identity`),
      client.get('/product-series'),
    ]).then(([identity, seriesResponse]) => {
      // A late answer for a product that is no longer open must not reach this form, and
      // only the identity fields are filled: never ones the user already edited (nor the SKU).
      if (!current) return
      const fresh = Object.fromEntries(IDENTITY_FIELDS.map(name => [name, identity.data[name]]))
      setStored(was => ({ ...was, ...fresh }))
      form.setFieldsValue(Object.fromEntries(IDENTITY_FIELDS
        .filter(name => !form.isFieldTouched(name))
        .map(name => [name, name === 'stock_form'
          ? kindOf({ stock_form: fresh.stock_form, product_type: form.getFieldValue('product_type') })
          : fresh[name]])))
      setCatalogSeries(seriesResponse.data)
    }).catch(() => { if (current) message.error('库存身份没读到，请重开。Could not load the inventory identity.') })
    return () => { current = false }
  }, [open, isEdit, product, form])

  function pickKind(next: StockForm) {
    setKindPicked(true)
    const type = form.getFieldValue('product_type')
    // 盲盒 with no 类型 yet is 类型 盲盒, so what reads the 类型 keeps working. An existing 类型 is never wiped by
    // changing the kind; a new product's is the radio's old rule (盲盒 or blank).
    if (next === 'random_box' && (!isEdit || !String(type ?? '').trim())) form.setFieldValue('product_type', '盲盒')
    else if (!isEdit && type === '盲盒') form.setFieldValue('product_type', '')
  }

  // With no stock form stored and none picked here, the kind shown keeps following the 类型 being typed.
  function typeChanged(type: string | undefined) {
    if (isEdit && storedForm == null && !kindPicked) {
      form.setFieldValue('stock_form', isBlindType(type) ? 'random_box' : undefined)
    }
  }

  async function handleOk() {
    if (saving) return
    try {
      const values = await form.validateFields()
      let newItem: { id: number; sku: string } | undefined
      const setNote = (made?: { change: string; set_sku: string; boxes_per_set: number } | null) => !made ? ''
        : made.change === 'created' ? ` · 已生成整端 ${made.set_sku}（1 端 = ${made.boxes_per_set} 盒）`
        : ` · ${made.set_sku} 现在 1 端 = ${made.boxes_per_set} 盒`
      if (isEdit) {
        // Only what the person changed. The form goes by the rule above. 盒/端 goes only when its field is on
        // screen and its number was changed: a save that leaves it alone touches no set, and a hidden field is
        // never sent, so changing the kind leaves the stored 盒/端 as it is.
        const payload: Record<string, unknown> = {}
        for (const [name, value] of Object.entries(values)) {
          if (name === 'stock_form' || name === 'boxes_per_dan') continue
          if (!same(value, stored[name])) payload[name] = value ?? null
        }
        if (sendsForm) payload.stock_form = kind
        if (hasSetSize && !same(values.boxes_per_dan, stored.boxes_per_dan)) {
          payload.boxes_per_dan = values.boxes_per_dan ?? null
        }
        if (Object.keys(payload).length === 0) {
          message.info('没有改动 Nothing was changed')
          onClose()
          return
        }
        setSaving(true)
        const saved = await client.patch(`/products/${product!.id}`, payload)
        message.success(`已保存 Saved${setNote(saved.data?.sealed_set)}`)
      } else {
        // A new product stores no stock form (it is reviewed later): 盲盒 is its 类型, as before.
        const payload = { ...values }
        delete payload.stock_form
        if (hasSetSize) payload.product_type = '盲盒'
        else delete payload.boxes_per_dan  // sent only when its field is on screen
        setSaving(true)
        if (!createKey.current) createKey.current = newRequestKey()
        const created = await client.post('/products', payload, { headers: { 'Idempotency-Key': createKey.current } })
        createKey.current = ''
        message.success(`已创建 Created · ${created.data.sku}${setNote(created.data.sealed_set)}`)
        newItem = { id: created.data.id, sku: created.data.sku }
      }
      onSaved(newItem)
    } catch (err: any) {
      if (err?.errorFields) return
      message.error(err?.response?.data?.error
        ?? (isEdit ? '没存上，请再试。Save failed.' : '没连上 POPCORE，再按一次创建，不会重复添加。Could not reach POPCORE. Press Create again: it will not be added twice.'))
    } finally {
      setSaving(false)
    }
  }

  // The product's own word and the Dex IP are offered even when no other product uses them yet.
  const seriesOptions = [...new Set([...series, product?.ip_series, dexIp].filter((name): name is string => !!name))]
    .map(name => ({ value: name, label: name }))
  const typeOptions = productTypes.map(t => ({ value: t, label: t }))

  return (
    <Modal
      title={
        <div style={{ fontWeight: 700, fontSize: 16 }}>
          {isEdit ? '编辑产品 Edit product' : '新增产品 Add product'}
          {isEdit && product?.sku && (
            <span style={{ marginLeft: 10, fontFamily: 'monospace', fontSize: 12, color: '#9ca3af', fontWeight: 400 }}>
              {product.sku}
            </span>
          )}
        </div>
      }
      open={open}
      onOk={handleOk}
      onCancel={onClose}
      width={Math.min(640, window.innerWidth - 32)}
      okText={isEdit ? '保存 Save' : '创建 Create'}
      confirmLoading={saving}
      cancelText="取消 Cancel"
      destroyOnClose
      getContainer={false}
    >
      <Form form={form} layout="vertical" style={{ marginTop: 8 }}>

        {/* — 这是什么 Kind: one question (it was 产品类型 + 形态 + 单位); the unit follows it on the server — */}
        <Form.Item name="stock_form" label="这是什么 Kind" style={{ marginBottom: 12 }}
          rules={[{ validator: (_, value) => value || form.getFieldValue('identity_status') !== 'verified'
            ? Promise.resolve() : Promise.reject(new Error('已核对要先选这是什么 Pick the kind before verifying')) }]}>
          {/* antd passes role through to the group's element, but its props do not type it. */}
          <Radio.Group className="pc-prod-kind" buttonStyle="solid" aria-label="这是什么 Kind"
            {...{ role: 'radiogroup' }} onChange={e => pickKind(e.target.value)}>
            {(isEdit ? KINDS : NEW_KINDS).map(option => (
              <Radio.Button key={option.value} value={option.value}>{option.zh} <small>{option.en}</small></Radio.Button>
            ))}
          </Radio.Group>
        </Form.Item>

        {/* — Core identity — */}
        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: '0 16px' }}>
          <Form.Item name="sku" label="POPCORE ID">
            <Input placeholder="留空自动编号 Auto if blank" style={{ fontFamily: 'monospace' }} />
          </Form.Item>
          <Form.Item name="jizhanming" label="记账名 Name">
            <Input />
          </Form.Item>
        </div>

        <Form.Item name="name_cn_en" label="全名 Full name">
          <Input placeholder="例 e.g. DIMOO Memories We Hold Series" />
        </Form.Item>

        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: '0 16px' }}>
          <Form.Item name="ip_series" label="IP 系列 IP line"
            extra={ipHint && <span className="pc-prod-fieldhint">{ipHint}</span>}>
            <SeriesSelect options={seriesOptions} />
          </Form.Item>
          <Form.Item name="brand" label="品牌 Brand">
            <Input />
          </Form.Item>
          {/* 类型 is the category only (吊卡, 大娃, 周边 …), for every kind. */}
          {typeLocked ? (
            <Form.Item label="类型 Type">
              <Input value="盲盒" disabled />
            </Form.Item>
          ) : (
            <Form.Item name="product_type" label="类型 Type">
              <Select
                showSearch
                allowClear
                options={typeOptions}
                optionFilterProp="label"
                placeholder="选一个或直接输入 Choose or type"
                getPopupContainer={trigger => trigger.parentElement!}
                onChange={typeChanged}
                onSearch={v => { form.setFieldValue('product_type', v); typeChanged(v) }}
              />
            </Form.Item>
          )}
          <Form.Item name="price" label="价格 Price (CA$)">
            <InputNumber
              style={{ width: '100%' }}
              min={0}
              precision={2}
              prefix="$"
              placeholder="0.00"
            />
          </Form.Item>
        </div>

        {isEdit && (
          <>
            <Divider className="pc-prod-form-rule">库存身份 Inventory identity</Divider>
            <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr', gap: '0 16px' }}>
              <Form.Item name="series_id" label="所属系列 Series">
                <Select allowClear options={catalogSeries.map(s => ({ value: s.id, label: s.name }))} />
              </Form.Item>
              <Form.Item name="identity_status" label="状态 Status">
                <Select options={[
                  { value: 'unverified', label: '未核对 Unverified' },
                  { value: 'verified', label: '已核对 Verified' },
                ]} />
              </Form.Item>
            </div>
            <Form.Item name="design_name" label="款式 Design name">
              <Input placeholder="只有确认款要填 Only for a confirmed design" />
            </Form.Item>
          </>
        )}

        {/* — 盒/端: a blind box's set size, which is also its 整端 record's — */}
        {hasSetSize && (
          <>
            <Divider className="pc-prod-form-rule">盲盒规格 Blind box</Divider>
            <Form.Item name="boxes_per_dan" label="盒/端 Boxes per set" style={{ marginBottom: setLine ? 4 : undefined }}
              rules={[{ type: 'integer', min: 1, max: 100, message: '填 1 到 100 的整数 A whole number, 1 to 100' }]}>
              <InputNumber
                style={{ width: '100%', minHeight: 36 }}
                min={1}
                max={100}
                precision={0}
                inputMode="numeric"
                placeholder="例 e.g. 12"
              />
            </Form.Item>
            {setLine && <p role="status" className={setLine.warn ? 'pc-prod-setline pc-prod-setline-warn' : 'pc-prod-setline'}>{setLine.text}</p>}
          </>
        )}

        <Divider className="pc-prod-form-rule" />

        <Form.Item name="notes" label="备注 Notes" style={{ marginBottom: 0 }}>
          <Input.TextArea rows={2} placeholder="内部备注，可不填 Internal notes, optional" />
        </Form.Item>

      </Form>
    </Modal>
  )
}
