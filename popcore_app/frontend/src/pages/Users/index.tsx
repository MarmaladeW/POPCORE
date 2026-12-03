import { useState, useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react'
import {
  Popconfirm, ColorPicker, Form, Input, Select,
  Switch, message, Checkbox, Alert, DatePicker,
} from 'antd'
import dayjs from 'dayjs'
import { AlertTriangle, ChevronRight, Pipette, Plus, RefreshCw, Search } from 'lucide-react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth0 } from '@auth0/auth0-react'
import { useHasRole } from '../../auth/useRole'
import { useIsMobile } from '../../hooks/useIsMobile'
import PageHeader from '../../components/pc/PageHeader'
import Explain from '../../components/pc/Explain'
import './users.css'
import { EMPLOYEE_PALETTE } from '../../lib/palette'
import client from '../../api/client'
import { useAppStore } from '../../store'
import {
  getEmployeeStores,
  renameEmployee,
  setEmployeeColor,
  setEmployeeStatus,
  setEmployeeSchedulable,
  setEmployeeStores,
  type EmployeeStatus,
} from '../Schedule/scheduleApi'
import {
  isEyeDropperCancellation,
  normalizeEmployeeColor,
  pickScreenColor,
  persistEmployeeSetting,
  updateEmployeeSetting,
} from '../Schedule/employeeScheduling'
import { isRegularOn } from '../Schedule/monthlyDetail'
import RegularMark from '../Schedule/RegularMark'
import RankBadge from '../../components/pc/RankBadge'
import { POSITION_OPTIONS, positionBody, positionLabel, positionOf, rankInfo, withPosition } from '../../lib/ranks'
import { Button } from '@/components/ui/button'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from '@/components/ui/dialog'

interface User {
  id: string
  username: string
  role: string
  // 店长 … 培训员工 (owner, 2026-11-19); null for an admin, a viewer, or staff not given one yet.
  rank: string | null
  is_active: number
  created_at: string
  last_login: string
}

interface StoreGrants {
  stores: { id: number; code: string; name: string }[]
  grants: { auth0_sub: string; store_id: number }[]
}

type StoreGrantState = ReturnType<typeof useStoreGrants>

// One per-store grant list an admin edits here; each change saves at once.
function useStoreGrants(path: string, enabled: boolean, viewer: string | undefined, name: string, zh: string) {
  const [data, setData] = useState<StoreGrants>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  // The store whose tick is being saved: only that store's row shows as busy.
  const [savingStore, setSavingStore] = useState<number>()
  const request = useRef(0)
  const busy = useRef(false)

  async function load() {
    const current = ++request.current
    setData(undefined)
    setError('')
    try {
      const response = await client.get<StoreGrants>(path)
      if (current === request.current) setData(response.data)
    } catch (err: any) {
      if (current === request.current) setError(err?.response?.data?.error ?? `Unable to load ${name.toLowerCase()}.`)
    }
  }

  useEffect(() => {
    if (enabled) void load()
    return () => { ++request.current }
  }, [enabled, viewer]) // eslint-disable-line react-hooks/exhaustive-deps

  /** Saves one tick; true once the server took it. */
  async function change(subject: string, storeId: number, granted: boolean, quiet = false): Promise<boolean> {
    if (!enabled || !data || busy.current) return false
    busy.current = true
    setSaving(true)
    setSavingStore(storeId)
    const current = ++request.current
    const body = { auth0_sub: subject, store_id: storeId }
    try {
      if (granted) await client.post(path, body)
      else await client.delete(path, { data: body })
      if (current !== request.current) return false
      setData(previous => previous && ({ ...previous, grants: [
        ...previous.grants.filter(grant => grant.auth0_sub !== subject || grant.store_id !== storeId),
        ...(granted ? [body] : []),
      ] }))
      if (!quiet) message.success(`${zh} ${granted ? '已开启 · granted' : '已取消 · revoked'}`)
      return true
    } catch (err: any) {
      if (current !== request.current) return false
      message.error(err?.response?.data?.error ?? 'Could not confirm the access change. Reloading saved permissions.')
      await load()
      return false
    } finally {
      busy.current = false
      setSaving(false)
      setSavingStore(undefined)
    }
  }

  /** Grants the server gave along with another save (排班 gives 门店操作 at the same store). */
  function noteGranted(subject: string, storeIds: number[]) {
    setData(previous => previous && ({ ...previous, grants: [
      ...previous.grants.filter(grant => grant.auth0_sub !== subject || !storeIds.includes(grant.store_id)),
      ...storeIds.map(store_id => ({ auth0_sub: subject, store_id })),
    ] }))
  }

  return { data, error, saving, savingStore, load, change, noteGranted }
}

// 在这家店: one pick per store instead of a 排班 tick and a 门店操作 tick (owner, 2026-12-02, popcore-work#212).
// 排班 at a store includes 门店操作 there; 门店操作 alone stays possible.
type StorePick = 'none' | 'both' | 'ops'
const STORE_PICKS: { value: StorePick; zh: string; en: string }[] = [
  { value: 'none', zh: '不在', en: 'Not here' },
  { value: 'both', zh: '排班 + 操作', en: 'Schedule + operations' },
  { value: 'ops', zh: '只操作', en: 'Operations only' },
]

interface FutureShift {
  id: number
  date: string
  start_time: string
  end_time: string
  store_code: string
  store_name: string
}

// One picker (owner, 2026-11-19): a rank sets the rights, 店长/副店长 manager and the rest staff (lib/ranks.ts).

/** Full-spectrum picker with the curated calendar colors kept as shortcuts. */
function EmployeeColorPicker({ value, onChange, disabled = false }: {
  value: string
  onChange: (color: string) => void
  disabled?: boolean
}) {
  const [picking, setPicking] = useState(false)

  const handleScreenPick = async () => {
    type EyeDropperConstructor = new () => {
      open: () => Promise<{ sRGBHex: string }>
    }
    const EyeDropper = (window as typeof window & {
      EyeDropper?: EyeDropperConstructor
    }).EyeDropper

    if (!EyeDropper) {
      message.warning('此浏览器不支持屏幕取色，请使用最新版 Chrome 或 Edge')
      return
    }

    setPicking(true)
    try {
      const color = await pickScreenColor(() => new EyeDropper().open())
      onChange(color)
    } catch (error) {
      if (!isEyeDropperCancellation(error)) {
        message.error('屏幕取色失败，请重试')
      }
    } finally {
      setPicking(false)
    }
  }

  return (
    <div className="inline-flex items-center gap-1">
      <ColorPicker
        value={value || '#6366f1'}
        disabled={disabled || picking}
        disabledAlpha
        showText={(color) => normalizeEmployeeColor(color.toHexString())}
        presets={[{ label: '常用颜色 / Presets', colors: EMPLOYEE_PALETTE }]}
        onChangeComplete={(color) => onChange(normalizeEmployeeColor(color.toHexString()))}
      />
      <Button
        type="button"
        variant="outline"
        size="icon"
        className="h-9 w-9 shrink-0"
        disabled={disabled || picking}
        title="从屏幕取色 / Pick color from screen"
        aria-label="从屏幕取色 / Pick color from screen"
        onClick={handleScreenPick}
      >
        <Pipette className="h-3.5 w-3.5" />
      </Button>
    </div>
  )
}

interface EmpStoreEntry {
  empId:  number
  name:   string
  stores: string[]
  color:  string
  isSchedulable: number
  regularSince: string | null
  isTraining: boolean
}

interface StoreRow { code: string; name: string }

/** Delete confirmation listing the shifts still assigned from today on. Deleting keeps
 *  them on the schedule, so the manager can see what to reassign before confirming. */
function DeleteUserConfirm({ user, disabled, onConfirm }: {
  user: User
  disabled: boolean
  onConfirm: () => void
}) {
  const [shifts, setShifts] = useState<FutureShift[]>()
  const [error, setError] = useState('')
  const request = useRef(0)

  function loadShifts() {
    const current = ++request.current
    setShifts(undefined)
    setError('')
    client.get<{ shifts: FutureShift[] }>(`/users/${encodeURIComponent(user.id)}/future-shifts`)
      .then(r => { if (current === request.current) setShifts(r.data.shifts) })
      .catch((err: any) => {
        if (current === request.current) setError(err?.response?.data?.error ?? 'Could not load future shifts')
      })
  }

  const description = error ? <span role="alert">{error}</span>
    : !shifts ? <span>正在查看未来班次… Checking future shifts…</span>
    : !shifts.length ? <span>没有未来班次 · No future shifts are assigned.</span>
    : (
      <div className="pc-users-future-shifts">
        <p>这些班次会留在排班表上，请重新安排 · These shifts stay on the schedule so you can reassign them:</p>
        <ul aria-label={`${user.username} future shifts`}>
          {shifts.map(s => (
            <li key={s.id}>{s.date} · {s.store_code || '—'} · {s.start_time}–{s.end_time}</li>
          ))}
        </ul>
      </div>
    )

  return (
    <Popconfirm
      title={`删除用户 ${user.username}？`}
      description={description}
      // Anchored to the button's left edge: the detail's footer starts there.
      placement="topLeft"
      disabled={disabled}
      onOpenChange={open => { if (open) loadShifts() }}
      onConfirm={onConfirm}
      okButtonProps={{ danger: true, disabled: !shifts && !error }}
    >
      <Button variant="outline" className="pc-users-delete" disabled={disabled}>删除</Button>
    </Popconfirm>
  )
}

/** One person in the list: what you need to find them and spot what's off. */
function PersonRow({ user, entry, isSelf, selected, chevron, today, onSelect }: {
  user: User
  entry?: EmpStoreEntry
  isSelf: boolean
  selected: boolean
  chevron: boolean
  today: string
  onSelect: () => void
}) {
  const name = entry?.name || user.username
  // A 查看者 Viewer is the store computer's account (owner, 2026-11-24): it is never on the schedule.
  const viewer = user.role === 'viewer'
  const meta = [
    name !== user.username ? user.username : null,
    viewer ? '店铺电脑' : !entry ? '首次登录后排班' : entry.stores.length ? `排班 ${entry.stores.join(' ')}` : '未分配门店',
    user.is_active !== 1 ? '已停用' : null,
    !viewer && user.is_active === 1 && entry?.isSchedulable === 0 ? '不排班' : null,
    !user.last_login ? '从未登录' : null,
  ].filter(Boolean).join(' · ')
  return <li>
    <button type="button" className="pc-person" aria-current={selected || undefined} onClick={onSelect}
      data-off={user.is_active !== 1 || undefined}>
      <span className="pc-person-dot" style={entry ? { background: entry.color } : undefined} aria-hidden="true" />
      <span className="pc-person-main">
        <strong>{name}{isSelf && <span className="pc-users-me">我</span>}</strong>
        <small>{meta}</small>
      </span>
      <RankBadge rank={user.rank} />
      <span className="pc-role">{positionLabel(user)}</span>
      {chevron && <ChevronRight className="pc-person-chevron" aria-hidden="true" />}
    </button>
  </li>
}

// `fold`: a long hint keeps to one line, the rest behind 说明.
function Hint({ children, fold }: { children: ReactNode; fold?: boolean }) {
  return fold ? <Explain className="pc-ud-explain">{children}</Explain> : <p className="pc-ud-hint">{children}</p>
}

function Group({ zh, en, children, hint, fold }: { zh: string; en: string; children: ReactNode; hint?: ReactNode; fold?: boolean }) {
  return <section className="pc-ud-group" aria-label={`${zh} ${en}`}>
    <h3><span>{zh}</span> <small>{en}</small></h3>
    {children}
    {hint && <Hint fold={fold}>{hint}</Hint>}
  </section>
}

function Field({ label, en, children, hint, fold }: { label: string; en?: string; children: ReactNode; hint?: ReactNode; fold?: boolean }) {
  return <div className="pc-ud-row">
    <span className="pc-ud-label">{label}{en && <small>{en}</small>}</span>
    <div className="pc-ud-control">{children}{hint && <Hint fold={fold}>{hint}</Hint>}</div>
  </div>
}

/** Everything for one person, in four labelled groups. Each change saves on its own. */
function UserDetail({
  user, entry, isSelf, isMobile, showName, stores, operations, view, accessSaving, today,
  savingColor, savingSchedulable, savingStatus,
  onRename, onRole, onPassword, onToggleActive, onDelete,
  onStores, onStoresStale, onColor, onSchedulable, onStatus,
}: {
  user: User
  entry?: EmpStoreEntry
  isSelf: boolean
  isMobile: boolean
  /** Off on the phone page, whose top bar already carries the name. */
  showName: boolean
  stores: StoreRow[]
  operations: StoreGrantState
  view: StoreGrantState
  accessSaving: boolean
  today: string
  savingColor: boolean
  savingSchedulable: boolean
  savingStatus: boolean
  onRename: (name: string) => Promise<void>
  onRole: (role: string) => Promise<void>
  onPassword: (password: string) => Promise<boolean>
  onToggleActive: () => void
  onDelete: () => void
  /** Saves the person's 排班 stores; true once the server took it. */
  onStores: (codes: string[]) => Promise<boolean>
  /** Reads the 排班 stores again after a save was refused. */
  onStoresStale: () => void
  onColor: (color: string) => void
  onSchedulable: (enabled: boolean) => void
  onStatus: (status: EmployeeStatus, regularSince?: string) => void
}) {
  const name = entry?.name || user.username
  const [nameDraft, setNameDraft] = useState(entry?.name ?? '')
  const [savingName, setSavingName] = useState(false)
  const [roleSaving, setRoleSaving] = useState(false)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [password, setPassword] = useState('')
  const [savingPassword, setSavingPassword] = useState(false)
  // The store whose 在这家店 pick is being saved.
  const [picking, setPicking] = useState<string>()
  useEffect(() => { setNameDraft(entry?.name ?? '') }, [entry?.name, user.id])
  useEffect(() => { setPasswordOpen(false); setPassword('') }, [user.id])

  const nameDirty = !!entry && nameDraft.trim() !== '' && nameDraft.trim() !== entry.name
  async function saveName() {
    if (!nameDirty) return
    setSavingName(true)
    try { await onRename(nameDraft.trim()) } finally { setSavingName(false) }
  }
  async function saveRole(role: string) {
    setRoleSaving(true)
    try { await onRole(role) } finally { setRoleSaving(false) }
  }
  async function savePassword() {
    if (password.length < 8) { message.error('密码至少8位 · At least 8 characters'); return }
    setSavingPassword(true)
    try {
      if (await onPassword(password)) { setPasswordOpen(false); setPassword('') }
    } finally { setSavingPassword(false) }
  }

  const grantCell = (grants: StoreGrantState, code: string, label: string) => {
    if (!grants.data) return <span className="pc-ud-na" title={grants.error ? 'Access unavailable' : 'Loading access…'}>{grants.error ? '—' : '…'}</span>
    const store = grants.data.stores.find(s => s.code === code)
    if (!store) return <span className="pc-ud-na" title="Not configured for this store">—</span>
    return <Checkbox aria-label={`${user.username}: ${store.code} ${label}`} title={store.name}
      disabled={accessSaving}
      checked={grants.data.grants.some(grant => grant.auth0_sub === user.id && grant.store_id === store.id)}
      onChange={event => void grants.change(user.id, store.id, event.target.checked)} />
  }
  // 在这家店: 不在 / 排班 + 操作 / 只操作, read from the two saved lists and saved at once. Someone who has not signed
  // in yet has no schedule record, so only 不在 / 只操作; a store without inventory set up has no 门店操作 to give.
  // The mark on 排班 + 操作 is said in words under the table too: a phone has no hover to read it from.
  const anyMissing = !!entry && !!operations.data && operations.data.stores.some(store => entry.stores.includes(store.code)
    && !operations.data!.grants.some(grant => grant.auth0_sub === user.id && grant.store_id === store.id))
  const storePick = (code: string) => {
    if (!operations.data) return <span className="pc-ud-na" title={operations.error ? 'Access unavailable' : 'Loading access…'}>{operations.error ? '—' : '…'}</span>
    const store = operations.data.stores.find(s => s.code === code)
    if (!entry && !store) return <span className="pc-ud-na" title="该用户首次登录后才能分配门店">—</span>
    const scheduled = !!entry?.stores.includes(code)
    const operates = !!store && operations.data.grants.some(grant => grant.auth0_sub === user.id && grant.store_id === store.id)
    const value: StorePick = scheduled ? 'both' : operates ? 'ops' : 'none'
    // An older record: on the schedule here without 门店操作. Shown as 排班 + 操作 with a mark; a tap gives what is missing.
    const missing = scheduled && !!store && !operates
    async function pick(next: StorePick, zh: string) {
      if (picking || accessSaving || (next === value && !(missing && next === 'both'))) return
      setPicking(code)
      try {
        if (next === 'both') {
          // The server gives 门店操作 along with the schedule.
          if (!await onStores(scheduled ? entry!.stores : [...entry!.stores, code].sort())) return
        } else {
          // Schedule first: the server keeps the 门店操作 of someone still on this store's schedule.
          if (scheduled && !await onStores(entry!.stores.filter(other => other !== code))) return
          if (store && operates !== (next === 'ops') && !await operations.change(user.id, store.id, next === 'ops', true)) {
            onStoresStale()
            return
          }
        }
        message.success(`${code} ${zh} · 已保存 Saved`)
      } finally { setPicking(undefined) }
    }
    // Only this store's row shows as busy while it saves (its pick, or its 库存查看 tick). The buttons stay
    // focusable (aria-disabled, not disabled) so the keyboard keeps its place; pick() ignores a tap during any save.
    const viewStore = view.data?.stores.find(s => s.code === code)
    const busy = picking === code || (!!store && operations.savingStore === store.id)
      || (!!viewStore && view.savingStore === viewStore.id)
    const options = STORE_PICKS.filter(option => option.value === 'none' || (option.value === 'both' ? !!entry : !!store))
      .map(option => ({ ...option, zh: option.value === 'both' && !store ? '排班' : option.zh,
        en: option.value === 'both' && !store ? 'Schedule' : option.en }))
    // A radio group: one Tab stop (the chosen answer); arrow keys move to the next answer and choose it.
    function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
      const step = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1
        : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 0
      if (!step) return
      event.preventDefault()
      if (busy || picking || accessSaving) return
      const buttons = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="radio"]')]
      const from = buttons.indexOf(document.activeElement as HTMLButtonElement)
      const to = ((from < 0 ? options.findIndex(option => option.value === value) : from) + step + options.length) % options.length
      buttons[to]?.focus()
      void pick(options[to].value, options[to].zh)
    }
    return <div className="pc-ud-pick" role="radiogroup" aria-label={`${user.username}: ${code} 在这家店 At this store`}
      aria-busy={busy || undefined} onKeyDown={onKeyDown}>
      {options.map(option => {
        const warn = missing && option.value === 'both'
        const label = warn ? `${option.zh} ${option.en}：还没有门店操作，点一下补上 · Operations missing, tap to add` : `${option.zh} ${option.en}`
        return <button key={option.value} type="button" role="radio" aria-checked={value === option.value}
          tabIndex={value === option.value ? 0 : -1} aria-label={label} title={label} data-warn={warn || undefined}
          aria-disabled={busy || undefined} onClick={() => void pick(option.value, option.zh)}>
          {option.zh}{warn && <AlertTriangle aria-hidden="true" />}
        </button>
      })}
    </div>
  }
  // The store computer (查看者 Viewer, owner 2026-11-24): one tick per store gives its web orders (门店操作权限) and its
  // stock to look at (库存查看) together. Half ticked when only one of the two is saved.
  const storeComputerCell = (code: string) => {
    if (!operations.data || !view.data) {
      const failed = operations.error || view.error
      return <span className="pc-ud-na" title={failed ? 'Access unavailable' : 'Loading access…'}>{failed ? '—' : '…'}</span>
    }
    const opsStore = operations.data.stores.find(s => s.code === code), viewStore = view.data.stores.find(s => s.code === code)
    if (!opsStore || !viewStore) return <span className="pc-ud-na" title="Not configured for this store">—</span>
    const ops = operations.data.grants.some(grant => grant.auth0_sub === user.id && grant.store_id === opsStore.id)
    const sees = view.data.grants.some(grant => grant.auth0_sub === user.id && grant.store_id === viewStore.id)
    async function tick(on: boolean) {
      if (ops !== on && !await operations.change(user.id, opsStore!.id, on, true)) return
      if (sees !== on && !await view.change(user.id, viewStore!.id, on, true)) return
      message.success(`${code} 店铺电脑 ${on ? '已勾选 · ticked' : '已取消 · cleared'}`)
    }
    return <Checkbox aria-label={`${user.username}: ${code} store computer`} title={opsStore.name} disabled={accessSaving}
      checked={ops && sees} indeterminate={ops !== sees} onChange={event => void tick(event.target.checked)} />
  }
  const viewer = user.role === 'viewer'
  // Managers and admins always see stock, so only other roles are picked.
  const alwaysSeesStock = user.role === 'manager' || user.role === 'admin'
  const regularNow = isRegularOn(entry?.regularSince, today)
  const marks = <RankBadge rank={user.rank} />
  const rank = rankInfo(user.rank)

  return <div className="pc-ud">
    <header className="pc-ud-head">
      <span className="pc-person-dot pc-ud-dot" style={entry ? { background: entry.color } : undefined} aria-hidden="true" />
      <div className="pc-ud-title">
        {showName && <h2>{name}{isSelf && <span className="pc-users-me">我</span>}{marks}</h2>}
        <p>{!showName && marks}{user.username} · {positionLabel(user)} · {user.is_active === 1 ? '启用' : '已停用'}</p>
      </div>
    </header>

    <Group zh="资料" en="Profile">
      <Field label="显示名" en="Display name" hint={!entry ? undefined : viewer ? '网站订单备注里写的名字 · Written in web order notes'
        : '排班日历里显示的名字 · Shown on the schedule'}>
        {entry
          ? <div className="pc-ud-inline">
            <Input aria-label="显示名 Display name" value={nameDraft} maxLength={120} placeholder="e.g. Jessi"
              onChange={event => setNameDraft(event.target.value)} onPressEnter={() => void saveName()} />
            {nameDirty && <Button onClick={() => void saveName()} disabled={savingName}>保存</Button>}
          </div>
          : <span className="pc-ud-muted">首次登录后可设置 · After their first sign-in</span>}
      </Field>
      <Field label="职位" en="Position" fold hint={isSelf ? '不能修改自己的角色（防止失去管理员权限）'
        : '店长和副店长有经理权限，其他职位有店员权限；查看者是店铺电脑的账户，只能看 · 店长 and 副店长 have manager rights, the others staff rights; a viewer is the store computer and only looks'}>
        <Select aria-label="职位 Position" size={isMobile ? 'large' : 'middle'} value={positionOf(user)}
          placeholder={user.role === 'manager' ? '经理 · 选职位 Pick a position' : '店员 · 选职位 Pick a position'}
          disabled={isSelf || roleSaving} options={POSITION_OPTIONS} style={{ width: '100%', maxWidth: 280 }}
          getPopupContainer={trigger => trigger.parentElement!} onChange={value => void saveRole(String(value))} />
      </Field>
      {entry && !viewer && <Field label="颜色" en="Colour">
        <EmployeeColorPicker value={entry.color || '#6366f1'} disabled={savingColor} onChange={onColor} />
      </Field>}
      {entry && rank && rank.value !== 'trainee' && <Field label="转正日期" en="Regular since"
        hint={regularNow ? '从这天起，排班和月工时都标 正 · Marked 正 from this date in the schedule and monthly hours'
          : entry.regularSince ? `${entry.regularSince} 起标 正 · Marked 正 from ${entry.regularSince}`
            : '选转正那天，之后的班标 正 · Pick the day they became regular; shifts from then show 正'}>
        <div className="pc-ud-inline">
          <DatePicker aria-label="转正日期 Regular since" allowClear={false}
            value={entry.regularSince ? dayjs(entry.regularSince) : undefined} disabled={savingStatus}
            inputReadOnly={isMobile} getPopupContainer={trigger => trigger.parentElement!}
            onChange={value => value && onStatus('regular', value.format('YYYY-MM-DD'))} />
          {regularNow && <span className="pc-ud-state"><RegularMark since={entry.regularSince} />已转正</span>}
        </div>
      </Field>}
    </Group>

    {viewer ? <Group zh="门店" en="Stores" fold hint={<>
      勾选马上保存。店铺电脑：这个账户看这家店要准备的网站订单和库存，还有产品、图鉴和可疑人员；只能看，不排班。 ·
      Ticks save immediately. Store computer: this account sees the store's web orders to prepare and its stock, plus Products, the Dex and the watch list. It only looks and is never on the schedule.
    </>}>
      <table className="pc-ud-stores">
        <thead><tr>
          <th scope="col">门店</th>
          <th scope="col">店铺电脑<small>Store computer</small></th>
        </tr></thead>
        <tbody>{stores.map(store => <tr key={store.code}>
          <th scope="row"><b>{store.code}</b><small>{store.name !== store.code ? store.name : ''}</small></th>
          <td>{storeComputerCell(store.code)}</td>
        </tr>)}</tbody>
      </table>
    </Group> : <Group zh="门店" en="Stores"
      hint={`${anyMissing ? '带三角的店：排了班但还没有门店操作，点一下补上。' : ''}排班的店自动有门店操作；只操作 = 不排班。库存查看另选。选了马上保存 · Saves at once.`}>
      {entry
        ? <Field label="参与排班" en="Can be scheduled">
          <span className="pc-ud-switch">
            <Switch aria-label="参与排班 Can be scheduled" checked={entry.isSchedulable !== 0} loading={savingSchedulable}
              onChange={onSchedulable} />
            <span>{entry.isSchedulable !== 0 ? '是' : '否'}</span>
          </span>
        </Field>
        : <p className="pc-ud-muted pc-ud-pad">排班设置在首次登录后出现 · Scheduling settings appear after their first sign-in.</p>}
      <table className="pc-ud-stores pc-ud-stores--pick">
        <thead><tr>
          <th scope="col">门店</th>
          <th scope="col">在这家店<small>At this store</small></th>
          <th scope="col">库存查看<small>Inventory view</small></th>
        </tr></thead>
        <tbody>{stores.map(store => <tr key={store.code}>
          <th scope="row"><b>{store.code}</b><small>{store.name !== store.code ? store.name : ''}</small></th>
          <td>{storePick(store.code)}</td>
          <td>{alwaysSeesStock ? <span className="pc-ud-na">总是可见 Always</span> : grantCell(view, store.code, 'inventory view')}</td>
        </tr>)}</tbody>
      </table>
    </Group>}

    <Group zh="账户" en="Account">
      <Field label="账户" en="Sign-in" hint={isSelf ? '不能停用自己的账户' : undefined}>
        <span className="pc-ud-switch">
          <Switch aria-label="账户启用 Account enabled" checked={user.is_active === 1} disabled={isSelf} onChange={onToggleActive} />
          <span>{user.is_active === 1 ? '启用' : '停用'}</span>
        </span>
      </Field>
      <Field label="密码" en="Password">
        {passwordOpen
          ? <div className="pc-ud-inline">
            <Input.Password aria-label="新密码 New password" autoFocus value={password} placeholder="至少8位 · At least 8"
              onChange={event => setPassword(event.target.value)} onPressEnter={() => void savePassword()} />
            <Button onClick={() => void savePassword()} disabled={savingPassword}>保存</Button>
            <Button variant="ghost" onClick={() => { setPasswordOpen(false); setPassword('') }}>取消</Button>
          </div>
          : <Button variant="outline" onClick={() => setPasswordOpen(true)}>重设密码 Reset password</Button>}
      </Field>
      <Field label="最后登录" en="Last sign-in">
        <span className={user.last_login ? undefined : 'pc-ud-muted'}>{user.last_login ? user.last_login.slice(0, 16) : '从未 · Never'}</span>
      </Field>
      <Field label="创建" en="Created">
        <span>{user.created_at ? user.created_at.slice(0, 16) : '—'}</span>
      </Field>
    </Group>

    <footer className="pc-ud-foot">
      <DeleteUserConfirm user={user} disabled={isSelf} onConfirm={onDelete} />
      <span className="pc-ud-hint">删除后，未来的班次会留在排班表上 · Their future shifts stay on the schedule.</span>
    </footer>
  </div>
}

