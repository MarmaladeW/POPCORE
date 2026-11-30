import assert from 'node:assert/strict'
import test from 'node:test'
import type { CountSection, SectionCountView } from '../../api/countSections'
import {
  draftFrom, draftFromProposal, dueLabel, groupsLine, kindsLine, lastCounted, marksLine, moveGroup, nextCard, onlyRoles,
  orderedCards, orderSections, sectionLoads, sectionOfGroup, setTakesNew, takesNew, unitsText,
} from './sectionsView.ts'

const section = (id: number, extra: Partial<CountSection> = {}): CountSection => ({
  id, name: `S${id}`, sort_order: id, lines: 10, units: 10, groups: [], takes_new: false, uneven: false,
  last_count: null, open_count: null, ...extra,
})
const counted = (day: string) => ({ id: 1, finished_at: `${day} 20:00:00`, business_date: day, counter_name: 'Amy' })

test('the section counted longest ago comes first, never counted before all', () => {
  const order = orderSections([section(1, { last_count: counted('2026-11-10') }), section(2, { last_count: counted('2026-11-01') }),
    section(3)]).map(s => s.id)
  assert.deepEqual(order, [3, 2, 1])
  assert.equal(lastCounted(section(4)), '还没点过 · Not counted yet')
  assert.equal(lastCounted(section(5, { last_count: counted('2026-11-03') })), '上次 11/3 · Amy')
})

test('due reads as days left, today, or overdue', () => {
  const next = (due: string) => ({ section_id: 1, name: 'S1', last_counted: null, due_on: due, overdue: false })
  assert.equal(dueLabel(next('2026-11-24'), '2026-11-20'), '11/24 到期 · Due in 4 days')
  assert.equal(dueLabel(next('2026-11-21'), '2026-11-20'), '11/21 到期 · Due in 1 day')
  assert.equal(dueLabel(next('2026-11-20'), '2026-11-20'), '今天到期 · Due today')
  assert.equal(dueLabel(next('2026-11-18'), '2026-11-20'), '逾期 2 天 · Overdue 2 days')
})

test('a section is described by its biggest groups', () => {
  const groups = ['THE MONSTERS', 'MOLLY', 'THE MONSTERS', 'DIMOO', 'HIRONO', 'CRYBABY'].map(name =>
    ({ group_key: name, name, lines: 1, units: 1, new: false, kinds: {} }))
  assert.equal(groupsLine(section(1, { groups })), 'THE MONSTERS · MOLLY · DIMOO · HIRONO +1')
})

test('next goes to the next card not yet counted, then back to the ones before', () => {
  const card = (id: number, done: boolean) => ({ product_id: id, title: `P${id}`, sku: null, image: null, lines: 1,
    counted: done ? 1 : 0, added: false, roles: null })
  const view = { places: [{ id: 1, code: 'floor', name: 'Floor', cards: [card(10, false), card(11, true), card(12, false)] },
    { id: 2, code: 'upstairs', name: 'Upstairs', cards: [card(10, false)] }] } as unknown as SectionCountView
  assert.equal(nextCard(view, 1, 10)?.card.product_id, 12)
  assert.deepEqual([nextCard(view, 1, 12)?.place.id, nextCard(view, 1, 12)?.card.product_id], [2, 10])
  assert.deepEqual([nextCard(view, 2, 10)?.place.id, nextCard(view, 2, 10)?.card.product_id], [1, 10])
  assert.equal(nextCard(view, null, null)?.card.product_id, 10)
})

test('待盘点 marked cards come first, from any place, and Next goes through them before the rest', () => {
  const mark = (name: string, reason: string) => ({ product_id: 99, name, reason, counted: false })
  const card = (id: number, marks: ReturnType<typeof mark>[] = []) =>
    ({ product_id: id, title: `Card ${id}`, sku: null, image: null, lines: 1, counted: 0, added: false, roles: null, marks })
  const view = { places: [
    { id: 1, code: 'floor', name: 'Floor', cards: [card(10), card(11, [mark('Eevee', '日报 11/20 楼下不够 × 1')])] },
    { id: 2, code: 'upstairs', name: 'Upstairs', cards: [card(20, [mark('Card 20', 'Shelf looked short')]), card(21)] },
  ] } as unknown as SectionCountView
  assert.deepEqual(orderedCards(view).map(entry => [entry.place.id, entry.card.product_id]), [[1, 11], [2, 20], [1, 10], [2, 21]])
  assert.equal(nextCard(view, null, null)?.card.product_id, 11)
  assert.equal(nextCard(view, 1, 11)?.card.product_id, 20)
  assert.equal(nextCard(view, 2, 20)?.card.product_id, 10)
  // The marked item is named when it is not the card itself (a design of a blind box).
  assert.equal(marksLine(view.places[0].cards[1]), 'Eevee: 日报 11/20 楼下不够 × 1')
  assert.equal(marksLine(view.places[1].cards[0]), 'Shelf looked short')
})

