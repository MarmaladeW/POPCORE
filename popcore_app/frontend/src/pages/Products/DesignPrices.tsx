import { memo, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ClipboardEvent, type CSSProperties } from 'react'
import { Alert, Button, Input, Modal, Segmented, Select, Skeleton, message } from 'antd'

import {
  checkDesignPrices, getDesignPrices, saveDesignPrices, type DesignBox, type DesignPriceChange,
  type DesignPriceList, type DesignPriceRow, type DesignPriceSummary, type PriceLink,
} from '../../api/designPrices'
import Explain from '../../components/pc/Explain'
import Icon from '../../components/pc/Icon'
import PageHeader from '../../components/pc/PageHeader'
import { ProductsTabs } from './ProductsNav'
import { adjust, effectText, money, parseMoney, percent, placePaste, plainMoney, readPaste, setAge, setDay, setTime } from './designPriceMath'
import './products.css'
import './designPrices.css'

type Filter = 'all' | 'unset' | 'today' | 'stale' | 'live' | 'edited'
type Kind = 'all' | 'regular' | 'secret'
const PAGE = 40 // boxes shown at once; "Show more" adds the next ones
const SEARCH_PAUSE = 200 // ms without a key before the list follows the search box
const filters: Array<{ value: Filter; zh: string; en: string }> = [
  { value: 'all', zh: '全部', en: 'All' },
  { value: 'unset', zh: '未定价', en: 'No price set yet' },
  { value: 'today', zh: '今天改过', en: 'Changed today' },
  { value: 'stale', zh: '一周没改', en: 'Not changed in a week' },
  { value: 'live', zh: '网站在售', en: 'Live on the website' },
  { value: 'edited', zh: '已改未存', en: 'Edited, not saved' },
]
const fold = (text: string | null | undefined) => (text || '').normalize('NFKC').toLocaleLowerCase()
const failure = (cause: unknown) => (cause as { _serverMessage?: string })?._serverMessage

type Edit = { cents: number | null; invalid: boolean }
const editOf = (text: string): Edit => { const cents = parseMoney(text); return { cents, invalid: cents === null } }

// Below this width a design is one compact line (name over a small line, the price box on the right); wider
// screens get the columns. Phones are the first case (owner, 2026-12-02: he prices designs on his phone).
const compactQuery = '(max-width: 1099.98px)'
const watchCompact = (notify: () => void) => {
  const list = window.matchMedia(compactQuery)
  list.addEventListener('change', notify)
  return () => list.removeEventListener('change', notify)
}
const useCompact = () => useSyncExternalStore(watchCompact, () => window.matchMedia(compactQuery).matches, () => false)
// A typed price counts once it is a price, and it is new, or it is the design's first set price (a design that
// was never set carries its box's price: typing that same price makes it the design's own).
const changeOf = (design: DesignPriceRow, edit?: Edit) =>
  !!edit && edit.cents !== null && (edit.cents !== design.price_cents || design.state !== 'set')

// What the website does with a typed price, as far as the page can tell; the summary before saving asks the
// server, which judges it exactly as the website sync will.
// `zh` alone is what the compact line shows; the columns add `en`.
function hint(design: DesignPriceRow, edit: Edit | undefined): { zh: string; en?: string; tone?: 'warn' | 'out' } | null {
  if (!edit) return null
  if (edit.invalid) return { zh: '不是价格', en: 'Not a price', tone: 'out' }
  if (!changeOf(design, edit)) return { zh: '没有变化', en: 'No change' }
  if (!design.web.length) return { zh: '只改 POPCORE', en: 'Not on the website' }
  const item = design.web[0], cents = edit.cents!
  if (item.regular_cents === cents) return { zh: '网站已是此价', en: 'The website has it' }
  if (item.base_cents === null) return { zh: '首次定价', en: 'First price' }
  const change = percent(item.base_cents, cents)
  return { zh: `${change > 0 ? '+' : ''}${change}%` }
}

