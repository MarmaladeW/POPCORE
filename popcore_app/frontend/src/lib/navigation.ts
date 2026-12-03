// Menu model for the desktop rail, the phone bottom bar and the 更多 page (Figma "Menus" page).
// /trades left the menus and keeps its route. 夜间补货 (/restock) and 晚盘 open from 收工. Old addresses whose screen was
// replaced open the screen that took its place (`movedAddresses` below).

// inventory: 库存查看 at the selected store (always true for managers and admins).
// operations: 门店操作权限 Store operations access at some store.
// A 查看者 Viewer is the store computer's account (owner, 2026-11-24: "specific for the store computer, where it is able to
// see the order we need to prepare in store, see the stock, dex, no need for shift, able to view products"): 网站订单 and
// 库存 at the stores an admin ticked as 店铺电脑 in Users, the watch list, Products and the Dex. No 排班, nothing to edit.
// checkout: 买单 at the selected store; false for staff until its Clover is connected (owner, 2026-11-20).
export type NavAccess = { staff: boolean; manager: boolean; admin: boolean; inventory: boolean; operations?: boolean; checkout?: boolean }

// 买单 for staff who take checkouts at the selected store; managers and admins always have it.
const checkoutFor = (access: NavAccess): NavItem[] => access.checkout === false && !access.manager ? [] : [item.checkout]

// What the store computer looks at besides Products and the Dex. Its home is 网站订单, so 首页 shows only until a store
// is ticked for it.
const counterItems = (access: NavAccess): NavItem[] =>
  [...(access.operations ? [item.webOrders] : [item.home]), ...(access.inventory ? [item.stock] : [])]
export type NavIcon = 'home' | 'pay' | 'in' | 'box' | 'swap' | 'doc' | 'chart' | 'cal' | 'grid' | 'user' | 'gear' | 'gift' | 'count' | 'web' | 'eye' | 'clock' | 'check' | 'alert'
export type NavItem = { key: string; zh: string; en: string; icon: NavIcon; note?: string }
export type NavGroup = { label: string; items: NavItem[] }

const item = {
  home: { key: '/', zh: '首页', en: 'Home', icon: 'home' },
  checkout: { key: '/checkout', zh: '买单', en: 'Checkout', icon: 'pay' },
  // One way to move goods (owner, 2026-11-24): it stands in for 入店, 补货, 入库, 调拨, the claw buttons and 损耗.
  // 入店, 入 display and the claw page now open 移货 (`movedAddresses`); their records stay in 汇总 and 库存.
  move: { key: '/move', zh: '移货', en: 'Move stock', icon: 'swap' },
  summary: { key: '/summary', zh: '汇总', en: 'Summary', icon: 'doc' },
  stock: { key: '/stock', zh: '库存', en: 'Inventory', icon: 'box', note: '盘点、晚盘' },
  // 收工 Close out (owner, 2026-11-28: "补货, 晚盘, and some other feature all belong to the closeout"): the night's jobs
  // on one page, 晚盘, 夜间补货 and, for a 店长, the 审核 in 记一笔. Without 库存查看 it is the way to 晚盘 (owner, 2026-11-01:
  // the 库存 entry opened 晚盘 only).
  closeout: { key: '/closeout', zh: '收工', en: 'Close out', icon: 'check', note: '晚盘、补货、审核' },
  // The shop computer's pickup and delivery orders from popcore.ca (owner, 2026-11-19). The store computer and admins
  // only (owner, 2026-11-26: "网站订单 pick board close to staff but available to viewer which is store computer").
  webOrders: { key: '/web-orders', zh: '网站订单', en: 'Web orders', icon: 'web' },
  // Photos and notes of people who stole from the stores (owner, 2026-11-19: "so everyone can recognize the people that
  // stole from the store ... also something showing in the store computer"): every role, the counter account included.
  watchList: { key: '/watch-list', zh: '可疑人员', en: 'Watch list', icon: 'eye' },
  // Who did what at the store, like the group chat (owner, 2026-11-20). Admins only (owner, 2026-11-26).
  activity: { key: '/activity', zh: '动态', en: 'Activity', icon: 'clock' },
  // 销售 opens its first tab, 每日汇总; 历史日报 (/sales) is its other tab, and 名称 Names (/sales/names) opens from it. Admins only (owner, 2026-11-26): a manager
  // has 汇总 (their own records) like staff. The old 收工 (/closing) left the menus on 2026-11-27 (owner: "Drop 收工
  // instead"); the 收工 above took its place on 2026-11-28, and /closing now opens it. A saved closing still opens
  // by its link (/closing?closing_id=…).
  sales: { key: '/summary', zh: '销售', en: 'Sales', icon: 'doc', note: '汇总、历史日报' },
  // 正式员工 and above have 4 员工折扣 a month (owner, 2026-11-19): staff see their own uses, managers keep the record.
  staffDiscounts: { key: '/staff-discounts', zh: '员工折扣', en: 'Staff discounts', icon: 'user' },
  // What POPCORE noticed by itself (losses, count gaps, cash gaps), and the phone notification switch for it: 店长
  // and admins (owner, 2026-11-27: "fix the small issues"; before, a 店长 needed the address).
  alerts: { key: '/watch', zh: '异常提醒', en: 'Alerts', icon: 'alert', note: '店长' },
  reports: { key: '/reports', zh: '报表', en: 'Insights', icon: 'chart', note: '管理员' },
  // popcore.ca stock sync and web orders (owner, 2026-11-01). Admins only (owner, 2026-11-26).
  website: { key: '/website', zh: '网站', en: 'Website', icon: 'web', note: '管理员' },
  schedule: { key: '/schedule', zh: '排班', en: 'Schedule', icon: 'cal' },
  products: { key: '/products', zh: '产品', en: 'Products', icon: 'grid', note: '系列与款式' },
  // The book of companies, IPs, series, products and designs (owner, 2026-11-12); any signed-in role reads it.
  dex: { key: '/dex', zh: '图鉴', en: 'Dex', icon: 'gift', note: '公司、IP、系列' },
  users: { key: '/users', zh: '员工', en: 'Users', icon: 'user', note: '管理员' },
  settings: { key: '/settings', zh: '设置', en: 'Settings', icon: 'gear', note: '管理员' },
} satisfies Record<string, NavItem>

