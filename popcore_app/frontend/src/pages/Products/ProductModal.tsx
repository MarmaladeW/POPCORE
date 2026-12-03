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

interface Product {
  id?: number
  sku?: string
  jizhanming?: string
  name_cn_en?: string
  price?: number | null
  ip_series?: string
  product_type?: string
  brand?: string
  release_date?: string
  notes?: string
  boxes_per_dan?: number | null
  hidden_count?: string
  hidden_has_small?: number
  hidden_has_large?: number
  hidden_prob_small?: string
  hidden_prob_large?: string
  series_id?: number | null
  stock_form?: 'sealed_set' | 'random_box' | 'confirmed_design' | 'ordinary' | null
  stock_unit?: 'set' | 'box' | 'piece' | null
  design_name?: string | null
  identity_status?: 'unverified' | 'verified'
  // Edit opens with the whole product, so its 整端 (if it has one) is known here.
  sub_items?: { id: number; sku: string; stock_form: string | null }[]
}

interface Props {
  open: boolean
  product: Product | null
  onClose: () => void
  // A new product comes back with its id and POPCORE ID (the 图鉴 Dex links it to a book product).
  onSaved: (created?: { id: number; sku: string }) => void
}

const YN_OPTIONS = [
  { value: 0, label: '没有 No' },
  { value: 1, label: '有 Yes' },
]
const validBoxes = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 1 && (value as number) <= 100

const IDENTITY_FIELDS = ['series_id', 'identity_status', 'stock_form', 'stock_unit', 'design_name'] as const