// How recent the price is (owner, 2026-12-02: "show when was the last time the confirmed option's price was
// updated"; 2026-12-03: no checked mark, "just show how recent are they"). A price a manager set says its age in
// words and its day (2周前 · Nov 14), in the warning colour once it is a week old: he reprices weekly, so that one
// is due for another look. The name is shown when it was someone other than the person reading. Every other price
// (the box's copy, one made before prices were recorded, one a script changed) says 无改价记录: there is no date to
// show, and none is made up.
const setBy = (design: DesignPriceRow) => design.set_by_name && !design.set_by_me ? design.set_by_name : ''
const isStale = (design: DesignPriceRow) => design.state === 'set' && !!setAge(design.set_at)?.stale
function lastSet(design: DesignPriceRow): { zh: string; title: string; stale?: boolean } | null {
  if (design.state === 'set') {
    const age = setAge(design.set_at)
    return { zh: [age?.zh, setDay(design.set_at)].filter(Boolean).join(' · '), stale: age?.stale,
      title: `Price last set ${setTime(design.set_at)}${design.set_by_name ? ` by ${design.set_by_name}` : ''}` }
  }
  if (design.price_cents === null) return null
  return { zh: '无改价记录', title: design.state === 'elsewhere'
    ? 'No record of when this price was set: it changed outside POPCORE’s price screens'
    : 'No record of a price change: this is the price the design was made with' }
}

function popcoreNote(design: DesignPriceRow, boxCents: number | null, when: ReturnType<typeof lastSet>) {
  const by = setBy(design)
  if (design.state === 'set') return `${when?.zh}${by && ` · ${by}`}`
  if (design.state === 'elsewhere') return '他处改过 · Changed elsewhere: not sent'
  if (design.price_cents === null) return '未定价 · Not set'
  return `${design.price_cents === boxCents ? '盒价 Box price' : '未定价 Not set'} · 无改价记录`
}

// The compact line's small text: where POPCORE's price comes from (and who set it, when that was someone else),
// then the website: 在售 when it is live there, with its price only when that differs from POPCORE's. POPCORE's own
// price is the price box's grey text, so it is spelled out only once something is typed over it. How recent the
// price is sits under the price box (lastSet).
function shortNote(design: DesignPriceRow, boxCents: number | null, typed: boolean) {
  const price = typed && design.price_cents !== null ? ` ${money(design.price_cents)}` : ''
  if (design.state === 'set') return `已定价${price}${setBy(design) && ` ${setBy(design)}`}`
  if (design.state === 'elsewhere') return `他处改过${price}`
  return `${design.price_cents !== null && design.price_cents === boxCents ? '盒价' : '未定价'}${price}`
}
const shortWeb = (design: DesignPriceRow) => design.web
  .filter(item => item.published || item.regular_cents !== design.price_cents)
  .map(item => (item.published ? '在售' : '草稿') + (item.regular_cents === design.price_cents ? '' : ` ${money(item.regular_cents) || '无价'}`)
    + (item.sale_cents !== null ? ` sale ${money(item.sale_cents)}` : ''))

function linkText(link: PriceLink) {
  if (!link.configured) return 'The website link is not set up on the server yet. Saved prices stay in POPCORE and go to popcore.ca once it is.'
  if (!link.enabled) return '网站同步关 · The website sync is off. Saved prices go to popcore.ca once an admin turns it on (网站 Website).'
  return null
}