// In no menu, still their own pages: Trades by its address, 夜间补货 from 收工.
export const removedFromMenus = ['/trades', '/restock']

// Old addresses that open the screen that took their place (popcore-work#210), so a bookmark or an old link still
// lands somewhere and no screen exists twice. Everything they recorded stays readable: closings by their link
// (/closing?closing_id=…, which App.tsx still opens as the record), 补录 sales at /sales/documents/<id>, claw and
// display records in 汇总, what is in the machine in 库存. /sales/day/<date> opens that day in 历史日报 (App.tsx).
export const movedAddresses: Record<string, string> = {
  '/today': '/', '/closing': '/closeout', '/sales/entry': '/checkout',
  '/incoming': '/move', '/incoming/display': '/move', '/claw': '/move', '/stock/claw': '/move',
}

// 名称记忆 and 核对旧名称 are tabs of 名称 Names now, beside 名称对应 (popcore-work#211): one screen for "which product
// does this 日报 name mean". The admin's, as each was; what the old address asked for (a pasted day, dates, a search)
// carries over. Kept apart from `movedAddresses`, whose screens every staff menu offers.
export const movedToNames: Record<string, string> = { '/sales/name-picks': '/sales/names', '/sales/matching': '/sales/names/past' }

export function railGroups(access: NavAccess): NavGroup[] {
  if (!access.staff) return [
    { label: '日常', items: [...counterItems(access), item.watchList] },
    { label: '查看', items: [item.products, item.dex] },
  ]
  // Only admins have 动态, 销售, 报表, 网站 and 网站订单 (owner, 2026-11-26); a manager's menu is the staff one.
  const daily: NavItem[] = [item.home]
  if (access.admin) daily.push(item.checkout, item.move, item.stock, item.closeout, item.webOrders, item.activity)
  else if (access.inventory) daily.push(...checkoutFor(access), item.move, item.summary, item.stock, item.closeout, item.staffDiscounts)
  else daily.push(...checkoutFor(access), item.move, item.summary, item.closeout, item.staffDiscounts)
  daily.push(item.watchList)
  const planning: NavItem[] = [item.schedule, item.products, item.dex, ...(access.manager ? [item.alerts] : []),
    ...(access.admin ? [item.users, item.settings] : [])]
  return [
    { label: '日常', items: daily },
    ...(access.admin ? [{ label: '查看', items: [item.sales, item.staffDiscounts, item.reports, item.website] }] : []),
    { label: access.manager ? '计划与管理' : '计划', items: planning },
  ]
}

