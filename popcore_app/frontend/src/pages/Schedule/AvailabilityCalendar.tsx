import { useEffect, useRef, useState } from 'react'
import { useAuth0 } from '@auth0/auth0-react'
import { Alert, Button, Input, Radio, Select, Space, Spin } from 'antd'
import dayjs from 'dayjs'
import { useAppStore } from '../../store'
import { getAvailabilityPeriod, getScheduleConfig, submitAvailabilityPeriod } from './scheduleApi'
import { DEFAULT_STORE_HOURS, hoursForStore, parseStoreOpenHours, presetTimes } from './openHours'
import { scheduleApiErrorMessage } from './employeeScheduling'
import { cycleStart, cycleDates, emptyDays, repeatFirstWeek, finishSubmission, type AvailabilityDraft } from './availabilityPeriod'

/** Full and half days take each date's own hours, so weekend halves split at 16:30. */
type HoursChoice = 'full' | 'first' | 'second' | 'custom'
const HOURS_CHOICES: { value: HoursChoice; label: string }[] = [
  { value: 'full', label: '全天' }, { value: 'first', label: '上半天' },
  { value: 'second', label: '下半天' }, { value: 'custom', label: '自己填' },
]

export default function AvailabilityCalendar() {
  const { stores, selectedStore, setSelectedStore, availabilityDrafts: drafts, setAvailabilityDrafts: setDrafts } = useAppStore()
  const { user } = useAuth0()
  const [period, setPeriod] = useState(() => cycleStart(dayjs().format('YYYY-MM-DD')))
  const storeCode = selectedStore?.code !== 'ALL' ? selectedStore?.code : undefined
  const scope = `${user?.sub}:${storeCode}:${period}`
  const draft = drafts[scope]
  const [selected, setSelected] = useState<string[]>([])
  const [status, setStatus] = useState<'available' | 'unavailable'>('available')
  const [hours, setHours] = useState<HoursChoice>('full')
  const [storeHours, setStoreHours] = useState(DEFAULT_STORE_HOURS)
  const [start, setStart] = useState('12:00')
  const [end, setEnd] = useState('22:00')
  const [notes, setNotes] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const draftCache = useRef(drafts)
  draftCache.current = drafts
  const dates = cycleDates(period)
  const openHours = hoursForStore(storeCode ?? '', storeHours)
  useEffect(() => {
    getScheduleConfig().then(cfg => setStoreHours(parseStoreOpenHours(cfg.schedule_open_hours))).catch(() => {})
  }, [])
  const completed = draft?.days.filter(day => day.status !== 'unset').length ?? 0
  useEffect(() => {
    setSelected([])
    if (!storeCode || draftCache.current[scope]) return
    let current = true
    getAvailabilityPeriod(period, storeCode).then(result => {
      if (!current) return
      const saved = new Map(result.days.map(day => [day.date, day]))
      setDrafts(previous => ({ ...previous, [scope]: {
        days: emptyDays(period).map(day => {
          const value = saved.get(day.date)
          return value ? { ...day, ...value, status: value.status ?? 'available' } : day
        }),
        version: result.version, submittedAt: result.submitted_at, dirty: false,
      } }))
      setErrors(previous => ({ ...previous, [scope]: '' }))
    }).catch(error => {
      if (current) setErrors(previous => ({ ...previous, [scope]: scheduleApiErrorMessage(error, 'Could not load availability.') }))
    })
    return () => { current = false }
  }, [period, storeCode, scope, reload])

  const update = (days: AvailabilityDraft[]) => {
    if (!draft) return
    setDrafts(previous => ({ ...previous, [scope]: { ...draft, days, dirty: true } }))
    setErrors(previous => ({ ...previous, [scope]: '' }))
  }
  const apply = () => {
    if (!draft) return
    if (status === 'available' && hours === 'custom' && (!/^\d{2}:\d{2}$/.test(start) || !/^\d{2}:\d{2}$/.test(end) || start >= end)) {
      setErrors(previous => ({ ...previous, [scope]: '时间不对：结束要晚于开始。' }))
      return
    }
    update(draft.days.map(day => {
      if (!selected.includes(day.date)) return day
      const times = hours === 'custom' ? { start, end } : presetTimes(day.date, openHours)[hours]
      return { ...day, status, start_time: status === 'available' ? times.start : '', end_time: status === 'available' ? times.end : '', notes }
    }))
    setSelected([])
  }
  const submit = async () => {
    if (!draft || !storeCode || completed !== 14 || busy) return
    setBusy(true)
    try {
      const saved = await submitAvailabilityPeriod({
        period_start: period, store_code: storeCode, version: draft.version,
        days: draft.days.map(day => ({ ...day, status: day.status as 'available' | 'unavailable' })),
      })
      setDrafts(previous => {
        const latest = finishSubmission(previous[scope], draft, saved)
        return latest ? { ...previous, [scope]: latest } : previous
      })
      setErrors(previous => ({ ...previous, [scope]: '' }))
      window.dispatchEvent(new Event('popcore:availability-submitted'))
    } catch (error) {
      setErrors(previous => ({ ...previous, [scope]: scheduleApiErrorMessage(error, '没交上。填的内容还在，请再提交一次。') }))
    } finally { setBusy(false) }
  }

  return <section aria-label="My biweekly availability">
    <div className="pc-page-actions">
      <Space wrap>
        <Button aria-label="Previous availability period" disabled={busy} onClick={() => setPeriod(dayjs(period).subtract(14, 'day').format('YYYY-MM-DD'))}>‹</Button>
        <strong>{dayjs(period).format('MMM D')} – {dayjs(dates[13]).format('MMM D, YYYY')}</strong>
        <Button aria-label="Next availability period" disabled={busy} onClick={() => setPeriod(dayjs(period).add(14, 'day').format('YYYY-MM-DD'))}>›</Button>
        <Button disabled={busy} onClick={() => setPeriod(cycleStart(dayjs().format('YYYY-MM-DD')))}>本期</Button>
      </Space>
      <label className="pc-availability-store">门店 <Select aria-label="Availability store" placeholder="选门店" value={storeCode} disabled={busy}
        style={{ minWidth: 160 }} options={stores.filter(store => store.code !== 'ALL').map(store => ({ value: store.code, label: store.name || store.code }))}
        onChange={code => { const store = stores.find(item => item.code === code); if (store) setSelectedStore(store) }} /></label>
    </div>
    <p className="text-muted-foreground">请在 {dayjs(period).subtract(3, 'day').format('M月D日')} 前提交。点日期，填能上的时间或标不行；已排的班不会变。</p>
    {!storeCode ? <Alert type="info" message="先选门店，再填可上时间。" /> : <>
      {errors[scope] && <Alert type="error" showIcon message={errors[scope]} action={<Button onClick={() => {
        setDrafts(previous => { const next = { ...previous }; delete next[scope]; return next })
        setErrors(previous => ({ ...previous, [scope]: '' })); setReload(value => value + 1)
      }} disabled={busy} aria-label={draft?.dirty ? 'Discard edits and reload' : 'Retry loading'}>{draft?.dirty ? '不要改动，重新加载' : '重试'}</Button>} />}
      {!draft ? !errors[scope] && <Spin aria-label="Loading availability" /> : <>
        <div className="pc-availability-grid" aria-label="Two-week availability calendar">
          {['一', '二', '三', '四', '五', '六', '日'].map(day => <div key={day} className="pc-availability-weekday">{day}</div>)}
          {draft.days.map(day => <button type="button" key={day.date} disabled={busy}
            className={`pc-availability-day pc-availability-${day.status}`}
            aria-pressed={selected.includes(day.date)}
            aria-label={`${dayjs(day.date).format('dddd, MMM D')}: ${day.status === 'unset' ? 'Not set' : day.status === 'unavailable' ? 'Unavailable' : `Available ${day.start_time}–${day.end_time}`}`}
            onClick={() => {
              if (selected.length === 0) {
                const presets = presetTimes(day.date, openHours)
                setStatus(day.status === 'unavailable' ? 'unavailable' : 'available'); setStart(day.start_time || '12:00'); setEnd(day.end_time || '22:00'); setNotes(day.notes)
                setHours(!day.start_time ? 'full' : (['full', 'first', 'second'] as const).find(key => presets[key].start === day.start_time && presets[key].end === day.end_time) ?? 'custom')
              }
              setSelected(previous => previous.includes(day.date) ? previous.filter(date => date !== day.date) : [...previous, day.date])
            }}>
            <strong>{dayjs(day.date).format('D')}{day.date.endsWith('-01') ? ` ${dayjs(day.date).format('MMM')}` : ''}</strong>
            <span>{day.status === 'unset' ? '未填' : day.status === 'unavailable' ? '不行' : '可以'}</span>
            {day.status === 'available' && <small>{day.start_time}–{day.end_time}</small>}
          </button>)}
        </div>
        <div className="pc-schedule-detail">
          <h4>{selected.length === 0 ? '先点上面的日期' : selected.length === 1 ? dayjs(selected[0]).format('M月D日') : `选了 ${selected.length} 天`}</h4>
          <div className="pc-availability-editor">
            <label>能不能上 <Select aria-label="Availability response" value={status} disabled={busy} onChange={setStatus} options={[{ value: 'available', label: '可以上' }, { value: 'unavailable', label: '不行' }]} /></label>
            {status === 'available' && <div>
              <Radio.Group aria-label="Available hours" optionType="button" buttonStyle="solid" size="small" className="pc-shift-types"
                value={hours} disabled={busy} onChange={event => setHours(event.target.value as HoursChoice)} options={HOURS_CHOICES} />
              {hours !== 'custom' && <small className="text-muted-foreground" style={{ display: 'block', marginTop: 4 }}>
                周一至周五 {presetTimes(dates[0], openHours)[hours].start}–{presetTimes(dates[0], openHours)[hours].end} · 周末 {presetTimes(dates[5], openHours)[hours].start}–{presetTimes(dates[5], openHours)[hours].end}
              </small>}
            </div>}
            {status === 'available' && hours === 'custom' && <>
              <label>从 <input aria-label="Available from" type="time" value={start} disabled={busy} onChange={event => setStart(event.target.value)} /></label>
              <label>到 <input aria-label="Available until" type="time" value={end} disabled={busy} onChange={event => setEnd(event.target.value)} /></label>
            </>}
            <label>备注（选填）<Input aria-label="Availability note" maxLength={1000} value={notes} disabled={busy} onChange={event => setNotes(event.target.value)} /></label>
            <Button type="primary" aria-label="Apply to selected dates" disabled={!selected.length || busy} onClick={apply}>填到选中的日期</Button>
          </div>
        </div>
        <div className="pc-schedule-footer">
          <span role="status">{draft.dirty ? `已填 ${completed}/14 天 · 改动还没提交` : draft.submittedAt ? `已提交 · ${dayjs(draft.submittedAt).format('M月D日 HH:mm')}` : `已填 ${completed}/14 天 · 还没提交`}</span>
          <Space wrap><Button aria-label="Repeat first week" disabled={busy} onClick={() => update(repeatFirstWeek(draft.days))}>第二周照第一周</Button>
            <Button type="primary" loading={busy} disabled={completed !== 14 || (!draft.dirty && !!draft.submittedAt)} aria-label={draft.submittedAt ? 'Resubmit two weeks' : 'Submit two weeks'} onClick={submit}>{draft.submittedAt ? '重新提交' : '提交两周'}</Button></Space>
        </div>
      </>}
    </>}
  </section>
}
