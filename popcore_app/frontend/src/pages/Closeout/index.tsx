import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, Skeleton } from 'antd'
import { Link } from 'react-router-dom'
import client from '../../api/client'
import { useHasRole } from '../../auth/useRole'
import Icon from '../../components/pc/Icon'
import PageHeader from '../../components/pc/PageHeader'
import { useIsPhone } from '../../components/pc/useIsPhone'
import { useAppStore } from '../../store'
import { eveningStep, leftText, restockStep, reviewStep, type EveningDay, type RestockSheet, type ReviewDay, type Step } from './closeoutView'
import './closeout.css'

type Loaded = { step?: Step; error?: string }

function problem(cause: unknown, what: string): string {
  const status = (cause as { response?: { status?: number } })?.response?.status
  if (status === 403) return `没有权限看这家店的${what}`
  return (cause as { _serverMessage?: string })?._serverMessage || `${what}没有打开，点刷新再试`
}

// One job of the night: where it stands today and the page that does it. The whole row opens that page. The next job
// not done carries the ink number; done ones go quiet with a tick.
function StepRow({ number, zh, en, to, loaded, current }: { number: number; zh: string; en: string; to: string; loaded: Loaded; current: boolean }) {
  const { step, error } = loaded
  const state = error ? 'error' : step?.state ?? 'loading'
  const mark = state === 'done' ? <Icon name="check" size={14} /> : number
  const body = <>
    <span className={`pc-co-mark${current ? ' pc-co-mark-current' : ''}`} aria-hidden="true">{mark}</span>
    <span className="pc-co-main">
      <strong>{zh} <small>{en}</small></strong>
      {step ? <>
        <span className="pc-co-line"><i className={`pc-dot pc-dot-${step.state === 'done' ? 'ok' : 'warn'}`} aria-hidden="true" />{step.line}</span>
        {step.meta && <small>{step.meta}</small>}
        {step.warn && <small className="pc-co-warn">{step.warn}</small>}
      </> : error ? <span className="pc-co-line"><i className="pc-dot pc-dot-out" aria-hidden="true" />{error}</span>
        : <Skeleton active title={false} paragraph={{ rows: 1, width: '60%' }} />}
    </span>
    <span className="pc-co-go">{state === 'done' ? '查看' : '去做'}<Icon name="right" size={14} /></span>
  </>
  return <li className={`pc-co-step pc-co-step-${state}`}>
    <Link to={step?.to ?? to} aria-current={current ? 'step' : undefined} aria-label={`${zh} ${en}: ${step?.line ?? error ?? '…'}`}>{body}</Link>
  </li>
}

export default function CloseoutPage() {
  const store = useAppStore(state => state.selectedStore)
  // The 审核 in 记一笔 is a manager's (店长 and up); staff see the night's two jobs that are theirs.
  const manager = useHasRole('manager')
  const phone = useIsPhone()
  const [evening, setEvening] = useState<Loaded>({}), [restock, setRestock] = useState<Loaded>({}), [review, setReview] = useState<Loaded>({})
  const request = useRef(0)

  const load = useCallback(() => {
    if (!store || store.code === 'ALL') return
    const current = ++request.current
    const keep = (set: (value: Loaded) => void) => (value: Loaded) => { if (current === request.current) set(value) }
    setEvening({}); setRestock({}); setReview({})
    client.get<EveningDay>('/inventory-check/today', { params: { store_code: store.code }, timeout: 20000 })
      .then(({ data }) => keep(setEvening)({ step: eveningStep(data) }), cause => keep(setEvening)({ error: problem(cause, '晚盘') }))
    client.get<RestockSheet[]>('/restock/sessions/today', { params: { store_code: store.code }, timeout: 15000 })
      .then(({ data }) => keep(setRestock)({ step: restockStep(data) }), cause => keep(setRestock)({ error: problem(cause, '补货单') }))
    if (manager) client.get<ReviewDay>('/quick-sales', { params: { store_id: store.id }, timeout: 15000 })
      .then(({ data }) => keep(setReview)({ step: reviewStep(data) }), cause => keep(setReview)({ error: problem(cause, '记一笔') }))
  }, [store, manager])

  useEffect(() => { load(); return () => { request.current += 1 } }, [load])
  // Back on the phone after a while (another phone may have counted or restocked): read the jobs again.
  useEffect(() => {
    const again = () => { if (document.visibilityState === 'visible') load() }
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [load])

  const rows = [{ zh: '晚盘', en: 'Evening count', to: '/stock/count', loaded: evening },
    { zh: '夜间补货', en: 'Restock', to: '/restock', loaded: restock },
    ...(manager ? [{ zh: '审核', en: 'Review the day', to: '/sales/quick', loaded: review }] : [])]
  const steps = rows.map(row => row.loaded.step)
  const ready = steps.every((step): step is Step => !!step)
  const left = ready ? leftText(steps as Step[]) : undefined
  const next = ready ? steps.findIndex(step => step!.state !== 'done') : -1
  const refresh = <Button onClick={load} aria-label="Refresh"><Icon name="refresh" size={16} />{!phone && '刷新'}</Button>

  return <div className="pc-co">
    <PageHeader title="收工" sub={`Close out${store?.name && store.code !== 'ALL' ? ` · ${store.name}` : ''}`} actions={refresh} />
    {!store || store.code === 'ALL' ? <p className="pc-notice">选一家店再收工 · Choose one store.</p> : <section className="pc-panel" aria-label="Tonight">
      <header className="pc-panel-head">
        <h2><span>今晚</span> <small>Tonight</small></h2>
        {left && <span className="pc-panel-count" role="status"><i className={`pc-dot pc-dot-${left === '都做完了' ? 'ok' : 'warn'}`} aria-hidden="true" />{left}</span>}
      </header>
      <ol className="pc-co-steps">
        {rows.map((row, index) => <StepRow key={row.zh} number={index + 1} current={index === next} {...row} />)}
      </ol>
    </section>}
  </div>
}