export function moreItems(access: NavAccess): NavItem[] {
  return [
    ...(access.staff ? [item.move, ...(access.inventory ? [item.stock] : []), item.closeout, ...(access.admin ? [item.webOrders, item.activity] : [item.staffDiscounts])]
      : counterItems(access).filter(entry => entry !== item.home)),
    item.watchList,
    item.products,
    item.dex,
    ...(access.manager ? [item.alerts] : []),
    ...(access.admin ? [item.sales, item.staffDiscounts, item.reports, item.website, item.users, item.settings] : []),
  ]
}

// Phone bottom bar: 首页 · 买单 · 排班 · 更多. When the open page lives under 更多, it shows as
// its own tab before 排班 (Figma "Phone bottom bar · 5 tabs (库存)"). The store computer: 网站订单 · 库存 · 产品 · 更多.
export function bottomItems(access: NavAccess, active: string): NavItem[] {
  if (!access.staff) {
    const tabs = [...counterItems(access), item.products]
    const promoted = moreItems(access).find(entry => entry.key === active && !tabs.includes(entry))
    return [...tabs.slice(0, -1), ...(promoted ? [promoted] : []), item.products]
  }
  const promoted = moreItems(access).find(entry => entry.key === active)
  return [item.home, ...checkoutFor(access), ...(promoted ? [promoted] : []), item.schedule]
}

// Pages reached from inside Inventory: 晚盘. 盘点 (/count) has its own address; the claw machine is a place in 库存's list.
export const inventorySections = ['/stock/count']

// Pages reached from inside Checkout (a row on phone, a tab on desktop).
export const checkoutSections = ['/sales/quick', '/special-orders', '/checkout/cash-exchange', '/checkout/history']

export function activeSection(pathname: string, manager: boolean, inventory = true): string {
  if (!inventory && (pathname === '/stock/count' || pathname === '/goods/counts')) return '/closeout'
  if (pathname === '/restock') return '/closeout'
  // 盘点 Stocktake and its 分区盘点 are 库存's (owner, 2026-12-01: one 盘点, opened from 库存).
  if (pathname === '/count' || pathname.startsWith('/count/')) return '/stock'
  if (pathname === '/checkout/history' || pathname === '/sales/quick' || pathname === '/special-orders' || pathname === '/checkout/cash-exchange') return '/checkout'
  if (pathname === '/closing' || pathname === '/sales' || pathname === '/sales/report-stock' || pathname === '/sales/web-orders') return '/summary'
  // 名称 Names opens from 历史日报, so it is 销售's; 核对旧名称 used to light up 报表.
  if (pathname === '/sales/names' || pathname.startsWith('/sales/names/') || pathname in movedToNames) return '/summary'
  if (pathname.startsWith('/goods/receiving') || pathname.startsWith('/goods/transfers')) return '/move'
  if (pathname.startsWith('/goods/')) return '/stock'
  if (pathname.startsWith('/trades/cases/')) return '/trades'
  if (pathname.startsWith('/sales/documents/') || pathname.startsWith('/sales/payments/')) {
    return manager ? '/summary' : '/checkout'
  }
  if (pathname.startsWith('/products/')) return '/products'
  if (pathname.startsWith('/stock/')) return '/stock'
  return pathname === '/' ? '/' : `/${pathname.split('/')[1]}`
}

export function navItem(key: string): NavItem | undefined {
  return Object.values(item).find(entry => entry.key === key)
}

// Home tiles (Figma Home): 记一笔 large, then 移货 / 库存 / 收工 / 汇总. On phone these are the way to 移货 and 汇总.
// The last tile carries the name the menu gives /summary for that role: 销售 for an admin, 汇总 for everyone else.
export const summaryItem = (access: Pick<NavAccess, 'admin'>): NavItem => access.admin ? item.sales : item.summary
export function homeShortcuts(access: NavAccess): NavItem[] {
  if (!access.staff) return []
  return [...checkoutFor(access), item.move, ...(access.inventory ? [item.stock] : []), item.closeout, summaryItem(access)]
}