// 确认款价格 Design prices: the owner prices confirmed designs "based on the market price of the day" and sets them
// here in bulk (owner, 2026-11-12). A design starts with its box's price; only a price set here or in the design's
// editor goes to popcore.ca. It never waits for a manager's OK because of its size (owner, 2026-11-14: "i update it
// every week, so we dont approve these"); only a change that would end or restart a sale waits on 网站 Website.
export default function DesignPrices() {
  const [data, setData] = useState<DesignPriceList>()
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [drafts, setDrafts] = useState<Record<number, string>>({})
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set())
  const [query, setQuery] = useState('')
  const [needle, setNeedle] = useState('')
  const [ip, setIp] = useState<string>()
  const [filter, setFilter] = useState<Filter>('all')
  const [kind, setKind] = useState<Kind>('all')
  const [shown, setShown] = useState(PAGE)
  const [setTo, setSetTo] = useState('')
  const [by, setBy] = useState('')
  const [unit, setUnit] = useState<'%' | '$'>('%')
  const [review, setReview] = useState<{ key: string; summary?: DesignPriceSummary; error?: string; saving?: boolean }>()
  const compact = useCompact()

  useEffect(() => {
    let live = true
    setError('')
    getDesignPrices().then(next => { if (live) setData(next) })
      .catch(cause => { if (live) setError(failure(cause) || 'Unable to load design prices. Please retry.') })
    return () => { live = false }
  }, [attempt])

  // Unsaved prices are kept from a reload or a closed tab by the browser's own question.
  const dirty = Object.keys(drafts).length > 0
  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  // The list follows the search box once the typing pauses; clearing it is immediate.
  useEffect(() => {
    const timer = window.setTimeout(() => { setNeedle(fold(query.trim())); setShown(PAGE) }, query ? SEARCH_PAUSE : 0)
    return () => window.clearTimeout(timer)
  }, [query])

  const edits = useMemo(() => {
    const next: Record<number, Edit> = {}
    for (const [id, text] of Object.entries(drafts)) next[Number(id)] = editOf(text)
    return next
  }, [drafts])
  const byId = useMemo(() => new Map((data?.designs || []).map(design => [design.id, design])), [data])
  const changes = useMemo(() => Object.entries(edits).flatMap(([id, edit]) => {
    const design = byId.get(Number(id))
    return design && changeOf(design, edit) ? [{ product_id: design.id, cents: edit.cents!, expected_cents: design.price_cents }] : []
  }) as DesignPriceChange[], [edits, byId])
  const invalid = Object.values(edits).filter(edit => edit.invalid).length

  const byBox = useMemo(() => {
    const designs = new Map<number | null, DesignPriceRow[]>()
    for (const design of data?.designs || []) {
      const list = designs.get(design.box_id)
      if (list) list.push(design)
      else designs.set(design.box_id, [design])
    }
    return designs
  }, [data])
  const counts = useMemo(() => {
    const designs = data?.designs || []
    return { all: designs.length, unset: designs.filter(design => design.state !== 'set').length,
      today: designs.filter(design => design.changed_today).length, stale: designs.filter(isStale).length,
      live: designs.filter(design => design.web.some(item => item.published)).length }
  }, [data])
  // Boxes, each with the designs this filter shows. Typing a price leaves this list as it is (so one keystroke
  // draws one design again), except under 已改未存, which lists what has been typed.
  const typed = filter === 'edited' ? drafts : undefined
  const groups = useMemo(() => {
    if (!data) return []
    return data.boxes.flatMap(box => {
      if (ip && box.ip !== ip) return []
      const boxHit = !needle || [box.name, box.full_name, box.sku, box.ip, box.brand].some(text => fold(text).includes(needle))
      const rows = (byBox.get(box.id) || []).filter(design =>
        (boxHit || fold(design.name).includes(needle) || fold(design.sku).includes(needle))
        && (kind === 'all' || design.secret === (kind === 'secret'))
        && (filter === 'all' || (filter === 'unset' && design.state !== 'set') || (filter === 'today' && design.changed_today)
          || (filter === 'stale' && isStale(design))
          || (filter === 'live' && design.web.some(item => item.published)) || (!!typed && design.id in typed)))
      return rows.length ? [{ box, rows }] : []
    })
  }, [data, byBox, needle, ip, kind, filter, typed])
  const visible = useMemo(() => groups.slice(0, shown), [groups, shown])
  const order = useMemo(() => visible.flatMap(group => group.rows), [visible])
  const ids = useMemo(() => new Set((data?.designs || []).map(design => design.sku.toUpperCase())), [data])
  // The rows keep the same callbacks while typing, so only the edited design draws again.
  const shownRef = useRef({ order, ids })
  shownRef.current = { order, ids }
  const ips = useMemo(() => {
    const counts = new Map<string, number>()
    for (const box of data?.boxes || []) if (box.ip) counts.set(box.ip, (counts.get(box.ip) || 0) + 1)
    return [...counts].sort((a, b) => a[0].localeCompare(b[0])).map(([value, count]) => ({ value, label: `${value} (${count})` }))
  }, [data])

  const type = useCallback((id: number, text: string) => setDrafts(current => {
    const next = { ...current }
    if (text.trim()) next[id] = text
    else delete next[id]
    return next
  }), [])
  const paste = useCallback((event: ClipboardEvent<HTMLInputElement>, id: number) => {
    const text = event.clipboardData.getData('text')
    if (!/[\n\t]/.test(text.trim())) return // one value: the input takes it as typed
    event.preventDefault()
    const { order, ids } = shownRef.current
    const { placed, missed, byId: matched } = placePaste(readPaste(text, ids), order, order.findIndex(row => row.id === id))
    setDrafts(current => ({ ...current, ...placed }))
    const count = Object.keys(placed).length
    message.info(`已粘贴 ${count} 个价格 · ${count} prices pasted${matched ? ' by POPCORE ID' : ' down the column'}`
      + (missed ? `. ${missed} ${matched ? 'name a design not shown here' : 'did not fit below'}: left out.` : '.'))
  }, [])
  const toggle = useCallback((rows: DesignPriceRow[], on: boolean) => setSelected(current => {
    const next = new Set(current)
    for (const row of rows) {
      if (on) next.add(row.id)
      else next.delete(row.id)
    }
    return next
  }), [])
  const chosen = () => order.filter(row => selected.has(row.id)).concat(
    (data?.designs || []).filter(row => selected.has(row.id) && !order.includes(row)))

  function applySet() {
    const cents = parseMoney(setTo)
    if (cents === null) { message.error('Type a price, such as 45.99'); return }
    const rows = chosen()
    setDrafts(current => ({ ...current, ...Object.fromEntries(rows.map(row => [row.id, plainMoney(cents)])) }))
    message.success(`${rows.length} 款设为 ${money(cents)} · ${rows.length} designs set to ${money(cents)}`)
  }
  function applyBy() {
    const amount = Number(by.trim().replace(/^\+/, '').replace(/[%$]/g, ''))
    if (!by.trim() || !Number.isFinite(amount) || amount === 0) { message.error(unit === '%' ? 'Type a percentage, such as 10 or -15' : 'Type an amount, such as 5 or -2.50'); return }
    const next: Record<number, string> = {}
    let skipped = 0
    for (const row of chosen()) {
      // From the price typed for it, else from POPCORE's price now.
      const from = edits[row.id]?.cents ?? row.price_cents
      const cents = from === null ? null : adjust(from, amount, unit)
      if (cents === null) skipped += 1
      else next[row.id] = plainMoney(cents)
    }
    setDrafts(current => ({ ...current, ...next }))
    const count = Object.keys(next).length
    message.success(`${count} 款已调整 · ${count} designs ${amount > 0 ? 'raised' : 'lowered'} by ${unit === '$' ? money(Math.round(Math.abs(amount) * 100)) : `${Math.abs(amount)}%`}`
      + (skipped ? `. ${skipped} left out: no price, or $0 or less.` : ''))
  }

  async function openReview() {
    const key = crypto.randomUUID()
    setReview({ key })
    try {
      setReview({ key, summary: await checkDesignPrices(changes) })
    } catch (cause) {
      setReview({ key, error: failure(cause) || 'Unable to check these prices. Try again.' })
    }
  }
  async function save() {
    if (!review?.summary) return
    setReview({ ...review, saving: true })
    try {
      const result = await saveDesignPrices(changes, review.key)
      message.success(`已保存 ${result.saved} 个价格 · ${result.saved} prices saved`)
      setReview(undefined)
      setDrafts({})
      setSelected(new Set())
      setAttempt(value => value + 1)
    } catch (cause) {
      setReview({ ...review, saving: false, error: failure(cause) || 'Nothing was saved. Try again.' })
    }
  }

  const header = <>
    <PageHeader title="产品" sub={`Products · 确认款价格 Design prices${data ? ` · ${data.designs.length} 款` : ''}`} />
    <ProductsTabs />
  </>
  if (error) return <div className="pc-dp">{header}
    <Alert role="alert" type="error" showIcon message={error} action={<Button onClick={() => setAttempt(value => value + 1)}>Retry</Button>} />
  </div>
  if (!data) return <div className="pc-dp">{header}<Skeleton active /></div>

  const link = linkText(data.website)
  const allShown = order.length > 0 && order.every(row => selected.has(row.id))
  const someShown = !allShown && order.some(row => selected.has(row.id))
  const chipCounts: Record<Filter, number> = { ...counts, edited: Object.keys(drafts).length }
  return <div className="pc-dp">
    {header}
    {link ? <Explain tone="notice">{link}</Explain>
      : <Explain>保存后一分钟内同步到网站 · Saved prices go to popcore.ca within a minute, big changes too: a design’s price needs no manager’s OK. Only a change that would end or restart a website sale waits for one on 网站 Website.</Explain>}

    <div className="pc-dp-tools">
      <Input allowClear prefix={<Icon name="search" size={16} />} placeholder="搜索产品或款式 Search boxes, designs, IDs" aria-label="Search designs"
        value={query} onChange={event => setQuery(event.target.value)} />
      <Select allowClear showSearch placeholder="全部 IP · All IPs" aria-label="IP" value={ip} options={ips}
        onChange={value => { setIp(value); setShown(PAGE) }} popupMatchSelectWidth={false} />
      <Segmented<Kind> aria-label="款式 Kind" value={kind} onChange={value => { setKind(value); setShown(PAGE) }}
        options={[{ value: 'all', label: '全部款' }, { value: 'regular', label: '常规 Regular' }, { value: 'secret', label: '隐藏 Secret' }]} />
    </div>
    {/* The filters carry the counts the four number cards used to show. */}
    <div className="pc-dp-chips" role="group" aria-label="Show">
      {filters.map(item => <button key={item.value} type="button" className="pc-chip" aria-pressed={filter === item.value}
        onClick={() => { setFilter(item.value); setShown(PAGE) }}>{item.zh} <span className="pc-desk-only">{item.en}</span> <b>{chipCounts[item.value]}</b></button>)}
    </div>

    {selected.size > 0 && <div className="pc-prod-selection pc-dp-bulk" role="group" aria-label="Change the selected designs">
      <span>已选 {selected.size} 款 · {selected.size} selected</span>
      <label>设为 Set to <Input size="small" aria-label="Set the selected to" placeholder="45.99" inputMode="decimal" value={setTo}
        onChange={event => setSetTo(event.target.value)} onPressEnter={applySet} /></label>
      <Button size="small" onClick={applySet}>应用 Apply</Button>
      <label>加减 Raise/lower <Input size="small" aria-label="Raise or lower the selected by" placeholder={unit === '%' ? '10 or -15' : '5 or -2.50'}
        inputMode="decimal" value={by} onChange={event => setBy(event.target.value)} onPressEnter={applyBy} /></label>
      <Segmented<'%' | '$'> size="small" aria-label="By" value={unit} onChange={setUnit} options={['%', '$']} />
      <Button size="small" onClick={applyBy}>应用 Apply</Button>
      <Button size="small" onClick={() => setSelected(new Set())}>取消选择 Clear</Button>
    </div>}

    <div className="pc-panel pc-dp-list">
      <div className={compact ? 'pc-dp-rows pc-dp-compact' : 'pc-dp-rows'} role={compact ? undefined : 'table'} aria-label="确认款价格 Design prices">
        {!compact && <div className="pc-dp-head" role="row">
          <label className="pc-dp-pick" role="columnheader"><Tick label="Select every design shown" checked={allShown} some={someShown}
            onChange={on => toggle(order, on)} /></label>
          <span role="columnheader">款式 Design</span><span className="pc-dp-num" role="columnheader">现价 POPCORE</span>
          <span className="pc-dp-num" role="columnheader">网站 Website</span><span role="columnheader">新价 New price</span>
          <span role="columnheader">变化 Change</span>
        </div>}
        {visible.map(group => <BoxGroup key={group.box.id ?? 'none'} box={group.box} rows={group.rows} drafts={drafts}
          selected={selected} compact={compact} onType={type} onPaste={paste} onToggle={toggle} />)}
      </div>
      {!groups.length && <p className="pc-quiet">没有 · No designs match.</p>}
      {groups.length > shown && <Button type="link" onClick={() => setShown(value => value + PAGE)}>
        显示更多 Show {Math.min(PAGE, groups.length - shown)} more products ({groups.length - shown} not shown)</Button>}
    </div>

    <div className="pc-dp-save" role="region" aria-label="Unsaved prices">
      <span><strong>{changes.length} 处改动<span className="pc-desk-only"> · {changes.length} changes</span></strong>
        {invalid > 0 && <small className="pc-dp-out">{invalid} 不是价格<span className="pc-desk-only"> · {invalid} are not prices: fix or clear them</span></small>}
        {!invalid && changes.length > 0 && <small className="pc-desk-only">Nothing is saved until you review and save.</small>}</span>
      <Button disabled={!dirty} onClick={() => setDrafts({})}>清除 Clear</Button>
      <Button type="primary" disabled={!changes.length || invalid > 0} onClick={openReview}>检查并保存 Review &amp; save</Button>
    </div>

    <Modal open={!!review} width={720} title="确认价格 · Review the new prices" onCancel={() => !review?.saving && setReview(undefined)}
      okText={review?.summary ? `保存 Save ${review.summary.counts.changes}` : 'Save'} cancelText="返回修改 Back"
      okButtonProps={{ disabled: !review?.summary || !review.summary.counts.changes, loading: review?.saving }} onOk={save}>
      {review?.error && <Alert role="alert" type="error" showIcon message={review.error}
        action={<Button size="small" onClick={() => { setReview(undefined); setAttempt(value => value + 1) }}>Reload</Button>} />}
      {!review?.summary && !review?.error && <Skeleton active />}
      {review?.summary && <Summary summary={review.summary} />}
    </Modal>
  </div>
}

