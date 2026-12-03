import type { ManagerWindow } from './managerWindow'
import client from '../../api/client'
import type { DetailShift } from './monthlyDetail'

// ── Types ─────────────────────────────────────────────────────────────────────

export interface Employee {
  id: number
  auth0_id: string
  name: string
  email: string
  is_active: number
  is_schedulable: number
  is_trainee?: number
  /** 转正 date (YYYY-MM-DD); shifts from it on are marked 正. */
  regular_since?: string | null
  /** 培训中: their shifts are marked 训 while it is on. */
  is_training?: number
  // 店长 … 培训员工 (owner, 2026-11-19; lib/ranks.ts).
  rank?: string | null
  created_at: string
}

export interface Availability {
  id: number
  employee_id: number
  date: string        // YYYY-MM-DD
  start_time: string  // HH:MM
  end_time: string    // HH:MM
  notes: string
  created_at: string
  updated_at: string
  // joined fields (all-avail endpoint)
  employee_name?: string
  auth0_id?: string
  store_code?: string
  status?: 'available' | 'unavailable'
  submitted_at?: string | null
  submission_version?: number
}

export interface AvailabilityPeriod {
  period_start: string
  period_end: string
  store_code: string
  version: number
  submitted_at: string | null
  days: Availability[]
}

export const getAvailabilityPeriod = (periodStart: string, storeCode: string) =>
  client.get<AvailabilityPeriod>('/schedule/availability/period', {
    params: { period_start: periodStart, store_code: storeCode },
  }).then(r => r.data)

export const submitAvailabilityPeriod = (data: {
  period_start: string; store_code: string; version: number
  days: { date: string; status: 'available' | 'unavailable'; start_time: string; end_time: string; notes: string }[]
}) => client.put<AvailabilityPeriod>('/schedule/availability/period', data).then(r => r.data)

export interface Shift {
  id: number
  employee_id: number
  date: string        // YYYY-MM-DD
  start_time: string  // HH:MM
  end_time: string    // HH:MM
  /** Recorded by a manager once the shift is worked; hours count to this time. */
  actual_end_time?: string | null
  assigned_by: string
  notes: string
  position?: string
  created_at: string
  updated_at: string
  // joined fields
  employee_name?: string
  auth0_id?: string
  is_trainee?: number
  regular_since?: string | null
  is_training?: number
  // 店长 … 培训员工 (owner, 2026-11-19; lib/ranks.ts).
  rank?: string | null
  store_code?: string
}

export interface ConflictInfo {
  shift_id:   number
  store_code: string
  store_name: string
  start_time: string  // ISO datetime e.g. "2026-05-09T12:00"
  end_time:   string
}

export interface ConflictResult {
  has_conflict: boolean
  conflicts:    ConflictInfo[]
}

export interface WeekBreakdown {
  total: number
  days: Record<string, number>
}

export interface EmployeeMonthlyHours {
  id: number
  name: string
  email: string
  is_trainee?: number
  regular_since?: string | null
  is_training?: number
  // 店长 … 培训员工 (owner, 2026-11-19; lib/ranks.ts).
  rank?: string | null
  total_hours: number
  weeks: Record<string, WeekBreakdown>
}

/** One employee's shifts in a monthly report's period and store scope. */
export interface EmployeeMonthDetail {
  month: string
  period_start: string
  period_end: string
  month_start_day: number
  store_code: string
  employee: {
    id: number
    name: string
    email: string
    color: string
    is_trainee: number
    regular_since: string | null
    is_training: number
  rank?: string | null
  }
  total_hours: number
  shifts: DetailShift[]
}

export interface MonthlyReport {
  month: string
  employees: EmployeeMonthlyHours[]
  period_start: string     // YYYY-MM-DD (wage period start, e.g. Aug 4)
  period_end: string       // YYYY-MM-DD (wage period end,   e.g. Sep 3)
  month_start_day: number  // configurable day the wage month starts on
}

export interface EmployeeHours {
  employee_id: number
  name: string
  email: string
  period_start: string
  period_end: string
  month_start_day: number
  total_hours: number
  shift_count: number
  by_store: Record<string, number>
}

export interface CalendarFeed {
  token: string
  path: string
}

export interface ScheduleConfig {
  schedule_reminder: string
  schedule_month_start_day: string
  schedule_required_staff: string
  schedule_open_hours: string
  schedule_shift_presets: string
  schedule_positions: string
  /** The dates a 店长/副店长 may look at (the next two weeks); null for an admin and for staff. */
  manager_window?: ManagerWindow | null
}

