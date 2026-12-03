import { Suspense, useEffect, useState, type ComponentProps, type ComponentType } from 'react'
import { Routes, Route, Navigate, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { useAuth0 } from '@auth0/auth0-react'
import { ConfigProvider, Modal } from 'antd'

import ProtectedRoute from './auth/ProtectedRoute'
import { useHasRole, type Role } from './auth/useRole'
import { useInventoryVisible } from './auth/useInventoryVisible'
import AppLayout from './components/AppLayout'
import ErrorBoundary from './components/ErrorBoundary'
import { lazyPage } from './lib/lazyPage'
import MoreMenu from './components/MoreMenu'
import { resetAuthWarnings, setTokenGetter } from './api/client'
import { useAppStore, ALL_STORES } from './store'
import type { Store } from './store'
import client from './api/client'
import { operationsTheme } from './theme/operations'
import './styles/operations.css'
import { hereState } from './lib/returnTo'
import { keepDrop } from './lib/keep'
import { movedAddresses, movedToNames } from './lib/navigation'
import PagePlaceholder from './components/pc/PagePlaceholder'
import Unauthorized, { NoAccess } from './pages/Unauthorized'

// Each page sits in its own Suspense. A section switch then draws the frame (top bar, the tapped tab) and the
// placeholder at once; with one shared Suspense React held the old page, unchanged, until the new page file arrived.
function lazyScreen<T extends ComponentType<any>>(load: () => Promise<{ default: T }>) {
  const Page = lazyPage(load) as ComponentType<any>
  return function Screen(props: ComponentProps<T>) {
    return <Suspense fallback={<PagePlaceholder />}><Page {...props} /></Suspense>
  }
}

const SchedulePage=lazyScreen(()=>import('./pages/Schedule'))
const HomePage=lazyScreen(()=>import('./pages/Home'))
const CheckoutPage=lazyScreen(()=>import('./pages/Sales/Checkout'))
const QuickSalePage=lazyScreen(()=>import('./pages/Sales/QuickSale'))
const MoveStockPage=lazyScreen(()=>import('./pages/Stock/Move'))
const SpecialOrdersPage=lazyScreen(()=>import('./pages/SpecialOrders'))
const CashExchangePage=lazyScreen(()=>import('./pages/Home/EventEntry'))
const StoreSummary=lazyScreen(()=>import('./pages/Home/StoreSummary'))
const ProductsPage=lazyScreen(()=>import('./pages/Products'))
const CloverMatchingPage=lazyScreen(()=>import('./pages/Products/CloverMatching'))
const SeriesCatalogPage=lazyScreen(()=>import('./pages/Products/SeriesCatalog'))
const DesignPricesPage=lazyScreen(()=>import('./pages/Products/DesignPrices'))
const PopmartPricesPage=lazyScreen(()=>import('./pages/Products/PopmartPrices'))
const StockPage=lazyScreen(()=>import('./pages/Stock'))
const SeriesInventory=lazyScreen(()=>import('./pages/Stock/SeriesInventory'))
const GoodsPage=lazyScreen(()=>import('./pages/Stock/Goods'))
const RestockPage=lazyScreen(()=>import('./pages/Restock'))
const CountHub=lazyScreen(()=>import('./pages/Stock/CountHub'))
const CountPage=lazyScreen(()=>import('./pages/Count'))
const SectionsPage=lazyScreen(()=>import('./pages/Count/Sections'))
const SectionCountPage=lazyScreen(()=>import('./pages/Count/SectionCount'))
const LossPage=lazyScreen(()=>import('./pages/Stock/LossPage'))
const ValuePage=lazyScreen(()=>import('./pages/Stock/ValuePage'))
const SalesPage=lazyScreen(()=>import('./pages/Sales'))
const ReportStockPage=lazyScreen(()=>import('./pages/Sales/ReportStock'))
const NamesPage=lazyScreen(()=>import('./pages/Sales/Names'))
const WebsitePage=lazyScreen(()=>import('./pages/Website'))
const WebOrderRecordsPage=lazyScreen(()=>import('./pages/Sales/WebOrderRecords'))
const WebOrdersPage=lazyScreen(()=>import('./pages/WebOrders'))
const WatchListPage=lazyScreen(()=>import('./pages/WatchList'))
const ActivityPage=lazyScreen(()=>import('./pages/Activity'))
const WatchPage=lazyScreen(()=>import('./pages/Watch'))
const StaffDiscountsPage=lazyScreen(()=>import('./pages/StaffDiscounts'))
const DexHome=lazyScreen(()=>import('./pages/Dex'))
const DexEntryPage=lazyScreen(()=>import('./pages/Dex/DexEntry'))
const DexUnlinkedPage=lazyScreen(()=>import('./pages/Dex/DexUnlinked'))
const DexSyncPage=lazyScreen(()=>import('./pages/Dex/DexSync'))
const SaleDocumentPage=lazyScreen(()=>import('./pages/Sales/SaleDocument'))
const PaymentEvidencePage=lazyScreen(()=>import('./pages/Sales/PaymentEvidence'))
const ClosingPage=lazyScreen(()=>import('./pages/Closing'))
const CloseoutPage=lazyScreen(()=>import('./pages/Closeout'))
const UsersPage=lazyScreen(()=>import('./pages/Users'))
const SettingsPage=lazyScreen(()=>import('./pages/Settings'))
// An empty table, list or picker: one quiet line, no picture (antd's default is a drawing and English "No data").
const quietEmpty = () => <p className="pc-quiet pc-empty">没有内容 <small>Nothing here</small></p>

const NotFound=lazyScreen(()=>import('./pages/NotFound'))
const InventoryHidden=lazyScreen(()=>import('./pages/InventoryHidden'))
const TradesPage=lazyScreen(()=>import('./pages/Trades'))
const TradeCasePage=lazyScreen(()=>import('./pages/Trades/TradeCase'))
const ReportsPage=lazyScreen(()=>import('./pages/Reports'))

// An old address opens the screen that took its place (popcore-work#210). Someone that screen is closed to goes
// home, so a redirect never ends on a page the person cannot open. `keepQuery` carries what the old address asked
// for (a pasted day, dates, a search) to the new screen.
function Moved({ to, minRole = 'staff', keepQuery = false }: { to: string; minRole?: Role; keepQuery?: boolean }) {
  const open = useHasRole(minRole), { search } = useLocation()
  return <Navigate to={open || to === '/' ? `${to}${keepQuery ? search : ''}` : '/'} replace />
}

// The old 收工 gave way to 收工 Close out (/closeout). A saved closing still opens by its link
// (/closing?closing_id=…), so the rows in 报表 and 待处理 that point at one stay readable.
function ClosingRoute() {
  const [params] = useSearchParams()
  return params.has('closing_id') ? <RoleRoute minRole="staff" element={<ClosingPage />} /> : <Moved to={movedAddresses['/closing']} />
}

// 历史日报 shows a day by ?date=; the separate day page is gone and its top-ten chart sits in that day's view.
function SalesDayMoved() {
  const { date } = useParams()
  return <Moved minRole="admin" to={`/sales?date=${encodeURIComponent(date ?? '')}`} />
}

function RoleRoute({ minRole, element }: { minRole: Role; element: React.ReactNode }) {
  return useHasRole(minRole) ? <>{element}</> : <Unauthorized closedFor={minRole} />
}

// 网站订单 is the store computer's (the 查看者 account) and the admin's (owner, 2026-11-26): closed to staff and managers.
function BoardRoute({ element }: { element: React.ReactNode }) {
  const staff = useHasRole('staff'), admin = useHasRole('admin')
  return !staff || admin ? <>{element}</> : <Unauthorized closedFor="board" />
}

// 库存 and the tools reached from it (盘点, 损耗, 收货, 调拨) need 库存查看 at the selected store. `readOnly` pages
// (the 库存 lists) also open for a 查看者 Viewer with 库存查看, a counter account (owner, 2026-11-19): they show
// their changing buttons to staff only, and the server takes changes from staff and above only.
function InventoryRoute({ element, readOnly = false }: { element: React.ReactNode; readOnly?: boolean }) {
  const staff = useHasRole('staff'), visible = useInventoryVisible()
  const storesLoaded = useAppStore(state => state.stores.length > 0)
  if (!staff && !readOnly) return <Unauthorized closedFor="staff" />
  if (visible) return <>{element}</>
  return storesLoaded ? <InventoryHidden /> : <PagePlaceholder />
}

function AppInner() {
  const { getAccessTokenSilently, isAuthenticated, loginWithRedirect, user } = useAuth0()
  const { setSeries, setProductTypes, setStores, setSelectedStore, selectedStore, clearAvailabilityDrafts } = useAppStore()
  const [bootstrapError, setBootstrapError] = useState(false)
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0)
  const location = useLocation()

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (Object.values(useAppStore.getState().availabilityDrafts).some(draft => draft.dirty)) { event.preventDefault(); event.returnValue = '' }
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])

  useEffect(() => {
    setTokenGetter(() =>
      getAccessTokenSilently({ authorizationParams: { audience: import.meta.env.VITE_AUTH0_AUDIENCE as string } })
    )
    const reauthenticate = () => {
      loginWithRedirect({ appState: hereState() }).catch(() => {
        Modal.error({
          title: 'Unable to start sign-in',
          content: 'Check the Auth0 configuration or connection, then retry.',
          okText: 'Retry',
          onOk: reauthenticate,
        })
      })
    }
    window.addEventListener('popcore:reauthenticate', reauthenticate)
    return () => {
      window.removeEventListener('popcore:reauthenticate', reauthenticate)
      setTokenGetter(null)
    }
  }, [getAccessTokenSilently, loginWithRedirect])

  useEffect(() => {
    resetAuthWarnings()
    keepDrop()  // the last answers each screen kept belong to the person who was signed in
    clearAvailabilityDrafts()
    setSeries([])
    setProductTypes([])
    setStores([])
    setBootstrapError(false)
  }, [user?.sub, setProductTypes, setSeries, setStores, clearAvailabilityDrafts])

  useEffect(() => {
    if (!isAuthenticated) return
    let current = true
    setBootstrapError(false)
    Promise.all([
      client.get('/series'),
      client.get('/product_types'),
      client.get('/stores'),
    ]).then(([seriesResponse, typesResponse, storesResponse]) => {
      if (!current) return
      setSeries(seriesResponse.data)
      setProductTypes(typesResponse.data)
      const stores: Store[] = storesResponse.data
      setStores(stores)
      if (stores.length === 0) return
      // Keep persisted selection if still valid (including ALL), else default to ALL
      const valid = selectedStore && (
        selectedStore.code === 'ALL' ||
        stores.find(s => s.code === selectedStore.code)
      )
      if (!valid) setSelectedStore(ALL_STORES)
    }).catch(() => {
      if (current) setBootstrapError(true)
    })
    return () => { current = false }
  }, [bootstrapAttempt, isAuthenticated, user?.sub]) // eslint-disable-line react-hooks/exhaustive-deps

  if (bootstrapError) {
    const errorApp = (
      <AppLayout key={user?.sub}>
        <NoAccess zh="门店资料没有加载出来" en="Unable to load store setup" why="检查网络后再试一次。" whyEn="Check your connection, then retry.">
          <button type="button" className="pc-btn pc-btn-ink" onClick={() => setBootstrapAttempt(n => n + 1)}>重试 Retry</button>
        </NoAccess>
      </AppLayout>
    )
    return <ConfigProvider theme={operationsTheme} button={{ autoInsertSpace: false }} renderEmpty={quietEmpty}>{errorApp}</ConfigProvider>
  }

  const routedApp = (
    <AppLayout key={user?.sub}>
      <ErrorBoundary resetKey={location.pathname}>
        <Suspense fallback={<PagePlaceholder />}><Routes>
          <Route path="/"               element={<RoleRoute minRole="viewer"  element={<HomePage />} />} />
          {Object.entries(movedAddresses).filter(([from]) => from !== '/closing').map(([from, to]) =>
            <Route key={from} path={from} element={<Moved to={to} />} />)}
          <Route path="/checkout" element={<RoleRoute minRole="staff" element={<CheckoutPage />} />} />
          <Route path="/checkout/cash-exchange" element={<RoleRoute minRole="staff" element={<CashExchangePage />} />} />
          <Route path="/checkout/:id" element={<RoleRoute minRole="staff" element={<CheckoutPage />} />} />
          <Route path="/special-orders" element={<RoleRoute minRole="staff" element={<SpecialOrdersPage />} />} />
          <Route path="/stock/loss" element={<RoleRoute minRole="manager" element={<InventoryRoute element={<LossPage />} />} />} />
          <Route path="/stock/value" element={<RoleRoute minRole="admin" element={<InventoryRoute element={<ValuePage />} />} />} />
          <Route path="/stock/count" element={<RoleRoute minRole="staff" element={<CountHub />} />} />
          <Route path="/count" element={<InventoryRoute element={<CountPage />} />} />
          <Route path="/count/sections" element={<RoleRoute minRole="manager" element={<InventoryRoute element={<SectionsPage />} />} />} />
          <Route path="/count/sections/:id" element={<RoleRoute minRole="manager" element={<InventoryRoute element={<SectionCountPage />} />} />} />
          <Route path="/summary" element={<RoleRoute minRole="staff" element={<StoreSummary />} />} />
          <Route path="/products"       element={<ProductsPage />} />
          <Route path="/products/series" element={<SeriesCatalogPage />} />
          <Route path="/products/clover-matching" element={<RoleRoute minRole="manager" element={<CloverMatchingPage />} />} />
          <Route path="/products/design-prices" element={<RoleRoute minRole="manager" element={<DesignPricesPage />} />} />
          <Route path="/products/popmart-prices" element={<RoleRoute minRole="manager" element={<PopmartPricesPage />} />} />
          <Route path="/stock"          element={<InventoryRoute readOnly element={<SeriesInventory />} />} />
          <Route path="/stock/products" element={<InventoryRoute readOnly element={<StockPage />} />} />
          <Route path="/goods/receiving" element={<InventoryRoute element={<GoodsPage initialTab="receiving" />} />} />
          <Route path="/goods/transfers" element={<InventoryRoute element={<GoodsPage initialTab="transfers" />} />} />
          <Route path="/goods/counts"    element={<InventoryRoute element={<GoodsPage initialTab="counts" />} />} />
          <Route path="/restock"        element={<RoleRoute minRole="staff"   element={<RestockPage />} />} />
          <Route path="/sales/quick"    element={<RoleRoute minRole="staff"   element={<QuickSalePage />} />} />
          <Route path="/move"           element={<RoleRoute minRole="staff"   element={<MoveStockPage />} />} />
          <Route path="/sales/documents/:id" element={<RoleRoute minRole="staff" element={<SaleDocumentPage />} />} />
          <Route path="/sales/payments/:id/evidence" element={<RoleRoute minRole="staff" element={<PaymentEvidencePage />} />} />
          <Route path="/closing"        element={<ClosingRoute />} />
          {/* 收工 Close out (owner, 2026-11-28): 晚盘, 夜间补货 and the 审核 on one page. */}
          <Route path="/closeout"       element={<RoleRoute minRole="staff" element={<CloseoutPage />} />} />
          <Route path="/trades"         element={<RoleRoute minRole="staff" element={<TradesPage />} />} />
          <Route path="/trades/cases/:id" element={<RoleRoute minRole="staff" element={<TradeCasePage />} />} />
          {/* Sales, reports, stock value, 动态 and the 网站 page are the admin's (owner, 2026-11-26). */}
          <Route path="/reports"        element={<RoleRoute minRole="admin" element={<ReportsPage />} />} />
          <Route path="/sales"          element={<RoleRoute minRole="admin" element={<SalesPage />} />} />
          <Route path="/sales/day/:date" element={<SalesDayMoved />} />
          <Route path="/sales/web-orders" element={<RoleRoute minRole="admin" element={<WebOrderRecordsPage />} />} />
          <Route path="/sales/report-stock" element={<RoleRoute minRole="admin" element={<ReportStockPage />} />} />
          {/* 名称 Names (popcore-work#211): 名称记忆 · 名称对应 · 核对旧名称 on one screen, the admin's as each was. */}
          <Route path="/sales/names" element={<RoleRoute minRole="admin" element={<NamesPage />} />} />
          <Route path="/sales/names/:tab" element={<RoleRoute minRole="admin" element={<NamesPage />} />} />
          {Object.entries(movedToNames).map(([from, to]) =>
            <Route key={from} path={from} element={<Moved minRole="admin" keepQuery to={to} />} />)}
          <Route path="/website" element={<RoleRoute minRole="admin" element={<WebsitePage />} />} />
          <Route path="/web-orders" element={<BoardRoute element={<WebOrdersPage />} />} />
          <Route path="/watch-list" element={<RoleRoute minRole="viewer" element={<WatchListPage />} />} />
          <Route path="/activity" element={<RoleRoute minRole="admin" element={<ActivityPage />} />} />
          <Route path="/watch" element={<RoleRoute minRole="manager" element={<WatchPage />} />} />
          <Route path="/staff-discounts" element={<RoleRoute minRole="staff" element={<StaffDiscountsPage />} />} />
          <Route path="/dex" element={<RoleRoute minRole="viewer" element={<DexHome />} />} />
          <Route path="/dex/unlinked" element={<RoleRoute minRole="viewer" element={<DexUnlinkedPage />} />} />
          <Route path="/dex/sync" element={<RoleRoute minRole="manager" element={<DexSyncPage />} />} />
          <Route path="/dex/:id" element={<RoleRoute minRole="viewer" element={<DexEntryPage />} />} />
          <Route path="/users"          element={<RoleRoute minRole="admin"   element={<UsersPage />} />} />
          <Route path="/settings"       element={<RoleRoute minRole="admin"   element={<SettingsPage />} />} />
          {/* The store computer's 查看者 Viewer account has no shifts (owner, 2026-11-24). */}
          <Route path="/schedule"       element={<RoleRoute minRole="staff"   element={<SchedulePage />} />} />
          <Route path="/more"           element={<MoreMenu />} />
          <Route path="*"               element={<NotFound />} />
        </Routes></Suspense>
      </ErrorBoundary>
    </AppLayout>
  )
  return <ConfigProvider theme={operationsTheme} button={{ autoInsertSpace: false }} renderEmpty={quietEmpty}>{routedApp}</ConfigProvider>
}

export default function App() {
  return (
    <ConfigProvider theme={operationsTheme} button={{ autoInsertSpace: false }} renderEmpty={quietEmpty}>
      <ProtectedRoute>
        <AppInner />
      </ProtectedRoute>
    </ConfigProvider>
  )
}