// A plain checkbox (antd's costs too much across hundreds of designs); `some` draws the dash.
function Tick({ label, checked, some, onChange }: { label: string; checked: boolean; some?: boolean; onChange: (on: boolean) => void }) {
  const box = useRef<HTMLInputElement>(null)
  useEffect(() => { if (box.current) box.current.indeterminate = !!some && !checked }, [some, checked])
  return <input ref={box} type="checkbox" aria-label={label} checked={checked} onChange={event => onChange(event.target.checked)} />
}

type RowActions = {
  onType: (id: number, text: string) => void
  onPaste: (event: ClipboardEvent<HTMLInputElement>, id: number) => void
  onToggle: (rows: DesignPriceRow[], on: boolean) => void
}

// One box and its designs. Boxes away from the screen are not laid out or painted (content-visibility, with the
// height they will have), and a box draws again only when one of its own designs was typed in or ticked.
const BoxGroup = memo(function BoxGroup({ box, rows, drafts, selected, compact, onType, onPaste, onToggle }: {
  box: DesignBox; rows: DesignPriceRow[]; drafts: Record<number, string>; selected: ReadonlySet<number>; compact: boolean
} & RowActions) {
  const all = rows.every(row => selected.has(row.id)), some = rows.some(row => selected.has(row.id))
  const secrets = rows.filter(row => row.secret), regular = rows.filter(row => !row.secret)
  const meta = [box.sku, compact ? null : box.ip, box.price_cents !== null ? `盒价 ${compact ? '' : 'Box '}${money(box.price_cents)}` : null,
    `${rows.length} 款`].filter(Boolean).join(' · ')
  return <div className="pc-dp-group" role={compact ? 'group' : 'rowgroup'} aria-label={compact ? box.name : undefined}
    style={{ '--pc-dp-n': rows.length } as CSSProperties}>
    <div className="pc-dp-box" role={compact ? undefined : 'row'}>
      <label className="pc-dp-pick" role={compact ? undefined : 'cell'}><Tick label={`Select every design of ${box.name}`} checked={all} some={some}
        onChange={on => onToggle(rows, on)} /></label>
      <div className="pc-dp-box-name" role={compact ? undefined : 'rowheader'}><strong>{box.name}</strong><small>{meta}</small></div>
      {secrets.length > 0 && regular.length > 0 && <div className="pc-dp-box-picks" role={compact ? undefined : 'cell'}>
        <button type="button" onClick={() => { onToggle(rows, false); onToggle(regular, true) }}>
          {compact ? `选常规 ${regular.length}` : `选常规 Regular (${regular.length})`}</button>
        <button type="button" onClick={() => { onToggle(rows, false); onToggle(secrets, true) }}>
          {compact ? `选隐藏 ${secrets.length}` : `选隐藏 Secret (${secrets.length})`}</button>
      </div>}
    </div>
    {rows.map(row => <DesignRow key={row.id} row={row} boxCents={box.price_cents} draft={drafts[row.id]} picked={selected.has(row.id)}
      compact={compact} onType={onType} onPaste={onPaste} onToggle={onToggle} />)}
  </div>
}, (before, after) => before.box === after.box && before.compact === after.compact && before.rows.length === after.rows.length
  && before.onType === after.onType && before.onPaste === after.onPaste && before.onToggle === after.onToggle
  && before.rows.every((row, index) => row === after.rows[index] && before.drafts[row.id] === after.drafts[row.id]
    && before.selected.has(row.id) === after.selected.has(row.id)))