export interface ScheduleNote {
  period_key: string
  content: string
  updated_by: string
  updated_at: string | null
}

export interface ChecklistEntry {
  id?: number
  period_key: string
  employee_id: number
  considered: number
  note: string
  updated_by?: string
  updated_at?: string
}

export interface EmployeeStoreAssignment {
  employee_id: number
  auth0_id:    string
  name:        string
  color:       string
  is_schedulable: number
  regular_since: string | null
  is_training: number
  rank?: string | null
  stores:      string[]   // store codes, e.g. ['DT', 'MK']
}

// ── Schedule config (any logged-in user) ──────────────────────────────────────

export const getScheduleConfig = () =>
  client.get<ScheduleConfig>('/schedule/config').then((r) => r.data)

export const updateScheduleReminder = (content: string) =>
  client.put<{ content: string }>('/schedule/reminder', { content }).then((r) => r.data)

// ── Employee profile ──────────────────────────────────────────────────────────

export const getMe = () =>
  client.get<Employee>('/schedule/me').then((r) => r.data)

export const getEmployees = () =>
  client.get<Employee[]>('/schedule/employees').then((r) => r.data)

export const renameEmployee = (employeeId: number, name: string) =>
  client.patch<Employee>(`/schedule/employees/${employeeId}`, { name }).then((r) => r.data)

// ── Period notes + coverage checklist ─────────────────────────────────────────

export const getScheduleNote = (key: string) =>
  client.get<ScheduleNote>('/schedule/notes', { params: { key } }).then((r) => r.data)

export const saveScheduleNote = (periodKey: string, content: string) =>
  client.put<ScheduleNote>('/schedule/notes', { period_key: periodKey, content }).then((r) => r.data)

export const getChecklist = (key: string) =>
  client.get<ChecklistEntry[]>('/schedule/checklist', { params: { key } }).then((r) => r.data)

export const saveChecklistEntry = (entry: {
  period_key: string
  employee_id: number
  considered: boolean
  note?: string
}) => client.put<ChecklistEntry>('/schedule/checklist', entry).then((r) => r.data)

export const getEmployeeStores = () =>
  client.get<EmployeeStoreAssignment[]>('/employees/stores').then((r) => r.data)

export const setEmployeeStores = (employeeId: number, storeCodes: string[]) =>
  // operations_store_ids: an admin's save also gives 门店操作权限 at the scheduled stores (popcore-work#212).
  client.put<{ employee_id: number; stores: string[]; operations_store_ids?: number[] }>(
    `/employees/${employeeId}/stores`,
    { store_codes: storeCodes }
  ).then((r) => r.data)

export const setEmployeeColor = (employeeId: number, color: string) =>
  client.patch<Employee>(`/employees/${employeeId}/color`, { color }).then((r) => r.data)

export const setEmployeeSchedulable = (employeeId: number, enabled: boolean) =>
  client.patch<Employee>(`/employees/${employeeId}/schedulable`, {
    is_schedulable: enabled,
  }).then((r) => r.data)

export type EmployeeStatus = 'none' | 'training' | 'regular'

/** One status per person: none, 培训中, or 转正 from a date. */
export const setEmployeeStatus = (employeeId: number, status: EmployeeStatus, regularSince?: string) =>
  client.patch<Employee>(`/employees/${employeeId}/status`, {
    status, ...(status === 'regular' ? { regular_since: regularSince } : {}),
  }).then((r) => r.data)

// ── Availability ──────────────────────────────────────────────────────────────

export const getAllAvailability = (start?: string, end?: string, storeCode?: string) => {
  const params: Record<string, string> = {}
  if (start) params.start = start
  if (end) params.end = end
  if (storeCode) params.store_code = storeCode
  return client.get<Availability[]>('/schedule/availability', { params }).then((r) => r.data)
}

// ── Shifts ────────────────────────────────────────────────────────────────────

export const getShifts = (params?: {
  start?: string
  end?: string
  employee_id?: number
  store_code?: string
}) => client.get<Shift[]>('/schedule/shifts', { params }).then((r) => r.data)

export const getMyShifts = (params?: { start?: string; end?: string; store_code?: string }) =>
  client.get<Shift[]>('/schedule/shifts/me', { params }).then((r) => r.data)

