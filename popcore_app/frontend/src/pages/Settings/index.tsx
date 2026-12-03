import { useState, useEffect } from 'react'
import {
  Alert, Card, Tabs, TimePicker, InputNumber, Select, Input, Button,
  message, Typography, Space, Table, Popconfirm,
} from 'antd'
import type { TabsProps } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import dayjs from 'dayjs'
import { useNavigate } from 'react-router-dom'
import { useHasRole } from '../../auth/useRole'
import client from '../../api/client'
import WatcherSettings from './WatcherSettings'
import PunchPlaceSettings from './PunchPlaceSettings'
import PageHeader from '../../components/pc/PageHeader'
import { useIsMobile } from '../../hooks/useIsMobile'
import './settings.css'
import {
  DEFAULT_STORE_HOURS, hoursForStore, parseStoreOpenHours, parseStaffRequirements,
  parseShiftPresets, parsePositions,
  type PositionsMap, type ShiftPreset, type StaffRequirements, type StoreHoursMap,
} from '../Schedule/openHours'

const { Text } = Typography

const DAYS_OF_WEEK = [
  { value: 'Monday',    label: '周一 / Monday'    },
  { value: 'Tuesday',   label: '周二 / Tuesday'   },
  { value: 'Wednesday', label: '周三 / Wednesday' },
  { value: 'Thursday',  label: '周四 / Thursday'  },
  { value: 'Friday',    label: '周五 / Friday'    },
  { value: 'Saturday',  label: '周六 / Saturday'  },
  { value: 'Sunday',    label: '周日 / Sunday'    },
]

interface RawSettings {
  insight_generate_time:        string
  insight_high_price_threshold: string
  insight_dead_stock_days:      string
  insight_stockout_days:        string
  insight_velocity_ratio:       string
  report_weekly_day:            string
  report_weekly_time:           string
  report_monthly_day:           string
  report_monthly_time:          string
  report_quarterly_time:        string
  schedule_month_start_day?:    string
  schedule_required_staff?:     string
  schedule_open_hours?:         string
  schedule_shift_presets?:      string
  schedule_positions?:          string
  checkout_cny_per_cad?:        string
  staff_checkout?:              'clover' | 'all'
}

interface StoreRow {
  id:    number
  code:  string
  name:  string
  color: string
}

const ROW   = { display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12, marginBottom: 16 } as const
const LABEL: React.CSSProperties = { minWidth: 240, color: 'var(--text-primary)', fontSize: 14, flexShrink: 0 }
const INNER = { maxWidth: 680 } as const

