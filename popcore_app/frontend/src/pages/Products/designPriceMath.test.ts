import assert from 'node:assert/strict'
import test from 'node:test'

import { adjust, effectText, parseMoney, percent, placePaste, readPaste, setAge, setDay, setTime } from './designPriceMath.ts'

test('how recent a price is counts Toronto days, and a week-old price is due for another look', () => {
  const now = new Date('2026-12-03T17:00:00Z') // noon on 3 Dec in Toronto
  const age = (utc: string) => { const found = setAge(utc, now); return found && [found.zh, found.stale] }
  assert.deepEqual(age('2026-12-03 06:00:00'), ['今天', false])
  assert.deepEqual(age('2026-12-03 02:59:00'), ['昨天', false]) // 9:59 pm on 2 Dec in Toronto
  assert.deepEqual(age('2026-11-30 20:00:00'), ['3天前', false])
  assert.deepEqual(age('2026-11-27 20:00:00'), ['6天前', false])
  assert.deepEqual(age('2026-11-26 20:00:00'), ['7天前', true])
  assert.deepEqual(age('2026-11-20 20:00:00'), ['13天前', true])
  assert.deepEqual(age('2026-11-14 07:28:41'), ['2周前', true])
  assert.deepEqual(age('2026-10-02 12:00:00'), ['8周前', true])
  assert.deepEqual(age('2026-09-30 12:00:00'), ['2个月前', true])
  assert.deepEqual(age('2025-11-30 12:00:00'), ['1年前', true])
  assert.deepEqual(age('2026-12-04 12:00:00'), ['今天', false]) // a clock that is ahead never gives a negative age
  assert.equal(setAge(null, now), null)
  assert.equal(setAge('never', now), null)
})

test('the day a price was last set is the Toronto day, with its year once that is not this year', () => {
  const now = new Date('2026-12-03T03:00:00Z')
  assert.equal(setDay('2026-11-14 07:28:41', now), 'Nov 14')
  assert.equal(setDay('2026-12-03 02:59:00', now), 'Dec 2') // late evening in Toronto is still the day before in UTC
  assert.equal(setDay('2025-12-30 18:00:00', now), 'Dec 30, 2025')
  assert.equal(setDay('2026-01-01 03:00:00', now), 'Dec 31, 2025') // 10 pm on New Year's Eve in Toronto
  for (const none of [null, undefined, '', 'never']) assert.equal(setDay(none, now), '')
  assert.equal(setTime('2026-11-14 07:28:41'), '2026-11-14 02:28')
  assert.equal(setTime(null), '')
})

test('prices are read as typed or copied from a spreadsheet', () => {
  for (const [text, cents] of [['45.99', 4599], [' $45.99 ', 4599], ['CA$1,299', 129900], ['45', 4500], ['45.5', 4550],
    ['.99', 99], ['1,299.00', 129900]] as const) assert.equal(parseMoney(text), cents, text)
  for (const text of ['', '0', '0.00', '-5', 'free', '45.999', '1,29', '12abc', '1000000.01']) assert.equal(parseMoney(text), null, text)
})

test('a selection is raised or lowered by a percentage or an amount, to the cent', () => {
  assert.equal(adjust(4599, 10, '%'), 5059)
  assert.equal(adjust(4599, -25, '%'), 3449)
  assert.equal(adjust(4599, 5, '$'), 5099)
  assert.equal(adjust(4599, -45.99, '$'), null) // never $0 or less
  assert.equal(adjust(4599, -100, '%'), null)
  assert.equal(percent(10999, 15000), 36)
})

test('a pasted column fills the shown designs downward, a blank row leaving one as it is', () => {
  const order = [{ id: 1, sku: 'PM0100-01' }, { id: 2, sku: 'PM0100-02' }, { id: 3, sku: 'PM0100-03' }]
  const ids = new Set(order.map(row => row.sku))
  assert.deepEqual(placePaste(readPaste('45.99\n\n$60\n', ids), order, 0), { placed: { 1: '45.99', 3: '$60' }, missed: 0, byId: false })
  assert.deepEqual(placePaste(readPaste('12\r\n13\r\n14', ids), order, 1), { placed: { 2: '12', 3: '13' }, missed: 1, byId: false })
})

test('pasted rows that name a POPCORE ID go to that design, in any column order', () => {
  const order = [{ id: 1, sku: 'PM0100-01' }, { id: 2, sku: 'PM0100-02' }]
  const ids = new Set([...order.map(row => row.sku), 'PM0999-01'])
  const lines = readPaste('pm0100-02\tMoon\t$31.50\n45.99\tPM0100-01\nPM0999-01\t9.99\nPM0100-01\t', ids)
  assert.deepEqual(lines, [{ id: 'PM0100-02', text: '$31.50' }, { id: 'PM0100-01', text: '45.99' },
    { id: 'PM0999-01', text: '9.99' }, { id: 'PM0100-01', text: '' }])
  // PM0999-01 is not shown (filtered out), so it is counted as missed rather than set.
  assert.deepEqual(placePaste(lines, order, 1), { placed: { 2: '$31.50', 1: '45.99' }, missed: 1, byId: true })
})

test('what the website does with a new design price reads in one line, for Design prices and the Dex', () => {
  const item = { wc_id: 1, name: 'Sun', status: 'publish', published: true, regular_cents: 2500, sale_cents: null,
    price: 3000, state: 'send' as const, first: false, reasons: [] }
  assert.equal(effectText(item), '网站 $25.00 → $30.00 (+20%)')
  assert.equal(effectText({ ...item, first: true, published: false }), '网站 $25.00 (draft) → $30.00: first price')
  assert.equal(effectText({ ...item, first: true, regular_cents: null }), '网站 no price → $30.00: first price')
  assert.equal(effectText({ ...item, state: 'held', sale_cents: 2000, reasons: [{ code: 'sale_stops', sale_cents: 2000 }] }),
    '网站 $25.00 → $30.00: its sale $20.00 would end')
  assert.equal(effectText({ ...item, state: 'daily' }), '网站 $25.00 → $30.00 after the Daily Shop’s reset')
  assert.equal(effectText({ ...item, state: 'same', price: 2500 }), '网站 already $25.00')
  assert.equal(effectText({ ...item, state: 'left', price: null }), '网站 keeps its price')
})
