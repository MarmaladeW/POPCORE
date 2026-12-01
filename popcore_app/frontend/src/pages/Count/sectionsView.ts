// 分区盘点 Section count: what the screens show, kept apart so it can be tested without a browser.
import type {
  CountSection, NextUp, SectionCountCard, SectionCountView, SectionKind, SectionPart, SectionsProposal,
} from '../../api/countSections'
import type { CountRole } from '../../api/counting'

export const PLACES: Record<string, string> = {
  floor: '店内 Floor', upstairs: '楼上 Upstairs', warehouse: '仓库 Warehouse', claw: '娃娃机 Claw', display: '陈列 Display',
}
export const placeName = (code: string, name?: string) => PLACES[code] || name || code

export const KINDS: SectionKind[] = ['display', 'blind_box', 'design', 'other']
export const KIND_NAMES: Record<SectionKind, string> = {
  display: '展示 Display', blind_box: '盲盒 Blind boxes', design: '确认款 Confirmed designs', other: '其他 Other products',
}

const DAY = 86_400_000
const dayNumber = (iso: string) => Math.round(Date.parse(`${iso}T00:00:00Z`) / DAY)
export const linesText = (count: number) => `${count} line${count === 1 ? '' : 's'}`
export const shortDay = (iso: string) => { const [, month, day] = iso.split('-'); return `${Number(month)}/${Number(day)}` }

// The section counted longest ago comes first; never counted is longest ago of all.
export function orderSections(sections: CountSection[]) {
  return [...sections].sort((a, b) =>
    (a.last_count?.business_date || '').localeCompare(b.last_count?.business_date || '') || a.sort_order - b.sort_order || a.id - b.id)
}

export function dueLabel(next: NextUp, today: string) {
  const days = dayNumber(next.due_on) - dayNumber(today)
  if (days < 0) return `逾期 ${-days} 天 · Overdue ${-days} day${days === -1 ? '' : 's'}`
  if (days === 0) return '今天到期 · Due today'
  return `${shortDay(next.due_on)} 到期 · Due in ${days} day${days === 1 ? '' : 's'}`
}

export function lastCounted(section: CountSection) {
  const last = section.last_count
  return last ? `上次 ${shortDay(last.business_date)} · ${last.counter_name}` : '还没点过 · Not counted yet'
}

// A few of a section's groups, biggest first, for a one-line description.
export function groupsLine(section: CountSection, shown = 4) {
  const names = section.groups.map(group => group.name)
  const unique = names.filter((name, index) => names.indexOf(name) === index)
  return unique.slice(0, shown).join(' · ') + (unique.length > shown ? ` +${unique.length - shown}` : '')
}

// The cards in the order the screen lists them: the 待盘点 marked ones first, then place by place.
export function orderedCards(view: SectionCountView) {
  const cards = view.places.flatMap(place => place.cards.map(card => ({ place, card })))
  return [...cards.filter(entry => entry.card.marks?.length), ...cards.filter(entry => !entry.card.marks?.length)]
}

// A marked card's line: which item and why (the card's own title is not repeated).
export function marksLine(card: SectionCountCard) {
  return (card.marks ?? []).map(mark => mark.name && mark.name !== card.title ? `${mark.name}: ${mark.reason}` : mark.reason)
    .join(' · ')
}

// The next card still to count after the one just counted, in list order; then any before it.
export function nextCard(view: SectionCountView, placeId: number | null, productId: number | null) {
  const cards = orderedCards(view)
  const at = cards.findIndex(entry => entry.place.id === placeId && entry.card.product_id === productId)
  const after = [...cards.slice(at + 1), ...cards.slice(0, Math.max(at, 0))]
  return after.find(entry => entry.card.counted < entry.card.lines && !(entry.place.id === placeId && entry.card.product_id === productId)) ?? null
}

