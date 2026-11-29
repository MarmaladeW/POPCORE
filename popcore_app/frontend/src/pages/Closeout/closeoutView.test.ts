import assert from 'node:assert/strict'
import { test } from 'node:test'
import { eveningStep, leftText, restockStep, reviewStep, type RestockSheet, type ReviewDay } from './closeoutView.ts'

// 21:40 and 22:05 in Toronto (EST, UTC-5). The 晚盘 saves SQLite's datetime('now'): UTC with no zone.
const saved = (matches: boolean, at = '2026-11-29 02:40:00', name = 'Amy') => ({ matches, by: name, at })

test('晚盘: not started, part counted, all counted, nothing to count', () => {
  assert.deepEqual(eveningStep({ live: true, items: [{ saved: null }, { saved: null }] }),
    { key: 'evening', zh: '晚盘', en: 'Evening count', to: '/stock/count', state: 'todo', line: '还没数 · 2 项热卖' })
  const part = eveningStep({ live: true, items: [{ saved: saved(false) }, { saved: null }] })
  assert.equal(part.state, 'open')
  assert.equal(part.line, '数了 1/2 项 · 1 项不一样 🥲')
  assert.equal(part.meta, 'Amy · 21:40')
  // The latest save names who counted last.
  const all = eveningStep({ live: true, items: [{ saved: saved(true, '2026-11-29 02:40:00', 'Amy') }, { saved: saved(true, '2026-11-29 03:05:00', 'Ben') }] })
  assert.equal(all.state, 'done')
  assert.equal(all.line, '2 项都数了 · 全部对上 ✅')
  assert.equal(all.meta, 'Ben · 22:05')
  assert.equal(eveningStep({ live: true, items: [] }).state, 'done')
  // A store not live yet answers the older shape.
  assert.equal(eveningStep({ items: [{ check_id: 4, discrepancy: 0 }, { check_id: null }] }).line, '数了 1/2 项 · 全部对上 ✅')
})

const sheet = (id: number, status: RestockSheet['status'], extra: Partial<RestockSheet> = {}): RestockSheet =>
  ({ id, status, created_at: `2026-11-29 0${id}:00:00`, completed_at: null, item_count: 3, total_requested: 6, total_found: 0, ...extra })

test('夜间补货: no sheet, a sheet still open, all done', () => {
  assert.deepEqual(restockStep([]), { key: 'restock', zh: '夜间补货', en: 'Restock', to: '/restock', state: 'todo', line: '今晚还没有补货单' })
  // The newest unfinished sheet is the one the step opens.
  const open = restockStep([sheet(1, 'completed'), sheet(2, 'pending'), sheet(3, 'submitted')])
  assert.equal(open.state, 'open')
  assert.equal(open.to, '/restock?session_id=3')
  assert.equal(open.line, '2 张没做完 · 待拣货 · 3 种 · 申请 6 箱')
  assert.equal(restockStep([sheet(2, 'picking')]).line, '拣货中 · 3 种 · 申请 6 箱')
  const done = restockStep([sheet(1, 'completed', { total_found: 5, completed_at: '2026-11-29 03:05:00' }), sheet(2, 'completed', { total_found: 6, completed_at: '2026-11-29 02:40:00' })])
  assert.equal(done.state, 'done')
  assert.equal(done.line, '已完成 2 张 · 申请 12 箱，找到 11')
  assert.equal(done.meta, '22:05')
})

const day = (review: Partial<ReviewDay['review']>, extra: Partial<ReviewDay> = {}): ReviewDay =>
  ({ count: 4, unreviewed_days: [], review: { state: 'none', by: null, at: null, cash_counted_cents: null, ...review }, ...extra })

test('审核: waiting, reviewed with the cash counted, changed after, nothing to review', () => {
  assert.equal(reviewStep(day({})).state, 'todo')
  assert.equal(reviewStep(day({})).line, '4 笔还没审核 · 审核时填数到的现金')
  const reviewed = reviewStep(day({ state: 'reviewed', by: 'Kim', at: '2026-11-29T03:05:00.000Z', cash_counted_cents: 93505 }))
  assert.equal(reviewed.state, 'done')
  assert.equal(reviewed.line, '已审核，库存已扣 · 数到的现金 $935.05')
  assert.equal(reviewed.meta, 'Kim · 22:05')
  assert.equal(reviewStep(day({ state: 'reviewed' })).line, '已审核，库存已扣 · 没填数到的现金')
  assert.equal(reviewStep(day({ state: 'changed' })).state, 'open')
  assert.equal(reviewStep(day({ state: 'pasted' })).state, 'done')
  assert.equal(reviewStep(day({}, { count: 0 })).line, '今天没有记一笔的销售')
  assert.equal(reviewStep(day({}, { count: 0, unreviewed_days: ['2026-11-27', '2026-11-26'] })).warn, '之前还有 2 天没审核')
})

test('how many are left', () => {
  assert.equal(leftText([restockStep([]), eveningStep({ live: true, items: [] })]), '还差 1 项')
  assert.equal(leftText([eveningStep({ live: true, items: [] })]), '都做完了')
})