export default function ProductModal({ open, product, onClose, onSaved }: Props) {
  const [form] = Form.useForm()
  const { series, productTypes } = useAppStore()
  const isEdit = !!product?.id
  const isMobile = useIsMobile()
  const [catalogSeries, setCatalogSeries] = useState<{ id: number; name: string }[]>([])

  // Track whether this product is a blind box so we can show/hide hierarchy fields
  const [isBlindBox, setIsBlindBox] = useState(false)
  const [saving, setSaving] = useState(false)
  // One key per new product: pressing Create again after a lost response returns the product
  // the first press made instead of adding it twice.
  const createKey = useRef('')
  // 盒/端 is asked once (owner, 2026-12-02): typing or changing it on a reviewed blind box makes its 整端
  // <ID>-SET, and with a set it is the set's size. A save that leaves the number alone touches no set (the app
  // is live: nothing changes as a side effect). The line under the field says what this save will do.
  const boxes = Form.useWatch('boxes_per_dan', form)
  const stockForm = Form.useWatch('stock_form', form)
  const reviewStatus = Form.useWatch('identity_status', form)
  const typedId = Form.useWatch('sku', form)
  const existingSet = isEdit ? product?.sub_items?.find(item => item.stock_form === 'sealed_set') : undefined
  const isSet = stockForm === 'sealed_set'
  // A reviewed blind box (形态 盲盒单盒) is one whatever its 类型 says.
  const hasSetSize = !isSet && (isBlindBox || stockForm === 'random_box')
  const sizeWas = product?.boxes_per_dan ?? null
  const setId = `${(typedId || product?.sku || '').trim().toUpperCase()}-SET`
  const makesSet = hasSetSize && !existingSet && validBoxes(boxes) && (isEdit
    ? stockForm === 'random_box' && reviewStatus === 'verified' && boxes !== sizeWas
    : !stockForm || stockForm === 'random_box')
  const setLine = !hasSetSize || !validBoxes(boxes) ? null
    : existingSet
      ? boxes === sizeWas || sizeWas == null
        ? { warn: false, text: `整端 ${existingSet.sku} · 1 端 = ${boxes} 盒` }
        : { warn: true, text: `保存后 ${existingSet.sku} 改成 1 端 = ${boxes} 盒（原来 ${sizeWas} 盒）。已开的端不变。` }
      : makesSet ? { warn: false, text: `保存后生成整端${setId === '-SET' ? '' : ` ${setId}`} · 1 端 = ${boxes} 盒` } : null

  useEffect(() => {
    if (open) {
      const blindBox = product?.product_type === '盲盒'
      setIsBlindBox(blindBox)
      form.setFieldsValue({
        ...product,
        // If it's a blind box the selector shows '盲盒'; otherwise keep product_type as subtype
        _is_blind_box: blindBox ? 'yes' : 'no',
      })
    } else {
      form.resetFields()
      setIsBlindBox(false)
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
      form.setFieldsValue(Object.fromEntries(IDENTITY_FIELDS
        .filter(name => !form.isFieldTouched(name))
        .map(name => [name, identity.data[name]])))
      setCatalogSeries(seriesResponse.data)
    }).catch(() => { if (current) message.error('库存身份没读到，请重开。Could not load the inventory identity.') })
    return () => { current = false }
  }, [open, isEdit, product, form])

  async function handleOk() {
    if (saving) return
    try {
      const values = await form.validateFields()
      setSaving(true)
      let newItem: { id: number; sku: string } | undefined
      // Derive product_type from the blind-box toggle
      const payload = { ...values }
      delete payload._is_blind_box
      if (isBlindBox) payload.product_type = '盲盒'
      // 盒/端 is sent only when its field is on screen: a field the person cannot see is never blanked.
      if (!hasSetSize) delete payload.boxes_per_dan
      const setNote = (made?: { change: string; set_sku: string; boxes_per_set: number } | null) => !made ? ''
        : made.change === 'created' ? ` · 已生成整端 ${made.set_sku}（1 端 = ${made.boxes_per_set} 盒）`
        : ` · ${made.set_sku} 现在 1 端 = ${made.boxes_per_set} 盒`
      if (isEdit) {
        const saved = await client.patch(`/products/${product!.id}`, payload)
        message.success(`已保存 Saved${setNote(saved.data?.sealed_set)}`)
      } else {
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

  const seriesOptions = series.map(s => ({ value: s, label: s }))
  // Non-blind-box type options: everything except '盲盒'
  const nonBlindTypes = productTypes.filter(t => t !== '盲盒')
  const typeOptions   = nonBlindTypes.map(t => ({ value: t, label: t }))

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

        {/* — Product type selector — */}
        <Form.Item name="_is_blind_box" label="产品类型 Product type" style={{ marginBottom: 12 }}>
          <Radio.Group
            onChange={e => {
              const blind = e.target.value === 'yes'
              setIsBlindBox(blind)
              // Clear subtype field when switching to blind box
              if (blind) form.setFieldValue('product_type', '盲盒')
              else form.setFieldValue('product_type', '')
            }}
          >
            <Radio.Button value="yes" style={{ minHeight: 36, lineHeight: '34px' }}>盲盒 Blind box</Radio.Button>
            <Radio.Button value="no"  style={{ minHeight: 36, lineHeight: '34px' }}>非盲盒 Not a blind box</Radio.Button>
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

        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr 1fr', gap: '0 16px' }}>
          <Form.Item name="ip_series" label="IP 系列 IP line">
            <SeriesSelect options={seriesOptions} />
          </Form.Item>
          {/* For non-blind box: free text subtype. For blind box: locked to '盲盒'. */}
          {isBlindBox ? (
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
                onSearch={v => form.setFieldValue('product_type', v)}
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

        <Divider className="pc-prod-form-rule" />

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
              <Form.Item name="stock_form" label="形态 Stock form">
                <Select allowClear options={[
                  { value: 'sealed_set', label: '整端 Sealed set' },
                  { value: 'random_box', label: '盲盒单盒 Blind box' },
                  { value: 'confirmed_design', label: '确认款 Confirmed design' },
                  { value: 'ordinary', label: '普通 Ordinary item' },
                ]} />
              </Form.Item>
              <Form.Item name="stock_unit" label="单位 Unit">
                <Select allowClear options={[
                  { value: 'set', label: '端 Set' },
                  { value: 'box', label: '盒 Box' },
                  { value: 'piece', label: '个 Piece' },
                ]} />
              </Form.Item>
            </div>
            <Form.Item name="design_name" label="款式 Design name">
              <Input placeholder="只有确认款要填 Only for a confirmed design" />
            </Form.Item>
          </>
        )}

        {/* — Details — */}
        <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr 1fr', gap: '0 16px' }}>
          <Form.Item name="brand" label="品牌 Brand">
            <Input />
          </Form.Item>
          <Form.Item
            name="release_date"
            label="发售日期 Release date"
            rules={[{
              validator: (_, v) => {
                if (!v) return Promise.resolve()
                return /^\d{4}-\d{2}-\d{2}$/.test(v)
                  ? Promise.resolve()
                  : Promise.reject(new Error('格式 YYYY-MM-DD'))
              },
            }]}
          >
            <Input placeholder="YYYY-MM-DD" />
          </Form.Item>
        </div>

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

        {/* — Hidden figures (blind box only) — */}
        {isBlindBox && (
          <div style={{ display: 'grid', gridTemplateColumns: isMobile ? '1fr' : '1fr 1fr 1fr', gap: '0 16px' }}>
            <Form.Item name="hidden_count" label="隐藏款数 Secret count">
              <Input placeholder="0" />
            </Form.Item>
            <Form.Item name="hidden_has_small" label="小隐藏 Small secret">
              <Select options={YN_OPTIONS} getPopupContainer={trigger => trigger.parentElement!} />
            </Form.Item>
            <Form.Item name="hidden_has_large" label="大隐藏 Large secret">
              <Select options={YN_OPTIONS} getPopupContainer={trigger => trigger.parentElement!} />
            </Form.Item>
          </div>
        )}

        <Form.Item name="notes" label="备注 Notes" style={{ marginBottom: 0 }}>
          <Input.TextArea rows={2} placeholder="内部备注，可不填 Internal notes, optional" />
        </Form.Item>

      </Form>
    </Modal>
  )
}
