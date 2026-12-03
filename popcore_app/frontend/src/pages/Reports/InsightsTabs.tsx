import { Link, useSearchParams } from 'react-router-dom'

// 报表 Insights tabs (Figma Insights): 概览 Overview · 明细报表 Detailed reports. 核对旧名称 Past names is a tab of
// 销售 → 名称 Names now (popcore-work#211). The selected dates carry over between tabs.
export default function InsightsTabs({ dates }: { dates: string }) {
  const [params] = useSearchParams()
  const active = params.has('report') ? 'reports' : 'overview'
  const tabs = [
    { key: 'overview', to: `/reports${dates ? `?${dates}` : ''}`, zh: '概览', en: 'Overview' },
    { key: 'reports', to: `/reports?report=inventory${dates ? `&${dates}` : ''}`, zh: '明细报表', en: 'Detailed reports' },
  ]
  return <nav className="pc-page-tabs" aria-label="Insights sections">
    {tabs.map(tab => <Link key={tab.key} to={tab.to} aria-current={active === tab.key ? 'page' : undefined}>{tab.zh} <span>{tab.en}</span></Link>)}
  </nav>
}