export default function SettingsPage() {
  const isMobile = useIsMobile()
  const isAdmin  = useHasRole('admin')
  const navigate = useNavigate()

  // ── Settings load ────────────────────────────────────────────────────────
  const [settingsLoading, setSettingsLoading] = useState(true)
  // Saving needs a successful load: after a failed load the form holds defaults that would overwrite the real configuration.
  const [settingsLoaded, setSettingsLoaded] = useState(false)
  const [saving1, setSaving1] = useState(false)
  const [saving2, setSaving2] = useState(false)

  // ── Card 1: Insight settings ─────────────────────────────────────────────
  const [insightTime,   setInsightTime]   = useState<dayjs.Dayjs>(dayjs('02:00', 'HH:mm'))
  const [highPrice,     setHighPrice]     = useState<number>(100)
  const [deadStockDays, setDeadStockDays] = useState<number>(14)
  const [stockoutDays,  setStockoutDays]  = useState<number>(7)
  const [velocityRatio, setVelocityRatio] = useState<number>(2.0)

  // ── Card 2: Report schedule ───────────────────────────────────────────────
  const [weeklyDay,     setWeeklyDay]     = useState<string>('Monday')
  const [weeklyTime,    setWeeklyTime]    = useState<dayjs.Dayjs>(dayjs('08:00', 'HH:mm'))
  const [monthlyDay,    setMonthlyDay]    = useState<number>(1)
  const [monthlyTime,   setMonthlyTime]   = useState<dayjs.Dayjs>(dayjs('08:00', 'HH:mm'))
  const [quarterlyTime, setQuarterlyTime] = useState<dayjs.Dayjs>(dayjs('08:00', 'HH:mm'))

  // ── Scheduling tab ────────────────────────────────────────────────────────
  const [staffReqs,     setStaffReqs]     = useState<StaffRequirements>({})
  const [storeHours,    setStoreHours]    = useState<StoreHoursMap>(DEFAULT_STORE_HOURS)
  const [monthStartDay, setMonthStartDay] = useState<number>(4)
  const [shiftPresets,  setShiftPresets]  = useState<ShiftPreset[]>([])
  const [positions,     setPositions]     = useState<PositionsMap>({})
  const [saving3,       setSaving3]       = useState(false)
  const [cnyPerCad,     setCnyPerCad]     = useState('')
  const [savingCheckout,setSavingCheckout] = useState(false)
  const [staffCheckout, setStaffCheckout] = useState<'clover' | 'all'>('all')
  const [savingStaffCheckout, setSavingStaffCheckout] = useState(false)

  // ── Stores tab ────────────────────────────────────────────────────────────
  const [stores,        setStores]        = useState<StoreRow[]>([])
  const [storesLoading, setStoresLoading] = useState(true)
  const [storesLoaded,  setStoresLoaded]  = useState(false)
  const [newCode,       setNewCode]       = useState('')
  const [newName,       setNewName]       = useState('')
  const [adding,        setAdding]        = useState(false)

  useEffect(() => {
    if (!isAdmin) { navigate('/'); return }
    loadSettings()
    loadStores()
  }, [isAdmin, navigate]) // eslint-disable-line react-hooks/exhaustive-deps

  function loadSettings() {
    setSettingsLoading(true)
    client.get<RawSettings>('/settings')
      .then(r => {
        const s = r.data
        setInsightTime(dayjs(s.insight_generate_time || '02:00', 'HH:mm'))
        setHighPrice(Number(s.insight_high_price_threshold) || 100)
        setDeadStockDays(Number(s.insight_dead_stock_days)  || 14)
        setStockoutDays(Number(s.insight_stockout_days)     || 7)
        setVelocityRatio(Number(s.insight_velocity_ratio)   || 2.0)
        setWeeklyDay(s.report_weekly_day || 'Monday')
        setWeeklyTime(dayjs(s.report_weekly_time     || '08:00', 'HH:mm'))
        setMonthlyDay(Number(s.report_monthly_day)   || 1)
        setMonthlyTime(dayjs(s.report_monthly_time   || '08:00', 'HH:mm'))
        setQuarterlyTime(dayjs(s.report_quarterly_time || '08:00', 'HH:mm'))
        setStaffReqs(parseStaffRequirements(s.schedule_required_staff))
        setStoreHours(parseStoreOpenHours(s.schedule_open_hours))
        setMonthStartDay(Number(s.schedule_month_start_day) || 4)
        setShiftPresets(parseShiftPresets(s.schedule_shift_presets))
        setPositions(parsePositions(s.schedule_positions))
        setCnyPerCad(s.checkout_cny_per_cad || '')
        setStaffCheckout(s.staff_checkout === 'clover' ? 'clover' : 'all')
        setSettingsLoaded(true)
      })
      .catch(() => { setSettingsLoaded(false); message.error('加载设置失败 / Failed to load settings') })
      .finally(() => setSettingsLoading(false))
  }

  // Scheduling saves one entry per store: never save it from a store list that failed to load.
  function loadStores() {
    setStoresLoading(true)
    client.get<StoreRow[]>('/stores')
      .then(r => { setStores(r.data); setStoresLoaded(true) })
      .catch(() => { setStoresLoaded(false); message.error('加载门店失败 / Failed to load stores') })
      .finally(() => setStoresLoading(false))
  }

  async function addStore() {
    const code = newCode.trim().toUpperCase()
    const name = newName.trim()
    if (!code || !name) { message.warning('请填写门店代码和名称 / Enter code and name'); return }
    setAdding(true)
    try {
      await client.post('/stores', { code, name })
      setNewCode('')
      setNewName('')
      loadStores()
      message.success('门店已添加 / Store added')
    } catch (err: any) {
      message.error(err?._serverMessage ?? '添加失败 / Add failed')
    } finally {
      setAdding(false)
    }
  }

  async function deleteStore(storeId: number) {
    try {
      await client.delete(`/stores/${storeId}`)
      loadStores()
      message.success('门店已删除 / Store deleted')
    } catch (err: any) {
      message.error(err?._serverMessage ?? '删除失败 / Delete failed')
    }
  }

  async function saveInsight() {
    setSaving1(true)
    try {
      await client.put('/settings', {
        insight_generate_time:        insightTime.format('HH:mm'),
        insight_high_price_threshold: String(highPrice),
        insight_dead_stock_days:      String(deadStockDays),
        insight_stockout_days:        String(stockoutDays),
        insight_velocity_ratio:       String(velocityRatio),
      })
      message.success('设置已保存 / Settings saved')
    } catch {
      message.error('保存失败 / Save failed')
    } finally {
      setSaving1(false)
    }
  }

  async function saveReport() {
    setSaving2(true)
    try {
      await client.put('/settings', {
        report_weekly_day:     weeklyDay,
        report_weekly_time:    weeklyTime.format('HH:mm'),
        report_monthly_day:    String(monthlyDay),
        report_monthly_time:   monthlyTime.format('HH:mm'),
        report_quarterly_time: quarterlyTime.format('HH:mm'),
      })
      message.success('设置已保存 / Settings saved')
    } catch {
      message.error('保存失败 / Save failed')
    } finally {
      setSaving2(false)
    }
  }

  // 员工买单 (owner, 2026-11-20): staff checkout and 补录 wait for each store's Clover while the 日报 records sales.
  async function saveStaffCheckout(value: 'clover' | 'all') {
    setSavingStaffCheckout(true)
    try {
      await client.put('/settings', { staff_checkout: value })
      setStaffCheckout(value)
      message.success('已保存 Saved · 员工重新打开 app 后生效 staff see it after reopening the app')
    } catch (err: any) {
      message.error(err?._serverMessage ?? '保存失败 Save failed')
    } finally {
      setSavingStaffCheckout(false)
    }
  }

  async function saveCheckoutRate() {
    setSavingCheckout(true)
    try {
      await client.put('/settings', { checkout_cny_per_cad: cnyPerCad.trim() })
      setCnyPerCad(cnyPerCad.trim())
      message.success('CNY rate saved')
    } catch (err: any) {
      message.error(err?._serverMessage ?? 'Unable to save CNY rate')
    } finally {
      setSavingCheckout(false)
    }
  }

  function setStoreHour(
    code: string, dayType: 'weekday' | 'weekend', field: 'open' | 'close', v: dayjs.Dayjs | null,
  ) {
    if (!v) return
    setStoreHours(prev => {
      const base = hoursForStore(code, prev)
      return {
        ...prev,
        [code]: { ...base, [dayType]: { ...base[dayType], [field]: v.format('HH:mm') } },
      }
    })
  }

  async function changeStoreColor(storeId: number, color: string) {
    setStores(prev => prev.map(s => s.id === storeId ? { ...s, color } : s))
    try {
      await client.patch(`/stores/${storeId}/color`, { color })
    } catch (err: any) {
      message.error(err?._serverMessage ?? '颜色更新失败 / Color update failed')
      loadStores()
    }
  }

  function setStaffReq(code: string, field: 'weekday' | 'weekend', v: number | null) {
    setStaffReqs(prev => ({
      ...prev,
      [code]: {
        weekday: prev[code]?.weekday ?? 1,
        weekend: prev[code]?.weekend ?? 1,
        [field]: v ?? 1,
      },
    }))
  }

  async function saveScheduling() {
    setSaving3(true)
    try {
      const payload: StaffRequirements = {}
      const hoursPayload: StoreHoursMap = {}
      const positionsPayload: PositionsMap = {}
      stores.forEach(st => {
        payload[st.code] = {
          weekday: staffReqs[st.code]?.weekday ?? 1,
          weekend: staffReqs[st.code]?.weekend ?? 1,
        }
        hoursPayload[st.code] = hoursForStore(st.code, storeHours)
        const pos = (positions[st.code] ?? []).map(p => p.trim()).filter(Boolean)
        if (pos.length > 0) positionsPayload[st.code] = pos
      })
      const validPresets = shiftPresets
        .map(p => ({ ...p, label: p.label.trim() }))
        .filter(p => p.label && p.start && p.end && p.start < p.end)
      await client.put('/settings', {
        schedule_required_staff:  JSON.stringify(payload),
        schedule_open_hours:      JSON.stringify(hoursPayload),
        schedule_month_start_day: String(monthStartDay),
        schedule_shift_presets:   JSON.stringify(validPresets),
        schedule_positions:       JSON.stringify(positionsPayload),
      })
      setShiftPresets(validPresets)
      message.success('设置已保存 / Settings saved')
    } catch (err: any) {
      message.error(err?._serverMessage ?? '保存失败 / Save failed')
    } finally {
      setSaving3(false)
    }
  }

  function setPreset(idx: number, patch: Partial<ShiftPreset>) {
    setShiftPresets(prev => prev.map((p, i) => i === idx ? { ...p, ...patch } : p))
  }

  if (!isAdmin) return null
  const settingsFailed = !settingsLoading && !settingsLoaded
  const storesFailed   = !storesLoading && !storesLoaded

  // ── Store table columns ───────────────────────────────────────────────────
  const storeCols: ColumnsType<StoreRow> = [
    {
      title: '代码 / Code',
      dataIndex: 'code',
      width: 100,
      render: (v: string) => (
        <span style={{ fontWeight: 600, fontFamily: 'monospace', fontSize: 13 }}>{v}</span>
      ),
    },
    {
      title: '名称 / Name',
      dataIndex: 'name',
    },
    {
      title: '颜色 / Color',
      key: 'color',
      width: 90,
      align: 'center' as const,
      render: (_: unknown, row: StoreRow) => (
        <input
          type="color"
          value={row.color || '#6366f1'}
          onChange={e => changeStoreColor(row.id, e.target.value)}
          title={`更改 ${row.code} 的颜色 / Change color for ${row.code}`}
          style={{
            width: 26, height: 26, padding: 1,
            borderRadius: 6, border: '1px solid var(--line-hair)',
            cursor: 'pointer', background: 'none',
          }}
        />
      ),
    },
    {
      title: '操作 / Actions',
      key: 'actions',
      width: 100,
      render: (_: unknown, row: StoreRow) => (
        <Popconfirm
          title={`删除门店 ${row.code}？/ Delete store ${row.code}?`}
          description="此操作无法撤销。/ This cannot be undone."
          onConfirm={() => deleteStore(row.id)}
          okText="删除 / Delete"
          okButtonProps={{ danger: true }}
          cancelText="取消 / Cancel"
        >
          <Button size="small" danger>删除 / Delete</Button>
        </Popconfirm>
      ),
    },
  ]

  // ── Tab content ───────────────────────────────────────────────────────────
  const insightTab = (
    <div style={INNER}>
      <Card loading={settingsLoading}>
        <div style={ROW}>
          <span style={LABEL}>生成时间 / Generate Time</span>
          <TimePicker
            value={insightTime}
            onChange={v => v && setInsightTime(v)}
            format="HH:mm"
            minuteStep={15}
            allowClear={false}
          />
        </div>

        {/* FIX 1: narrow InputNumber + suffix as plain text */}
        <div style={ROW}>
          <span style={LABEL}>高价商品排除阈值 / High-price Threshold</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <InputNumber
              value={highPrice}
              onChange={v => setHighPrice(v ?? 100)}
              min={0}
              prefix="CA$"
              style={{ width: 120 }}
            />
            <Text style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
              以上商品不纳入洞察 / and above excluded
            </Text>
          </div>
        </div>

        <div style={ROW}>
          <span style={LABEL}>滞销预警天数 / Dead Stock Threshold</span>
          <InputNumber
            value={deadStockDays}
            onChange={v => setDeadStockDays(v ?? 14)}
            min={1}
            addonAfter="天 / days"
          />
        </div>

        <div style={ROW}>
          <span style={LABEL}>断货预警天数 / Stockout Risk Threshold</span>
          <InputNumber
            value={stockoutDays}
            onChange={v => setStockoutDays(v ?? 7)}
            min={1}
            addonAfter="天 / days"
          />
        </div>

        <div style={{ ...ROW, marginBottom: 20 }}>
          <span style={LABEL}>销量异动倍率 / Velocity Spike Ratio</span>
          <InputNumber
            value={velocityRatio}
            onChange={v => setVelocityRatio(v ?? 2.0)}
            min={1.0}
            step={0.1}
            precision={1}
            addonAfter="x"
          />
        </div>

        <Button type="primary" onClick={saveInsight} loading={saving1} disabled={!settingsLoaded}>
          保存 / Save
        </Button>
      </Card>
    </div>
  )

  const reportTab = (
    <div style={INNER}>
      <Card loading={settingsLoading}>
        <div style={ROW}>
          <span style={LABEL}>周报生成日 / Weekly Report Day</span>
          <Select
            value={weeklyDay}
            onChange={setWeeklyDay}
            options={DAYS_OF_WEEK}
            style={{ width: 210 }}
            getPopupContainer={t => t.parentElement!}
          />
        </div>

        <div style={ROW}>
          <span style={LABEL}>周报生成时间 / Weekly Report Time</span>
          <TimePicker
            value={weeklyTime}
            onChange={v => v && setWeeklyTime(v)}
            format="HH:mm"
            minuteStep={15}
            allowClear={false}
          />
        </div>

        <div style={ROW}>
          <span style={LABEL}>月报生成日 / Monthly Report Day</span>
          <InputNumber
            value={monthlyDay}
            onChange={v => setMonthlyDay(v ?? 1)}
            min={1}
            max={28}
            addonAfter="日 / day of month"
          />
        </div>

        <div style={ROW}>
          <span style={LABEL}>月报生成时间 / Monthly Report Time</span>
          <TimePicker
            value={monthlyTime}
            onChange={v => v && setMonthlyTime(v)}
            format="HH:mm"
            minuteStep={15}
            allowClear={false}
          />
        </div>

        <div style={{ ...ROW, marginBottom: 20 }}>
          <span style={LABEL}>季报生成时间 / Quarterly Report Time</span>
          <TimePicker
            value={quarterlyTime}
            onChange={v => v && setQuarterlyTime(v)}
            format="HH:mm"
            minuteStep={15}
            allowClear={false}
          />
        </div>

        <Space direction="vertical" size={8}>
          <Button type="primary" onClick={saveReport} loading={saving2} disabled={!settingsLoaded}>
            保存 / Save
          </Button>
          <Text type="secondary" style={{ fontSize: 12 }}>
            报表功能即将上线 / Reports coming soon
          </Text>
        </Space>
      </Card>
    </div>
  )

  const schedulingTab = (
    <div style={INNER}>
      <Card loading={settingsLoading || storesLoading}>
        <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 4, color: 'var(--text-primary)' }}>
          门店最低排班人数 / Minimum staff on shift
        </div>
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 16 }}>
          排班日历中人数不足的营业时间会标红 / Opening hours scheduled below these numbers show red in the schedule
        </Text>

        {stores.map(st => (
          <div key={st.id} style={ROW}>
            <span style={LABEL}>{st.name || st.code}（{st.code}）</span>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <InputNumber
                value={staffReqs[st.code]?.weekday ?? 1}
                onChange={v => setStaffReq(st.code, 'weekday', v)}
                min={0}
                max={20}
                addonBefore="周中 / weekday"
                style={{ width: 190 }}
              />
              <InputNumber
                value={staffReqs[st.code]?.weekend ?? 1}
                onChange={v => setStaffReq(st.code, 'weekend', v)}
                min={0}
                max={20}
                addonBefore="周末 / weekend"
                style={{ width: 190 }}
              />
            </div>
          </div>
        ))}

        <div style={{ fontWeight: 600, fontSize: 14, marginTop: 24, marginBottom: 4, color: 'var(--text-primary)' }}>
          营业时间 / Opening hours
        </div>
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 16 }}>
          每家门店独立设置，用于排班日历的灰色区域、缺人判断与班次预设 /
          Per store — drives the calendar shading, understaffing checks and shift presets
        </Text>

        {stores.map(st => {
          const h = hoursForStore(st.code, storeHours)
          return (
            <div key={st.id} style={ROW}>
              <span style={LABEL}>{st.name || st.code}（{st.code}）</span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>周中 / wk</Text>
                  <TimePicker
                    value={dayjs(h.weekday.open, 'HH:mm')}
                    onChange={v => setStoreHour(st.code, 'weekday', 'open', v)}
                    format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
                  />
                  <span style={{ color: 'var(--text-tertiary)' }}>–</span>
                  <TimePicker
                    value={dayjs(h.weekday.close, 'HH:mm')}
                    onChange={v => setStoreHour(st.code, 'weekday', 'close', v)}
                    format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
                  />
                </span>
                <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>周末 / wknd</Text>
                  <TimePicker
                    value={dayjs(h.weekend.open, 'HH:mm')}
                    onChange={v => setStoreHour(st.code, 'weekend', 'open', v)}
                    format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
                  />
                  <span style={{ color: 'var(--text-tertiary)' }}>–</span>
                  <TimePicker
                    value={dayjs(h.weekend.close, 'HH:mm')}
                    onChange={v => setStoreHour(st.code, 'weekend', 'close', v)}
                    format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
                  />
                </span>
              </div>
            </div>
          )
        })}

        <div style={{ fontWeight: 600, fontSize: 14, marginTop: 24, marginBottom: 4, color: 'var(--text-primary)' }}>
          自定义固定班次 / Custom fixed shift slots
        </div>
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 16 }}>
          除全天/半天外，排班窗口中可一键选择的固定时段（如 3-8 = 15:00–20:00）/
          Extra one-click slots in the shift dialog besides full/half days (e.g. "3-8" = 15:00–20:00)
        </Text>

        {shiftPresets.map((p, idx) => (
          <div key={idx} style={{ ...ROW, marginBottom: 10 }}>
            <Input
              placeholder="名称 / Label (e.g. 3-8)"
              value={p.label}
              onChange={e => setPreset(idx, { label: e.target.value })}
              style={{ width: 160 }}
              maxLength={40}
            />
            <TimePicker
              value={p.start ? dayjs(p.start, 'HH:mm') : null}
              onChange={v => v && setPreset(idx, { start: v.format('HH:mm') })}
              format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
            />
            <span style={{ color: 'var(--text-tertiary)' }}>–</span>
            <TimePicker
              value={p.end ? dayjs(p.end, 'HH:mm') : null}
              onChange={v => v && setPreset(idx, { end: v.format('HH:mm') })}
              format="HH:mm" minuteStep={30} allowClear={false} style={{ width: 88 }}
            />
            <Button
              danger
              size="small"
              onClick={() => setShiftPresets(prev => prev.filter((_, i) => i !== idx))}
            >
              删除 / Remove
            </Button>
          </div>
        ))}
        <Button
          size="small"
          onClick={() => setShiftPresets(prev => [...prev, { label: '', start: '15:00', end: '20:00' }])}
          style={{ marginBottom: 8 }}
        >
          + 添加班次 / Add slot
        </Button>

        <div style={{ fontWeight: 600, fontSize: 14, marginTop: 24, marginBottom: 4, color: 'var(--text-primary)' }}>
          店内岗位 / In-store positions
        </div>
        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 16 }}>
          每家门店自定义岗位（如市中心店：Front、Cashier、End），排班时可为员工选择岗位 /
          Per-store positions (e.g. Downtown: Front, Cashier, End) selectable when assigning a shift.
          输入后按回车添加 / Type a name and press Enter to add
        </Text>

        {stores.map(st => (
          <div key={st.id} style={ROW}>
            <span style={LABEL}>{st.name || st.code}（{st.code}）</span>
            <Select
              mode="tags"
              style={{ minWidth: 280, maxWidth: 420 }}
              placeholder="添加岗位 / Add positions"
              value={positions[st.code] ?? []}
              onChange={(vals: string[]) =>
                setPositions(prev => ({
                  ...prev,
                  [st.code]: vals.map(v => v.trim()).filter(Boolean).slice(0, 20),
                }))
              }
              tokenSeparators={[',']}
              getPopupContainer={t => t.parentElement!}
            />
          </div>
        ))}

        <div style={{ ...ROW, marginTop: 24, marginBottom: 20 }}>
          <span style={LABEL}>工资月起始日 / Wage month starts on day</span>
          <InputNumber
            value={monthStartDay}
            onChange={v => setMonthStartDay(v ?? 4)}
            min={1}
            max={28}
            addonAfter="日 / of month"
          />
        </div>

        <Button type="primary" onClick={saveScheduling} loading={saving3} disabled={!settingsLoaded || !storesLoaded}>
          保存 / Save
        </Button>
      </Card>
    </div>
  )

  const storesTab = (
    <div style={INNER}>
      <Card>
        <Table<StoreRow>
          rowKey="id"
          size="small"
          loading={storesLoading}
          dataSource={stores}
          columns={storeCols}
          pagination={false}
          style={{ marginBottom: 24 }}
        />

        {/* Add store form */}
        <div style={{ borderTop: '1px solid var(--line-hair)', paddingTop: 16 }}>
          <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 12, color: 'var(--text-primary)' }}>
            添加门店 / Add Store
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Input
              placeholder="代码 / Code (e.g. MK)"
              value={newCode}
              onChange={e => setNewCode(e.target.value.toUpperCase())}
              style={{ width: 160 }}
              maxLength={10}
              onPressEnter={addStore}
            />
            <Input
              placeholder="名称 / Name (e.g. Markham)"
              value={newName}
              onChange={e => setNewName(e.target.value)}
              style={{ width: 220 }}
              maxLength={64}
              onPressEnter={addStore}
            />
            <Button
              type="primary"
              onClick={addStore}
              loading={adding}
            >
              添加 / Add
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )

  const checkoutTab = (
    <div style={INNER}>
      <Card loading={settingsLoading} style={{ marginBottom: 16 }}>
        <label htmlFor="staff-checkout" style={{ display: 'block', fontWeight: 600, marginBottom: 8 }}>员工买单 Staff checkout</label>
        <Select id="staff-checkout" value={staffCheckout} onChange={saveStaffCheckout} loading={savingStaffCheckout}
          disabled={!settingsLoaded || savingStaffCheckout} style={{ width: '100%', maxWidth: 360 }} options={[
            { value: 'clover', label: '只在接上 Clover 的店 Only where Clover is connected' },
            { value: 'all', label: '所有店 Every store' },
          ]} />
        <p style={{ color: 'var(--text-secondary)', fontSize: 13, margin: '8px 0 0' }}>
          接上 Clover 之前，销售照常写日报：员工看不到 买单 和 补录，不会把同一笔销售减两次。经理和管理员一直可以用。
          Until a store's Clover is connected its sales come from the daily report, so staff don't see Checkout or Record sale there. Managers and admins always can.
        </p>
      </Card>
      <Card loading={settingsLoading}>
        <label htmlFor="checkout-cny-rate" style={{ display: 'block', fontWeight: 600, marginBottom: 8 }}>CNY per 1 CAD</label>
        <Input id="checkout-cny-rate" value={cnyPerCad} onChange={e => setCnyPerCad(e.target.value)}
          inputMode="decimal" maxLength={8} placeholder="For example, 5.20" style={{ maxWidth: 180 }} />
        <p style={{ color: 'var(--text-secondary)', fontSize: 13, margin: '8px 0 16px' }}>
          Used for WeChat Pay and Alipay collection guidance. Clover and POPCORE order totals stay in CAD. Leave blank to hide the CNY quote.
        </p>
        <Button type="primary" onClick={saveCheckoutRate} loading={savingCheckout} disabled={!settingsLoaded}>Save rate</Button>
      </Card>
    </div>
  )

  const tabs: TabsProps['items'] = [
    { key: 'insights',   label: '洞察 / Insights',   children: insightTab    },
    { key: 'reports',    label: '报表计划 / Reports',    children: reportTab     },
    { key: 'scheduling', label: '排班 / Scheduling', children: schedulingTab },
    { key: 'punch',      label: '打卡位置 / Punch-in', children: <PunchPlaceSettings /> },
    { key: 'checkout',   label: '买单 / Checkout', children: checkoutTab },
    { key: 'watcher',    label: '异常提醒 / Alerts', children: <WatcherSettings /> },
    { key: 'stores',     label: '门店 / Stores',     children: storesTab     },
  ]

  return (
    <div className="pc-settings">
      <PageHeader title="设置" sub="Settings · 只有管理员" />
      {(settingsFailed || storesFailed) && <Alert type="error" showIcon style={{ marginBottom: 16 }}
        message={settingsFailed
          ? '设置加载失败，暂不能保存 / Settings could not be loaded. Saving is disabled until they load.'
          : '门店加载失败，排班暂不能保存 / Stores could not be loaded. Scheduling cannot be saved until they load.'}
        action={<Button onClick={() => { if (settingsFailed) loadSettings(); if (storesFailed) loadStores() }}>重试 / Retry</Button>} />}
      {/* Groups as a list on the left on desktop (Figma Settings), tabs on top on phone. */}
      <Tabs className="pc-settings-tabs" items={tabs} tabPosition={isMobile ? 'top' : 'left'} />
    </div>
  )
}