// One design. Compact (phones first): tick · name over one small line · the price box, and under it when the price
// was last set, which gives way to the hint once a price is typed. Wide: the same facts in columns, one line tall.
const DesignRow = memo(function DesignRow({ row, boxCents, draft, picked, compact, onType, onPaste, onToggle }: {
  row: DesignPriceRow; boxCents: number | null; draft: string | undefined; picked: boolean; compact: boolean
} & RowActions) {
  const edit = draft === undefined ? undefined : editOf(draft), note = hint(row, edit), when = lastSet(row)
  const cell = compact ? undefined : 'cell'
  const tick = <label className="pc-dp-pick" role={cell}><Tick label={`Select ${row.name}`} checked={picked} onChange={on => onToggle([row], on)} /></label>
  const name = <strong>{row.name}{row.secret && <span className="pc-prod-secret">隐藏</span>}</strong>
  const price = <input className="pc-dp-price" type="text" inputMode="decimal" autoComplete="off" aria-label={`New price for ${row.sku} ${row.name}`}
    placeholder={money(row.price_cents) || '$'} aria-invalid={edit?.invalid || undefined} value={draft ?? ''}
    onChange={event => onType(row.id, event.target.value)} onPaste={event => onPaste(event, row.id)} />
  const tone = note?.tone ? `pc-dp-${note.tone}` : undefined
  const className = draft === undefined ? 'pc-dp-row' : 'pc-dp-row pc-dp-edited'
  if (compact) return <div className={className}>
    {tick}
    <div className="pc-dp-design">{name}
      <small>{row.sku} · <span className={row.state === 'elsewhere' ? 'pc-dp-warn' : undefined}>{shortNote(row, boxCents, !!edit)}</span>
        {shortWeb(row).map(text => ` · ${text}`)}</small></div>
    <div className="pc-dp-input">{price}{note || !when ? <small className={tone} aria-live="polite">{note?.zh}</small>
      : <small className={when.stale ? 'pc-dp-warn' : undefined}>{when.zh}</small>}</div>
  </div>
  return <div className={className} role="row">
    {tick}
    <div className="pc-dp-design" role="cell">{name}<small>{row.sku}</small></div>
    <div className="pc-dp-num pc-dp-popcore" role="cell"><small className={row.state === 'elsewhere' || when?.stale ? 'pc-dp-warn' : undefined} title={when?.title}>{popcoreNote(row, boxCents, when)}</small>
      <strong>{money(row.price_cents) || '—'}</strong></div>
    <div className="pc-dp-num pc-dp-web" role="cell">{row.web.length ? row.web.map(item => <span key={item.wc_id}>
      <small>{item.published ? '在售 Live' : '草稿 Draft'}{item.sale_cents !== null ? ` · sale ${money(item.sale_cents)}` : ''}</small>
      <strong>{money(item.regular_cents) || '无价 No price'}</strong></span>)
      : <small>不在网站 · Not on the website</small>}</div>
    <div className="pc-dp-input" role="cell">{price}</div>
    <div className="pc-dp-hint" role="cell">{note && <small className={tone}>{note.en ? `${note.zh} · ${note.en}` : note.zh}</small>}</div>
  </div>
})