test('a card shows only the items its section enters', () => {
  const items = [{ role: 'box' as const, id: 1 }, { role: 'set' as const, id: 2 }, { role: 'design' as const, id: 3 }]
  assert.deepEqual(onlyRoles(items, ['box', 'set']).map(item => item.id), [1, 2])
  assert.deepEqual(onlyRoles(items, ['design']).map(item => item.id), [3])
  assert.deepEqual(onlyRoles(items, null).map(item => item.id), [1, 2, 3])
})

test('the editor names every IP in one section, moves an IP whole, and keeps one home for new IPs', () => {
  const group = (key: string, lines: number) => ({ group_key: key, name: key, lines, units: lines, new: false, kinds: { blind_box: lines } })
  // Saved before 30 Nov: dex:1's kinds sat in both sections; it goes where most of its lines are.
  const sections = [
    section(1, { groups: [group('dex:1', 5), group('dex:3', 2)], takes_new: true }),
    section(2, { groups: [group('dex:2', 4), group('dex:1', 1)], takes_new: true }),
  ]
  const draft = draftFrom(sections)
  assert.deepEqual(draft[0].parts, [{ group_key: 'dex:1' }, { group_key: 'dex:3' }, { group_key: '*' }])
  assert.deepEqual(draft[1].parts, [{ group_key: 'dex:2' }])
  const moved = moveGroup(draft, 'dex:1', 1)
  assert.equal(sectionOfGroup(moved, 'dex:1'), 1)
  assert.equal(moved.flatMap(s => s.parts).filter(p => p.group_key === 'dex:1').length, 1)
  // An IP no section names yet goes where new IPs go.
  assert.equal(sectionOfGroup(moved, 'dex:9'), 0)
  const star = setTakesNew(moved, 1)
  assert.equal(takesNew(star), 1)
  assert.equal(sectionOfGroup(star, 'dex:9'), 1)
  assert.equal(star.flatMap(s => s.parts).filter(p => p.group_key === '*').length, 1)
})

test("an IP's lines read kind by kind, in the shop's order", () => {
  assert.equal(kindsLine({ other: 85, display: 80, design: 44, blind_box: 69 }), '展示 80 · 盲盒 69 · 确认款 44 · 其他 85')
  assert.equal(kindsLine({ blind_box: 3 }), '盲盒 3')
})

test('a fresh proposal keeps the ids of sections with the same name', () => {
  const proposal = { store: { id: 1, code: 'DT', name: 'DT' }, lines: 3, sections: [
    { name: 'S1', parts: [], lines: 2, units: 2, groups: [] }, { name: 'New one', parts: [], lines: 1, units: 1, groups: [] }] }
  assert.deepEqual(draftFromProposal(proposal, [section(1), section(2)]).map(s => s.id), [1, undefined])
})

test('a section is uneven by its work: its share of lines plus its share of units', () => {
  const groups = [{ group_key: 'boxes', lines: 2, units: 400 }, { group_key: 'a', lines: 30, units: 30 },
    { group_key: 'b', lines: 30, units: 30 }]
  const draft = [{ name: 'A', parts: [{ group_key: 'boxes' }, { group_key: '*' }] }, { name: 'B', parts: [{ group_key: 'a' }] },
    { name: 'C', parts: [{ group_key: 'b' }] }]
  const loads = sectionLoads(draft, groups)
  assert.deepEqual(loads.map(load => [load.lines, load.units]), [[2, 400], [30, 30], [30, 30]])
  // Few lines, but most of the boxes: the most work of the three.
  assert.deepEqual(loads.map(load => load.uneven), [true, false, false])
  assert.equal(unitsText(1985), '1,985 件 units')
})
