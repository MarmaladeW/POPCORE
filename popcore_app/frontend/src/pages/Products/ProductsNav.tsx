import { Link, useLocation } from 'react-router-dom'
import { useHasRole } from '../../auth/useRole'

// Products tabs (Figma Products desktop): 目录 Catalog · 整端·确认款 Sets & designs, and for managers 确认款价格 Design prices
// (owner, 2026-11-12) and POP MART 价格 POP MART prices (owner, 2026-11-25). Clover 对应 Matching, the one-off review
// from before the opening count, left the tabs (popcore-work#211): its address still opens, and 销售 → 名称 links to it.
export function ProductsTabs() {
  const path = useLocation().pathname
  const manager = useHasRole('manager')
  const tabs = [
    { to: '/products', zh: '目录', en: 'Catalog' },
    { to: '/products/series', zh: '整端·确认款', en: 'Sets & designs' },
    ...(manager ? [{ to: '/products/design-prices', zh: '确认款价格', en: 'Design prices' },
      { to: '/products/popmart-prices', zh: 'POP MART 价格', en: 'POP MART prices' }] : []),
  ]
  return <nav className="pc-page-tabs" aria-label="Products sections">
    {tabs.map(tab => <Link key={tab.to} to={tab.to} aria-current={path === tab.to ? 'page' : undefined}>{tab.zh} <span>{tab.en}</span></Link>)}
  </nav>
}
