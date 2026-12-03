import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom'

import Explain from '../../components/pc/Explain'
import Icon from '../../components/pc/Icon'
import PageHeader from '../../components/pc/PageHeader'
import { useIsPhone } from '../../components/pc/useIsPhone'
import { useAppStore } from '../../store'
import AliasManager from './AliasManager'
import HistoricalMatchReview from './HistoricalMatchReview'
import NamePicks from './NamePicks'
import './historicalReports.css'
import './names.css'

// One line of what each tab is for; 说明 opens the rest when the line cannot hold it.
const tabs = [
  { key: 'picks', to: '/sales/names', zh: '名称记忆', en: 'Name picks',
    why: '粘贴日报时选过的名字：同一家店、同一个分区再出现时自动确认。 Names picked while pasting: confirmed by itself at the same store and section; anywhere else the paste asks once, already picked.' },
  { key: 'aliases', to: '/sales/names/aliases', zh: '名称对应', en: 'Name mappings',
    why: '所有门店通用：日报里写这个名字，就是这个产品。 For every store: a report that writes this name means this product. The same list as a product’s 别名.' },
  { key: 'past', to: '/sales/names/past', zh: '核对旧名称', en: 'Past names',
    why: '把已保存的日报行改到对的产品；原名、数量和保存的价格不变。 Re-point a saved report row to the right product: its name, quantities and saved prices stay.' },
]

// 名称 Names (popcore-work#211): the three lists that answer "which product does this 日报 name mean" on one screen,
// opened from 历史日报. Each tab is the screen it was (/sales/name-picks, the 名称对应 panel, /sales/matching), with
// the same requests; the tab is in the address (/sales/names, /sales/names/aliases, /sales/names/past).
export default function NamesPage() {
  const { tab = 'picks' } = useParams()
  const [params] = useSearchParams()
  const store = useAppStore(state => state.selectedStore)
  const phone = useIsPhone()
  const current = tabs.find(entry => entry.key === tab)
  if (!current) return <Navigate to="/sales/names" replace />
  // A phone opens one pasted report on its own page: only that report, and a way back to the list.
  const report = current.key === 'picks' && params.has('store') && params.has('date')
  const focused = phone && report
  return <div className="pc-names">
    <PageHeader title="名称" sub={`Names · ${store?.name || 'All stores'}`}
      back={report ? { label: '日报 Pastes', to: '/sales/names' } : { label: '历史日报', to: '/sales' }} />
    {!phone && <Link className="pc-hist-back" to="/sales"><Icon name="back" size={14} />历史日报 Historical reports</Link>}
    {!focused && <>
      <nav className="pc-page-tabs" aria-label="Names sections">
        {tabs.map(entry => <Link key={entry.key} to={entry.to} aria-current={entry === current ? 'page' : undefined}>{entry.zh} <span>{entry.en}</span></Link>)}
      </nav>
      <Explain key={current.key}>{current.why}</Explain>
    </>}
    {current.key === 'picks' ? <NamePicks /> : current.key === 'aliases' ? <AliasManager /> : <HistoricalMatchReview />}
    {!focused && <p className="pc-names-foot"><Link to="/products/clover-matching">Clover 对应 · 开店前的一次性核对 <span className="pc-desk-only">One-off review from before the opening count</span></Link></p>}
  </div>
}