export const createShift = (data: {
  require_availability?: boolean
  employee_id: number
  date: string
  start_time: string
  end_time: string
  notes?: string
  position?: string
  store_code?: string
}) => client.post<Shift>('/schedule/shifts', data).then((r) => r.data)

export const updateShift = (
  id: number,
  data: { start_time?: string; end_time?: string; actual_end_time?: string | null; notes?: string; position?: string; store_code?: string; require_availability?: boolean }
) => client.patch<Shift>(`/schedule/shifts/${id}`, data).then((r) => r.data)

export const deleteShift = (id: number) =>
  client.delete(`/schedule/shifts/${id}`).then((r) => r.data)

export const checkConflicts = (params: {
  employee_id: number
  date: string
  store_code: string
}) => client.get<ConflictResult>('/schedule/conflicts', { params }).then((r) => r.data)

// ── Reports ───────────────────────────────────────────────────────────────────

export const getMonthlyReport = (year: number, month: number, storeCode?: string) =>
  client
    .get<MonthlyReport>('/schedule/reports/monthly', { params: { year, month, store_code: storeCode } })
    .then((r) => r.data)

export const getEmployeeMonthDetail = (employeeId: number, year: number, month: number, storeCode?: string) =>
  client
    .get<EmployeeMonthDetail>(`/schedule/reports/monthly/${employeeId}`, { params: { year, month, store_code: storeCode } })
    .then((r) => r.data)

// One's own month, every store (owner, 2026-11-26: each employee sees their own monthly hours).
export const getMyMonthDetail = (year: number, month: number) =>
  client.get<EmployeeMonthDetail>('/schedule/reports/monthly/me', { params: { year, month } }).then((r) => r.data)

export const getEmployeeHours = (employeeId: number, year?: number, month?: number) =>
  client
    .get<EmployeeHours>(`/schedule/employees/${employeeId}/hours`, { params: { year, month } })
    .then((r) => r.data)

// ── Calendar sync ─────────────────────────────────────────────────────────────

export const getCalendarFeed = () =>
  client.get<CalendarFeed>('/schedule/calendar-feed').then((r) => r.data)

export const resetCalendarFeed = () =>
  client.post<CalendarFeed>('/schedule/calendar-feed/reset').then((r) => r.data)

export interface AttendanceToday {
  business_date: string
  shift: {
    id: number
    date: string
    start_time: string
    end_time: string
    store_code: string
    store_name: string
  } | null
  attendance: {
    employee_id: number
    business_date: string
    store_id: number
    shift_id: number | null
    punched_in_at: string
  } | null
  /** 打卡 rules for today's shift (owner, 2026-11-27): from when, how near the store, and whether its spot is saved. */
  punch?: { opens_at: string; radius_m: number; too_early: boolean; place_set: boolean } | null
}

function readAttendanceStatus(data: AttendanceToday): AttendanceToday {
  if (!data || typeof data.business_date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(data.business_date)
      || (data.shift !== null && (!data.shift || !Number.isSafeInteger(data.shift.id) || data.shift.id < 1
        || data.shift.date !== data.business_date || typeof data.shift.start_time !== 'string'
        || typeof data.shift.end_time !== 'string' || typeof data.shift.store_code !== 'string'
        || typeof data.shift.store_name !== 'string'))
      || (data.attendance !== null && (!data.attendance || data.attendance.business_date !== data.business_date
        || typeof data.attendance.punched_in_at !== 'string' || !Number.isFinite(Date.parse(data.attendance.punched_in_at))))
      || (data.punch != null && (typeof data.punch.opens_at !== 'string' || !Number.isFinite(data.punch.radius_m)
        || typeof data.punch.too_early !== 'boolean' || typeof data.punch.place_set !== 'boolean'))) {
    throw new Error('Invalid attendance response')
  }
  return data
}

export const getAttendanceToday = () =>
  client.get<AttendanceToday>('/schedule/attendance/today', { timeout: 15_000 }).then(r => readAttendanceStatus(r.data))

export const punchInToday = (shiftId: number, at: { lat: number; lng: number; accuracy: number }) =>
  client.post<AttendanceToday>('/schedule/attendance/today', { shift_id: shiftId, lat: at.lat, lng: at.lng, accuracy: at.accuracy },
    { timeout: 15_000 }).then(r => readAttendanceStatus(r.data))
