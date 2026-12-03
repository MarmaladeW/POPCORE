import { useEffect, useState } from 'react'
import { Alert, Button, Checkbox, Form, Input, Radio } from 'antd'
import { useNavigate } from 'react-router-dom'
import { useAuth0 } from '@auth0/auth0-react'
import { useRole } from '../../auth/useRole'
import { useAppStore } from '../../store'
import { tryParseMoneyToCents } from '../../lib/money'
import PageHeader from '../../components/pc/PageHeader'
import { useIsPhone } from '../../components/pc/useIsPhone'
import { CheckoutTabs, useOpenSpecialOrders } from '../Sales/CheckoutNav'
import useCheckoutMutation from '../Sales/useCheckoutMutation'
import './Home.css'

// 换现金 Cash exchange, a tab of Checkout: the one store event still recorded on its own form. 入 display and the claw
// machine's 出奖 / 补货 are moves in 移货 now (popcore-work#210); their earlier records stay in 汇总.
export default function CashExchange() {
  const store = useAppStore(state => state.selectedStore)
  const { user } = useAuth0()
  const role = useRole()
  return <CashExchangeForm key={`${store?.id}|${user?.sub}|${role}`} />
}

function CashExchangeForm() {
  const store = useAppStore(state => state.selectedStore)
  const navigate = useNavigate()
  const phone = useIsPhone()
  const specialCount = useOpenSpecialOrders()
  const [form] = Form.useForm()
  const [denied, setDenied] = useState(false)
  const mutation = useCheckoutMutation(() => navigate('/', { state: { saved: true, storeId: store?.id } }))

  useEffect(() => {
    const invalidate = () => { setDenied(true); form.resetFields() }
    window.addEventListener('popcore:checkout-access-denied', invalidate)
    return () => window.removeEventListener('popcore:checkout-access-denied', invalidate)
  }, [form])
  useEffect(() => {
    window.dispatchEvent(new CustomEvent('popcore:checkout-busy', { detail: mutation.pending }))
    return () => { window.dispatchEvent(new CustomEvent('popcore:checkout-busy', { detail: false })) }
  }, [mutation.pending])

  function save(values: { tender?: string; amount?: string; note?: string }) {
    if (!store || store.code === 'ALL' || denied) return
    void mutation.run('/store-events', { store_id: store.id, kind: 'cash_exchange', tender: values.tender,
      amount_cents: tryParseMoneyToCents(values.amount || ''), note: values.note?.trim() || '' })
  }

  return <div className="pc-exchange">
    <PageHeader title={phone ? '换现金' : '买单'} sub={phone ? undefined : `Checkout${store?.name ? ` · ${store.name}` : ''}`} back={phone ? { label: '买单', to: '/checkout' } : undefined} />
    {!phone && <CheckoutTabs specialCount={specialCount} />}
    <div className="pc-exchange-body">
      {!phone && <h2 className="pc-exchange-title">换现金 <small>Cash exchange</small></h2>}
      <p className="pc-exchange-lead">收到电子付款后，给顾客同样金额的现金。这会减少钱箱应有现金。<span>Record after receiving the digital payment and handing over the same amount in cash. This reduces the expected cash drawer.</span></p>
      {!store || store.code === 'ALL' ? <Alert type="info" showIcon message="Choose one store before recording an event." />
        : denied ? <Alert role="alert" type="error" showIcon message="You no longer have access to record events here. Check your assigned shift in Schedule." />
        : <>
          {mutation.notice}
          <Form form={form} layout="vertical" disabled={mutation.pending} onFinish={save} requiredMark={false}>
            <Form.Item name="tender" label="顾客用什么付 Paid by" rules={[{ required: true, message: 'Choose how the customer paid.' }]}>
              <Radio.Group className="pc-exchange-tender" optionType="button" options={[{ value: 'card', label: <><strong>刷卡</strong><small>Card</small></>, title: 'Card' }, { value: 'e_transfer', label: <><strong>转账</strong><small>E-transfer</small></>, title: 'E-transfer' }]} />
            </Form.Item>
            <Form.Item name="amount" label="换出现金 Cash given (CAD)" rules={[{ validator: (_, value) => {
              const cents = tryParseMoneyToCents(value || '')
              return cents != null && cents > 0 ? Promise.resolve() : Promise.reject(new Error('Enter a positive amount, with at most two decimal places.'))
            } }]}><Input className="pc-exchange-amount" inputMode="decimal" prefix="$" /></Form.Item>
            <Form.Item name="note" label="付款参考号 Payment reference" rules={[{ required: true, whitespace: true, message: 'Add the payment reference or a note to identify this exchange.' }]}>
              <Input maxLength={500} />
            </Form.Item>
            <Form.Item name="confirmed" valuePropName="checked" rules={[{ validator: (_, value) => value === true ? Promise.resolve() : Promise.reject(new Error('Confirm the payment received and cash handed over.')) }]}>
              <Checkbox>I received this digital payment and handed over the same amount in cash.</Checkbox>
            </Form.Item>
            <Button className="pc-exchange-save" htmlType="submit" type="primary" size="large" loading={mutation.saving} disabled={mutation.pending}>保存记录 Save record</Button>
          </Form>
        </>}
    </div>
  </div>
}