// A section enters only its own items of a card (盲盒: boxes and whole sets; 确认款: the designs).
export function onlyRoles<T extends { role: CountRole }>(items: T[], roles: CountRole[] | null | undefined) {
  return roles ? items.filter(item => roles.includes(item.role)) : items
}

// The layout as the editor holds it: each section's parts, ids kept so its counts stay with it.
export interface DraftSection { id?: number; name: string; parts: SectionPart[] }

const STAR = '*'

// Every IP named in the section holding most of its lines (one saved before 30 Nov may have an IP's kinds
// in different sections; saving puts it in one), and '*' with the first section that takes new IPs.
export function draftFrom(sections: CountSection[]): DraftSection[] {
  const home = new Map<string, { index: number; lines: number }>()
  sections.forEach((section, index) => section.groups.forEach(group => {
    const held = home.get(group.group_key)
    if (!held || group.lines > held.lines) home.set(group.group_key, { index, lines: group.lines })
  }))
  const star = sections.findIndex(section => section.takes_new)
  return sections.map((section, index) => ({
    id: section.id, name: section.name,
    parts: [
      ...[...home].filter(([, held]) => held.index === index).map(([group_key]) => ({ group_key })),
      ...(index === star ? [{ group_key: STAR }] : []),
    ],
  }))
}

// A fresh proposal, reusing the ids of sections with the same name so their last counts stay.
export function draftFromProposal(proposal: SectionsProposal, current: CountSection[]): DraftSection[] {
  const ids = new Map(current.map(section => [section.name, section.id]))
  return proposal.sections.map(section => ({ id: ids.get(section.name), name: section.name, parts: section.parts }))
}

// Move an IP (or '*', where new IPs go) to another section.
export function moveGroup(draft: DraftSection[], groupKey: string, to: number): DraftSection[] {
  return draft.map((section, index) => {
    const rest = section.parts.filter(part => part.group_key !== groupKey)
    return index === to ? { ...section, parts: [...rest, { group_key: groupKey }] } : { ...section, parts: rest }
  })
}

// Which section takes new IPs.
export const takesNew = (draft: DraftSection[]) => draft.findIndex(section => section.parts.some(part => part.group_key === STAR))
export const setTakesNew = (draft: DraftSection[], to: number) => moveGroup(draft, STAR, to)

// Where an IP sits in the draft: its own section, else the one taking new IPs.
export function sectionOfGroup(draft: DraftSection[], groupKey: string) {
  const own = draft.findIndex(section => section.parts.some(part => part.group_key === groupKey))
  return own >= 0 ? own : takesNew(draft)
}

// What each draft section holds, and whether it is well over the others (as count_sections._work): a
// section's work is its share of the lines plus its share of the units, so many boxes weigh like many lines.
export function sectionLoads(draft: DraftSection[], groups: Array<{ group_key: string; lines: number; units: number }>) {
  const loads = draft.map(() => ({ lines: 0, units: 0, uneven: false }))
  groups.forEach(group => {
    const load = loads[sectionOfGroup(draft, group.group_key)]
    if (load) { load.lines += group.lines; load.units += group.units }
  })
  const lines = loads.reduce((sum, load) => sum + load.lines, 0)
  const units = loads.reduce((sum, load) => sum + load.units, 0)
  const work = loads.map(load => (lines ? load.lines / lines : 0) + (units ? load.units / units : 0))
  const average = work.length ? work.reduce((a, b) => a + b, 0) / work.length : 0
  return loads.map((load, index) => ({ ...load, uneven: loads.length > 1 && average > 0 && work[index] > average * 1.25 }))
}

export const unitsText = (count: number) => `${count.toLocaleString('en-CA')} 件 unit${count === 1 ? '' : 's'}`

// An IP's lines kind by kind, short: "展示 80 · 盲盒 69 · 确认款 44".
export const kindsLine = (kinds: Partial<Record<SectionKind, number>>) =>
  KINDS.filter(kind => kinds[kind]).map(kind => `${KIND_NAMES[kind].split(' ')[0]} ${kinds[kind]}`).join(' · ')
