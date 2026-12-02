import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import client from '../../api/client'
import Icon, { type IconName } from '../../components/pc/Icon'
import { useHasRole } from '../../auth/useRole'
import { useAppStore } from '../../store'

// Whether the selected store has a claw machine location (only DT today).
export function useHasClaw() {
  const store = useAppStore(state => state.selectedStore)
  const [result, setResult] = useState<{ code?: string; claw: boolean }>()
  useEffect(() => {
    if (!store || store.code === 'ALL') return
    const controller = new AbortController()
    client.get<Array<{ code: string }>>('/inventory/locations', { params: { store_code: store.code }, signal: controller.signal })
      .then(response => setResult({ code: store.code, claw: response.data.some(location => location.code === 'claw') }))
      .catch(() => { if (!controller.signal.aborted) setResult({ code: store.code, claw: false }) })
    return () => controller.abort()
  }, [store])
  return !!store && result?.code === store.code && result.claw
}

const links: Array<{ to: string; zh: string; en: string; icon: IconName; claw?: boolean; manager?: boolean }> = [
  { to: '/count', zh: '盘点', en: 'Stocktake', icon: 'check' },
  // 移货 (owner, 2026-11-24) is the one way to move goods: 入库, 调拨 and the claw buttons left this row; their pages
  // keep their routes and records.
  { to: '/move', zh: '移货', en: 'Move stock', icon: 'swap' },
  { to: '/stock/count', zh: '晚盘', en: 'Evening count', icon: 'count' },
  // Managers keep 损耗: the month's losses (移货 → 不在了 lands there too) and the damaged pile to deal with.
  { to: '/stock/loss', zh: '损耗', en: 'Loss', icon: 'loss', manager: true },
]

// Inventory's tools (Figma: 入库 · 调拨 · 晚盘 in the header on desktop, a row on phone), with 盘点 first
// and 损耗 last, for managers and admins only.
export default function InventoryNav({ hasClaw, phone }: { hasClaw: boolean; phone: boolean }) {
  const path = useLocation().pathname
  const manager = useHasRole('manager'), staff = useHasRole('staff')
  // Every tool here changes stock: a 查看者 Viewer counter account (owner, 2026-11-19) gets none of them.
  if (!staff) return null
  return <nav className={phone ? 'pc-inv-nav pc-inv-nav-phone' : 'pc-inv-nav'} aria-label="Inventory sections">
    {links.filter(link => (!link.claw || hasClaw) && (!link.manager || manager)).map(link => <Link key={link.to} to={link.to} className="pc-btn" aria-current={path === link.to ? 'page' : undefined}>
      <Icon name={link.icon} size={18} />{link.zh} <small>{link.en}</small>
    </Link>)}
  </nav>
}