export default function UsersPage() {
  const isAdmin   = useHasRole('admin')
  const { user: me } = useAuth0()
  const isMobile  = useIsMobile()
  const navigate  = useNavigate()
  const [params, setParams] = useSearchParams()
  const { stores: allStores } = useAppStore()

  const [users, setUsers]     = useState<User[]>([])
  const [loading, setLoading] = useState(false)
  const [loaded, setLoaded]   = useState(false)
  const [query, setQuery]     = useState('')
  const [modalOpen, setModalOpen] = useState(false)
  const [form] = Form.useForm()
  const colorRequests = useRef(new Set<string>())
  const schedulableRequests = useRef(new Set<string>())
  const statusRequests = useRef(new Set<string>())
  const [savingColors, setSavingColors] = useState<Record<string, boolean>>({})
  const [savingSchedulable, setSavingSchedulable] = useState<Record<string, boolean>>({})
  const [savingStatus, setSavingStatus] = useState<Record<string, boolean>>({})
  const today = dayjs().format('YYYY-MM-DD')

  // Map: auth0_id → { empId, stores[] }
  const [empStoreMap, setEmpStoreMap] = useState<Record<string, EmpStoreEntry>>({})
  // Per-store grants an admin ticks: 门店操作权限 and 库存查看 (owner, 2026-11-01).
  const operations = useStoreGrants('/inventory/access', isAdmin, me?.sub, 'Store operations access', '门店操作')
  const view = useStoreGrants('/inventory/viewers', isAdmin, me?.sub, 'Inventory view', '库存查看')
  const accessSaving = operations.saving || view.saving
  const accessError = operations.error || view.error
  function loadAccess() { void operations.load(); void view.load() }

  function load() {
    if (!isAdmin) return
    setLoading(true)
    client.get('/users')
      .then(r => setUsers(r.data))
      .catch((err: any) => {
        message.error(err?.response?.data?.error ?? '加载用户列表失败')
      })
      .finally(() => { setLoading(false); setLoaded(true) })
  }

  function loadStores() {
    getEmployeeStores()
      .then(data => {
        const m: Record<string, EmpStoreEntry> = {}
        data.forEach(e => {
          m[e.auth0_id] = {
            empId: e.employee_id, name: e.name || '',
            stores: e.stores, color: e.color || '#6366f1',
            isSchedulable: e.is_schedulable ?? 1,
            regularSince: e.regular_since ?? null,
            isTraining: !!e.is_training,
          }
        })
        setEmpStoreMap(m)
      })
      .catch(() => {}) // non-fatal
  }

  useEffect(() => {
    load()
    loadStores()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAdmin])

  function openNew() {
    form.resetFields(); setModalOpen(true)
  }

  async function handleCreate() {
    try {
      const { role: position, ...vals } = await form.validateFields()
      const resp = await client.post('/users', { ...vals, ...withPosition({ role: 'viewer' }, position) })
      if (resp.data?.warning) {
        message.warning(resp.data.warning, 6)
      } else {
        message.success('用户已创建')
      }
      setModalOpen(false)
      load()
      loadStores()
    } catch (err: any) {
      if (err?.errorFields) return
      message.error(err?.response?.data?.error ?? '操作失败')
    }
  }

  async function renameUser(u: User, name: string) {
    const entry = empStoreMap[u.id]
    if (!entry) return
    try {
      // Display name lives in the local employees table (shown on the schedule), not in Auth0.
      await renameEmployee(entry.empId, name)
      setEmpStoreMap(prev => updateEmployeeSetting(prev, u.id, { name }))
      message.success('显示名已保存')
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '显示名保存失败')
    }
  }

  async function changeRole(u: User, value: string) {
    // Changing your own role is blocked server-side (it would lock you out of this page).
    if (me?.sub === u.id || value === positionOf(u)) return
    try {
      await client.patch(`/users/${encodeURIComponent(u.id)}`, positionBody(value))
      const next = withPosition(u, value)
      setUsers(prev => prev.map(row => row.id === u.id ? next : row))
      loadStores()  // 培训员工 and 转正 follow the rank
      message.success(`职位已改为 ${positionLabel(next)}`)
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '角色更新失败')
    }
  }

  async function changePassword(u: User, password: string) {
    try {
      await client.patch(`/users/${encodeURIComponent(u.id)}`, { password })
      message.success('密码已更新')
      return true
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '密码更新失败')
      return false
    }
  }

  async function toggleActive(u: User) {
    try {
      await client.patch(`/users/${encodeURIComponent(u.id)}`, { is_active: u.is_active ? 0 : 1 })
      load()
      loadStores() // blocking also deactivates the employee record
    } catch {
      message.error('操作失败')
    }
  }

  async function deleteUser(u: User) {
    try {
      await client.delete(`/users/${encodeURIComponent(u.id)}`)
      message.success('已删除')
      if (selectedId === u.id) closeDetail()
      load()
      loadStores()
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '删除失败')
    }
  }

  async function handleStoreChange(auth0Id: string, newCodes: string[]) {
    const entry = empStoreMap[auth0Id]
    if (!entry) return false
    const previous = entry.stores
    try {
      const saved = await persistEmployeeSetting({
        optimistic: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, { stores: newCodes })),
        persist: () => setEmployeeStores(entry.empId, newCodes),
        rollback: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, { stores: previous })),
      })
      // 排班 gives 门店操作 at the same store: show what the server granted.
      operations.noteGranted(auth0Id, saved.operations_store_ids ?? [])
      return true
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '门店分配失败')
      return false
    }
  }

  async function handleEmpColorChange(auth0Id: string, color: string) {
    const entry = empStoreMap[auth0Id]
    if (!entry || colorRequests.current.has(auth0Id)) return
    const previousColor = entry.color
    const normalized = normalizeEmployeeColor(color)
    colorRequests.current.add(auth0Id)
    setSavingColors(prev => ({ ...prev, [auth0Id]: true }))
    try {
      await persistEmployeeSetting({
        optimistic: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, {
          color: normalized,
        })),
        persist: () => setEmployeeColor(entry.empId, normalized),
        rollback: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, {
          color: previousColor,
        })),
      })
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '颜色更新失败')
    } finally {
      colorRequests.current.delete(auth0Id)
      setSavingColors(prev => ({ ...prev, [auth0Id]: false }))
    }
  }

  async function handleSchedulableChange(auth0Id: string, enabled: boolean) {
    const entry = empStoreMap[auth0Id]
    if (!entry || schedulableRequests.current.has(auth0Id)) return
    const previous = entry.isSchedulable
    schedulableRequests.current.add(auth0Id)
    setSavingSchedulable(prev => ({ ...prev, [auth0Id]: true }))
    try {
      await persistEmployeeSetting({
        optimistic: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, {
          isSchedulable: enabled ? 1 : 0,
        })),
        persist: () => setEmployeeSchedulable(entry.empId, enabled),
        rollback: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, {
          isSchedulable: previous,
        })),
      })
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '排班设置更新失败')
    } finally {
      schedulableRequests.current.delete(auth0Id)
      setSavingSchedulable(prev => ({ ...prev, [auth0Id]: false }))
    }
  }

  async function handleStatusChange(auth0Id: string, status: EmployeeStatus, regularSince?: string) {
    const entry = empStoreMap[auth0Id]
    if (!entry || statusRequests.current.has(auth0Id)) return
    const previous = { isTraining: entry.isTraining, regularSince: entry.regularSince }
    statusRequests.current.add(auth0Id)
    setSavingStatus(prev => ({ ...prev, [auth0Id]: true }))
    try {
      await persistEmployeeSetting({
        optimistic: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, {
          isTraining: status === 'training', regularSince: status === 'regular' ? regularSince ?? null : null,
        })),
        persist: () => setEmployeeStatus(entry.empId, status, regularSince),
        rollback: () => setEmpStoreMap(prev => updateEmployeeSetting(prev, auth0Id, previous)),
      })
      message.success(status === 'regular' ? `转正日期已保存 · ${regularSince}` : status === 'training' ? '已设为培训中' : '状态已清除')
    } catch (err: any) {
      message.error(err?.response?.data?.error ?? '状态保存失败')
    } finally {
      statusRequests.current.delete(auth0Id)
      setSavingStatus(prev => ({ ...prev, [auth0Id]: false }))
    }
  }

  // Store rows for the detail grid: every real store, plus any store a grant list knows about.
  const storeRows: StoreRow[] = allStores
    .filter(s => s.code !== 'ALL')
    .map(s => ({ code: s.code, name: s.name || s.code }))
  for (const s of [...(operations.data?.stores ?? []), ...(view.data?.stores ?? [])]) {
    if (!storeRows.some(row => row.code === s.code)) storeRows.push({ code: s.code, name: s.name || s.code })
  }

  // Enabled accounts first, in the server's order; stopped accounts sink to the bottom.
  const needle = query.trim().toLowerCase()
  const people = [...users]
    .sort((a, b) => (a.is_active === 1 ? 0 : 1) - (b.is_active === 1 ? 0 : 1))
    .filter(u => !needle || u.username.toLowerCase().includes(needle)
      || (empStoreMap[u.id]?.name ?? '').toLowerCase().includes(needle))

  const selectedId = params.get('employee')
  // Desktop always shows someone; the phone shows the list until a person is tapped.
  const selected = users.find(u => u.id === selectedId) ?? (isMobile ? undefined : people[0])

  function select(u: User) {
    setParams(prev => {
      const next = new URLSearchParams(prev)
      next.set('employee', u.id)
      return next
    }, { replace: !isMobile })
  }
  function closeDetail() {
    // Back to the list: undo the push when there is one, so the phone's back gesture stays in step.
    if ((window.history.state?.idx ?? 0) > 0) navigate(-1)
    else setParams(prev => { const next = new URLSearchParams(prev); next.delete('employee'); return next }, { replace: true })
  }

  if (!isAdmin) {
    return <span style={{ color: '#6b7280' }}>仅管理员可访问此页面</span>
  }

  const actions = <>
    <Button variant="outline" aria-label="刷新" disabled={accessSaving} onClick={() => { load(); loadStores(); void loadAccess() }}>
      <RefreshCw className="h-4 w-4 mr-1" />刷新
    </Button>
    <Button aria-label="新建用户" onClick={openNew}><Plus className="h-4 w-4 mr-1" />新建用户 New user</Button>
  </>
  const showDetailOnly = isMobile && !!selected
  const selectedName = selected ? (empStoreMap[selected.id]?.name || selected.username) : ''

  const header = showDetailOnly
    ? <PageHeader title={selectedName} sub="员工 Users" back={{ label: '员工', to: '/users' }} />
    : isMobile
      ? <PageHeader title="员工" sub={`Users · ${users.length} 个账户 · 只有管理员`} />
      : <PageHeader title="员工" sub={`Users · ${users.length} 个账户 · 只有管理员`} actions={actions} />

  const list = <section className="pc-users-list" aria-label="员工列表 People">
    <label className="pc-users-search">
      <Search className="h-4 w-4" aria-hidden="true" />
      <input type="search" value={query} onChange={event => setQuery(event.target.value)}
        placeholder="搜索员工 Search" aria-label="搜索员工 Search people" />
    </label>
    {loading && !loaded
      ? <ul className="pc-person-skeleton" aria-label="加载中 Loading">{[0, 1, 2, 3].map(i => <li key={i}><i /><span><b /><small /></span></li>)}</ul>
      : !people.length
        ? <p className="pc-users-empty">{users.length ? `没有叫 “${query.trim()}” 的员工 · No one matches` : '暂无用户 · No accounts yet. 新建用户 adds the first one.'}</p>
        : <ul>{people.map(u => <PersonRow key={u.id} user={u} entry={empStoreMap[u.id]} isSelf={me?.sub === u.id}
          selected={!isMobile && selected?.id === u.id} chevron={isMobile} today={today} onSelect={() => select(u)} />)}</ul>}
  </section>

  const detail = selected && <section className="pc-users-detail" aria-label={`${selectedName} 详情 Details`}>
    <UserDetail
      key={selected.id}
      user={selected}
      entry={empStoreMap[selected.id]}
      isSelf={me?.sub === selected.id}
      isMobile={isMobile}
      showName={!isMobile}
      stores={storeRows}
      operations={operations}
      view={view}
      accessSaving={accessSaving}
      today={today}
      savingColor={!!savingColors[selected.id]}
      savingSchedulable={!!savingSchedulable[selected.id]}
      savingStatus={!!savingStatus[selected.id]}
      onRename={name => renameUser(selected, name)}
      onRole={role => changeRole(selected, role)}
      onPassword={password => changePassword(selected, password)}
      onToggleActive={() => toggleActive(selected)}
      onDelete={() => deleteUser(selected)}
      onStores={codes => handleStoreChange(selected.id, codes)}
      onStoresStale={loadStores}
      onColor={color => handleEmpColorChange(selected.id, color)}
      onSchedulable={enabled => handleSchedulableChange(selected.id, enabled)}
      onStatus={(status, date) => handleStatusChange(selected.id, status, date)}
    />
  </section>

  return (
    <div className="pc-users">
      {header}
      {isMobile && !showDetailOnly && <div className="pc-users-actions">{actions}</div>}
      {accessError && <Alert type="error" showIcon message={accessError} style={{ marginBottom: 16 }}
        action={<Button variant="outline" disabled={accessSaving} onClick={() => void loadAccess()}>Retry access</Button>} />}

      {isMobile
        ? showDetailOnly ? detail : list
        : <div className="pc-users-layout">{list}{detail}</div>}

      <Dialog open={modalOpen} onOpenChange={(o) => !o && setModalOpen(false)}>
        <DialogContent style={{ maxWidth: 400 }}>
          <DialogHeader>
            <DialogTitle>新建用户</DialogTitle>
          </DialogHeader>

          <Form form={form} layout="vertical" size="small">
            <Form.Item
              name="username"
              label="用户名"
              rules={[{ required: true, message: '请输入用户名' }]}
            >
              <Input placeholder="登录用户名" />
            </Form.Item>
            <Form.Item
              name="role"
              label="职位 Position"
              rules={[{ required: true, message: '请选择职位' }]}
            >
              <Select
                options={POSITION_OPTIONS}
                getPopupContainer={(trigger) => trigger.parentElement!}
              />
            </Form.Item>
            <Form.Item
              name="password"
              label="密码"
              rules={[{ required: true, message: '请设置密码' }, { min: 8, message: '密码至少8位' }]}
              style={{ marginBottom: 0 }}
            >
              <Input.Password placeholder="至少8位" />
            </Form.Item>
          </Form>

          <DialogFooter>
            <Button variant="outline" onClick={() => setModalOpen(false)}>取消</Button>
            <Button onClick={handleCreate}>创建</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
