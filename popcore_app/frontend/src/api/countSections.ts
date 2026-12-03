import client from './client'
import type { CountRole } from './counting'

// 分区盘点 Section count (popcore_app/count_sections.py): a live store is counted one section every two
// weeks; the manager enters what the counter found on 盘点's cards. A section holds whole IPs: all of an
// IP is counted together, whatever its kind or place (owner, 2026-11-30).
export type SectionKind = 'display' | 'blind_box' | 'design' | 'other'
// One IP group in a section; '*' takes the IPs no section names (new ones).
export interface SectionPart { group_key: string }
export interface SectionGroup {
  group_key: string; name: string; lines: number; units: number; new: boolean
  // Its lines kind by kind, e.g. { display: 80, blind_box: 69 }.
  kinds: Partial<Record<SectionKind, number>>
}
export interface SectionLastCount { id: number; finished_at: string; business_date: string; counter_name: string }
export interface SectionOpenCount { id: number; started_at: string; counter_name: string }

export interface CountSection {
  id: number
  name: string
  sort_order: number
  lines: number
  units: number
  groups: SectionGroup[]
  // New IPs (no section names them yet) land here.
  takes_new: boolean
  uneven: boolean
  last_count: SectionLastCount | null
  open_count: SectionOpenCount | null
}

export interface NextUp { section_id: number; name: string; last_counted: string | null; due_on: string; overdue: boolean }

export interface SectionsOverview {
  store: { id: number; code: string; name: string }
  version: number
  sections: CountSection[]
  lines: number
  units: number
  outside: number
  next_up: NextUp | null
  cycle_days: number
  // Every IP group with stock now, biggest first.
  groups: Array<{ group_key: string; name: string; lines: number; units: number; kinds: Partial<Record<SectionKind, number>> }>
  today: string
  // Open 待盘点 count-next-time marks of the store: the next section count that starts lists them first.
  marks: number
}

export interface ProposedSection { name: string; parts: SectionPart[]; lines: number; units: number; groups: string[] }
export interface SectionsProposal { store: { id: number; code: string; name: string }; lines: number; sections: ProposedSection[] }

export interface SectionCountCard {
  product_id: number
  title: string
  sku: string | null
  image: string | null
  image_url?: string | null  // the 图鉴 Dex picture, shown when no file was uploaded
  lines: number
  counted: number
  added: boolean
  // The card items this section enters here; null: all of them (on display).
  roles: CountRole[] | null
  // 待盘点: items of this card a manager marked to count here, also from another section (listed first).
  marks: SectionCardMark[]
}
export interface SectionCardMark { product_id: number; name: string; reason: string; counted: boolean }
export interface SectionCountPlace { id: number; code: string; name: string; cards: SectionCountCard[] }

export interface SectionCountView {
  id: number
  store: { id: number; code: string; name: string }
  section: { id: number; name: string }
  counter: string
  business_date: string
  started_at: string
  started_by: string
  finished_at: string | null
  finished_by: string | null
  places: SectionCountPlace[]
  lines: number
  counted: number
}

export interface SummaryRow {
  product_id: number
  card_product_id: number
  sku: string | null
  name: string
  place: string
  place_name: string
  added: boolean
  // A 待盘点 count-next-time line.
  marked: boolean
  price: number | null
  expected: number
  counted: number | null
  difference: number | null
  value: number | null
  entered_by?: string
  entered_at?: string
}

export interface SectionCountSummary extends Omit<SectionCountView, 'places'> {
  more: number
  less: number
  value: number
  rows: SummaryRow[]
}

export interface SectionCountHistoryRow {
  id: number; section_id: number; section_name: string; counter_name: string; business_date: string
  started_at: string; finished_at: string | null; lines: number
}

// here: works at this store (its staff come first).
export interface Employee { employee_id: number; name: string; here: boolean }

export const getSections = (store: string, signal?: AbortSignal) =>
  client.get<SectionsOverview>('/counting/sections', { params: { store_code: store }, signal }).then(response => response.data)

export const getSectionsProposal = (store: string, signal?: AbortSignal) =>
  client.get<SectionsProposal>('/counting/sections/proposal', { params: { store_code: store }, signal })
    .then(response => response.data)

export const saveSections = (store: string, version: number, sections: Array<{ id?: number; name: string; parts: SectionPart[] }>) =>
  client.put<SectionsOverview>('/counting/sections', { store_code: store, version, sections }).then(response => response.data)

export const getSectionCountHistory = (store: string, signal?: AbortSignal) =>
  client.get<{ counts: SectionCountHistoryRow[] }>('/counting/section-counts', { params: { store_code: store }, signal })
    .then(response => response.data.counts)

export const startSectionCount = (store: string, sectionId: number, counterEmployeeId: number) =>
  client.post<SectionCountView>('/counting/section-counts',
    { store_code: store, section_id: sectionId, counter_employee_id: counterEmployeeId }).then(response => response.data)

export const getSectionCount = (id: number, signal?: AbortSignal) =>
  client.get<SectionCountView>(`/counting/section-counts/${id}`, { signal }).then(response => response.data)

export const getSectionCountSummary = (id: number, signal?: AbortSignal) =>
  client.get<SectionCountSummary>(`/counting/section-counts/${id}/summary`, { signal }).then(response => response.data)

export const finishSectionCount = (id: number) =>
  client.post<SectionCountSummary>(`/counting/section-counts/${id}/finish`).then(response => response.data)

// Active staff, this store's first, for "who is counting".
export const getCounters = (store: string, signal?: AbortSignal) =>
  client.get<{ employees: Employee[] }>('/counting/counters', { params: { store_code: store }, signal })
    .then(response => response.data.employees)
