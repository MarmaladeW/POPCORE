// 确认款价格 Design prices: the arithmetic behind the bulk editor (owner, 2026-11-12), kept apart so it can be tested.

import type { DesignEffect } from '../../api/designPrices'

export const MAX_CENTS = 100_000_000 // $1,000,000, as the design editor allows

// "45.99", "$45.99", "CA$1,299", "45" → cents; anything else (or 0) → null.
export function parseMoney(text: string): number | null {
  const cleaned = text.trim().replace(/^(?:CA\$|C\$|CAD|\$)\s*/i, '').replace(/\s*(?:CAD|\$)$/i, '')
  if (!/^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?$|^\.\d{1,2}$/.test(cleaned)) return null
  const cents = Math.round(Number(cleaned.replace(/,/g, '')) * 100)
  return cents > 0 && cents <= MAX_CENTS ? cents : null
}

export const money = (cents: number | null | undefined) => cents == null ? '' : `$${(cents / 100).toFixed(2)}`
export const plainMoney = (cents: number) => (cents / 100).toFixed(2)

// The Toronto day a price was last set, from the UTC time the server kept: "Nov 14", with the year once that is
// not this year ("Nov 14, 2025"). '' when there is no time. The formats are made once: a list draws hundreds of rows.
const zone = 'America/Toronto'
const dayFormat = new Intl.DateTimeFormat('en-CA', { timeZone: zone, month: 'short', day: 'numeric' })
const dayYearFormat = new Intl.DateTimeFormat('en-CA', { timeZone: zone, month: 'short', day: 'numeric', year: 'numeric' })
const yearFormat = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric' })
const utcTime = (utc: string | null | undefined) => {
  const time = utc ? new Date(`${utc.replace(' ', 'T')}Z`) : null
  return time && !Number.isNaN(time.getTime()) ? time : null
}
export function setDay(utc: string | null | undefined, now: Date = new Date()) {
  const time = utcTime(utc)
  if (!time) return ''
  return (yearFormat.format(time) === yearFormat.format(now) ? dayFormat : dayYearFormat).format(time)
}
// How recent a price is (owner, 2026-12-03: "just show how recent are they"): whole Toronto days since it was set,
// and the words for it. Days up to two weeks (he reprices weekly, so days matter there), then weeks, months, years.
// STALE_DAYS: a price this old is due for another look, and is shown in the warning colour.
export const STALE_DAYS = 7
const keyFormat = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' })
const dayNumber = (time: Date) => {
  const [year, month, day] = keyFormat.format(time).split('-').map(Number)
  return Date.UTC(year, month - 1, day) / 86_400_000
}
export function setAge(utc: string | null | undefined, now: Date = new Date()): { days: number; zh: string; stale: boolean } | null {
  const time = utcTime(utc)
  if (!time) return null
  const days = Math.max(0, dayNumber(now) - dayNumber(time))
  const zh = days === 0 ? '今天' : days === 1 ? '昨天' : days < 14 ? `${days}天前` : days < 63 ? `${Math.floor(days / 7)}周前`
    : days < 365 ? `${Math.floor(days / 30)}个月前` : `${Math.floor(days / 365)}年前`
  return { days, zh, stale: days >= STALE_DAYS }
}

// The same moment in full, for the hover text: "2026-11-14 02:28".
const fullFormat = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
export function setTime(utc: string | null | undefined) {
  const time = utcTime(utc)
  return time ? fullFormat.format(time).replace(',', '') : ''
}

// The change from one price to another, in whole percent (+36, -12).
export const percent = (from: number, to: number) => Math.round(100 * (to - from) / from)

// Raise or lower a price by a percentage or an amount, to the cent. null when it would be $0 or less.
export function adjust(cents: number, by: number, unit: '%' | '$'): number | null {
  const next = unit === '%' ? Math.round(cents * (100 + by) / 100) : cents + Math.round(by * 100)
  return next > 0 && next <= MAX_CENTS ? next : null
}

export type PasteLine = { id: string | null; text: string }

// A block copied from a spreadsheet: one line per row. A row holding a POPCORE ID (PM0123-05) and a price is
// matched by that ID; a row with only a price fills the next design down the column. Blank rows are kept,
// so a gap in the column leaves that design as it is.
export function readPaste(text: string, ids: ReadonlySet<string>): PasteLine[] {
  const lines = text.replace(/\r\n?/g, '\n').replace(/\n$/, '').split('\n')
  return lines.map(line => {
    const cells = line.split('\t').map(cell => cell.trim())
    const id = cells.find(cell => ids.has(cell.toUpperCase()))?.toUpperCase() ?? null
    const price = cells.find(cell => cell.toUpperCase() !== id && parseMoney(cell) !== null) ?? (cells.length === 1 ? cells[0] : '')
    return { id, text: price }
  })
}

// Where pasted prices go: by ID when the block names IDs, otherwise down the shown designs from `start`.
export function placePaste(lines: PasteLine[], order: readonly { id: number; sku: string }[], start: number) {
  const placed: Record<number, string> = {}
  const byId = lines.some(line => line.id)
  if (byId) {
    const bySku = new Map(order.map(row => [row.sku.toUpperCase(), row.id]))
    let missed = 0
    for (const line of lines) {
      const id = line.id && bySku.get(line.id)
      if (id && line.text) placed[id] = line.text
      else if (line.text) missed += 1
    }
    return { placed, missed, byId }
  }
  lines.forEach((line, index) => {
    const row = order[start + index]
    if (row && line.text) placed[row.id] = line.text
  })
  return { placed, missed: Math.max(0, start + lines.length - order.length), byId }
}

// What the website sync does with a design's new price, in one line (Design prices' summary, the Dex's 改价).
export function effectText(item: DesignEffect) {
  const from = item.regular_cents
  switch (item.state) {
    case 'held': return `网站 ${money(from)} → ${money(item.price)}: ${item.reasons.map(reason =>
      reason.code === 'sale_stops' ? `its sale ${money(reason.sale_cents)} would end`
          : reason.code === 'sale_starts' ? `its sale ${money(reason.sale_cents)} would start again` : 'goes with the other option').join('; ')}`
    case 'send': {
      if (item.first) return `网站 ${from ? `${money(from)} (${item.published ? 'live' : 'draft'})` : 'no price'} → ${money(item.price)}: first price`
      const change = from && item.price ? percent(from, item.price) : 0
      return `网站 ${money(from)} → ${money(item.price)} (${change > 0 ? '+' : ''}${change}%)`
    }
    case 'daily': return `网站 ${money(from)} → ${money(item.price)} after the Daily Shop’s reset`
    case 'same': return `网站 already ${money(item.price)}`
    default: return '网站 keeps its price'
  }
}