// The summary before saving: the server applies the change, judges it as the website sync will, and undoes it.
function Summary({ summary }: { summary: DesignPriceSummary }) {
  const { counts } = summary
  const held = summary.changes.filter(change => change.website.some(item => item.state === 'held'))
  const first = summary.changes.filter(change => !held.includes(change) && change.website.some(item => item.first && item.state !== 'same'))
  const offline = summary.changes.filter(change => !change.website.length)
  const rest = summary.changes.filter(change => !held.includes(change) && !first.includes(change) && !offline.includes(change))
  const line = (change: DesignPriceSummary['changes'][number]) => <li key={change.product_id}>
    <strong>{change.sku} {change.box_name ? `${change.box_name} · ` : ''}{change.name}</strong>
    <small>POPCORE {money(change.old_cents) || 'no price'}{change.first ? (change.old_cents !== null && change.old_cents === change.box_cents
      ? ' (box price, not its own)' : ' (never set)') : ''} → {money(change.new_cents)}
      {change.website.map(item => ` · ${effectText(item)}`).join('')}</small>
  </li>
  const link = linkText(summary.website)
  return <div className="pc-dp-summary">
    <div className="pc-figures pc-figures-4">
      <div><span>改价 Changes</span><strong>{counts.changes}</strong><small>{counts.first} never had a price of their own</small></div>
      <div><span>首次定价 First prices</span><strong>{first.length}</strong><small>No OK needed</small></div>
      <div><span>直接同步 Go to popcore.ca</span><strong>{counts.send + counts.daily}</strong><small>{counts.same ? `${counts.same} already match` : 'With the next write'}</small></div>
      <div><span>等经理确认 Wait for an OK</span><strong className={counts.held ? 'pc-figure-warn' : undefined}>{counts.held}</strong><small>On 网站 Website</small></div>
    </div>
    {link && <p className="pc-notice">{link}</p>}
    {held.length > 0 && <section><h3>等经理确认 · Wait for a manager’s OK <small>a website sale would end or start again</small></h3><ul>{held.map(line)}</ul></section>}
    {first.length > 0 && <section><h3>首次定价 · First prices <small>the website had only the box’s price, a draft’s price, or none</small></h3><ul>{first.map(line)}</ul></section>}
    {rest.length > 0 && <section><h3>其他改动 · Other changes</h3><ul>{rest.map(line)}</ul></section>}
    {offline.length > 0 && <section><h3>不在网站 · Not on the website <small>POPCORE’s price only</small></h3><ul>{offline.map(line)}</ul></section>}
    <p className="pc-quiet">The new price is also POPCORE’s price for the design: what the shop charges and what stock value counts.</p>
  </div>
}
