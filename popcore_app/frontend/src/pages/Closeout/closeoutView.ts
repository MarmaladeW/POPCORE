// 收工 Close out (owner, 2026-11-28: "补货, 晚盘, and some other feature all belong to the closeout", then "yes that
// list, build it"): the night's jobs at one store, in order, each with where it stands today. It reads the pages' own
// answers (晚盘, 夜间补货, 记一笔), so who sees what stays as those pages decide, and it never blocks anything: a step
// not done is only shown as not done.
import { formatCents } from '../../lib/money.ts'
import { torontoStamp } from '../../lib/marks.ts'

export type StepState = 'done' | 'open' | 'todo'
export type Step = { key: 'evening' | 'restock' | 'review'; zh: string; en: string; to: string; state: StepState; line: string; meta?: string; warn?: string }

// GET /api/inventory-check/today: a live store's 晚盘 list, or the older shape before a store went live.
export type EveningDay = {
  live?: boolean
  items: Array<{ saved?: null | { matches: boolean; by: string | null; at: string }; check_id?: number | null; discrepancy?: number | null }>
}
// GET /api/restock/sessions/today
export type RestockSheet = { id: number; status: 'pending' | 'submitted' | 'picking' | 'completed'; created_at: string; completed_at: string | null; item_count: number; total_requested: number; total_found: number }
// GET /api/quick-sales (a manager's view of the store's day)
export type ReviewDay = {
  count: number; unreviewed_days: string[]
  review: { state: 'none' | 'reviewed' | 'changed' | 'pasted'; by: string | null; at: string | null; cash_counted_cents: number | null }
}

const clock = (timestamp: string | null | undefined) => torontoStamp(timestamp).split(' ')[1] || ''
const by = (name: string | null | undefined, timestamp: string | null | undefined) => [name, clock(timestamp)].filter(Boolean).join(' · ') || undefined

export function eveningStep(day: EveningDay): Step {
  const base = { key: 'evening' as const, zh: '晚盘', en: 'Evening count', to: '/stock/count' }
  const counted = day.items.filter(item => day.live ? item.saved : item.check_id != null)
  const differ = counted.filter(item => day.live ? !item.saved!.matches : !!item.discrepancy).length
  const total = day.items.length
  if (!total) return { ...base, state: 'done', line: '今天没有要数的热卖' }
  if (!counted.length) return { ...base, state: 'todo', line: `还没数 · ${total} 项热卖` }
  const last = day.live ? counted.map(item => item.saved!).sort((a, b) => a.at.localeCompare(b.at)).pop() : undefined
  const result = differ ? `${differ} 项不一样 🥲` : '全部对上 ✅'
  return counted.length < total
    ? { ...base, state: 'open', line: `数了 ${counted.length}/${total} 项 · ${result}`, meta: by(last?.by, last?.at) }
    : { ...base, state: 'done', line: `${total} 项都数了 · ${result}`, meta: by(last?.by, last?.at) }
}

const SHEET_STATUS: Record<RestockSheet['status'], string> = { pending: '录入中', submitted: '待拣货', picking: '拣货中', completed: '已完成' }

export function restockStep(sheets: RestockSheet[]): Step {
  const base = { key: 'restock' as const, zh: '夜间补货', en: 'Restock', to: '/restock' }
  if (!sheets.length) return { ...base, state: 'todo', line: '今晚还没有补货单' }
  // The newest sheet still being filled, picked or received is the one to go back to.
  const open = sheets.filter(sheet => sheet.status !== 'completed').sort((a, b) => b.created_at.localeCompare(a.created_at))
  if (open.length) {
    const sheet = open[0]
    return { ...base, state: 'open', to: `/restock?session_id=${sheet.id}`,
      line: `${open.length > 1 ? `${open.length} 张没做完 · ` : ''}${SHEET_STATUS[sheet.status]} · ${sheet.item_count} 种 · 申请 ${sheet.total_requested} 箱` }
  }
  const requested = sheets.reduce((sum, sheet) => sum + sheet.total_requested, 0)
  const found = sheets.reduce((sum, sheet) => sum + sheet.total_found, 0)
  const last = sheets.map(sheet => sheet.completed_at || '').sort().pop()
  return { ...base, state: 'done', line: `已完成 ${sheets.length} 张 · 申请 ${requested} 箱，找到 ${found}`, meta: by(null, last) }
}

export function reviewStep(day: ReviewDay): Step {
  const base = { key: 'review' as const, zh: '审核', en: 'Review the day', to: '/sales/quick' }
  const earlier = day.unreviewed_days.length ? `之前还有 ${day.unreviewed_days.length} 天没审核` : undefined
  const { review } = day
  if (review.state === 'reviewed') {
    const cash = review.cash_counted_cents != null ? `数到的现金 ${formatCents(review.cash_counted_cents)}` : '没填数到的现金'
    return { ...base, state: 'done', line: `已审核，库存已扣 · ${cash}`, meta: by(review.by, review.at), warn: earlier }
  }
  if (review.state === 'pasted') return { ...base, state: 'done', line: '这天贴过日报，库存按日报扣了', warn: earlier }
  if (review.state === 'changed') return { ...base, state: 'open', line: '审核后有改动，再审核一次', meta: by(review.by, review.at), warn: earlier }
  if (!day.count) return { ...base, state: 'done', line: '今天没有记一笔的销售', warn: earlier }
  return { ...base, state: 'todo', line: `${day.count} 笔还没审核 · 审核时填数到的现金`, warn: earlier }
}

export function leftText(steps: Step[]): string {
  const left = steps.filter(step => step.state !== 'done').length
  return left ? `还差 ${left} 项` : '都做完了'
}
