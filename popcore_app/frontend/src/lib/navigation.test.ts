import assert from 'node:assert/strict'
import test from 'node:test'
import { activeSection, bottomItems, checkoutSections, homeShortcuts, inventorySections, moreItems, movedAddresses, movedToNames, railGroups, removedFromMenus, type NavAccess } from './navigation.ts'

const roles: Record<string, NavAccess> = {
  viewer: { staff: false, manager: false, admin: false, inventory: false },
  staff: { staff: true, manager: false, admin: false, inventory: true },
  manager: { staff: true, manager: true, admin: false, inventory: true },
  admin: { staff: true, manager: true, admin: true, inventory: true },
}
// Staff an admin has not picked for 库存查看 at the selected store.
const unpicked: NavAccess = { ...roles.staff, inventory: false }

// Every page each role could open from the menus before the redesign.
const before: Record<string, string[]> = {
  // 可疑人员 Watch list came after the redesign, for every role (owner, 2026-11-19). The viewer, the store computer's
  // account, lost 排班 (owner, 2026-11-24: "no need for shift").
  viewer: ['/', '/products', '/dex', '/watch-list'],
  // 入店 (/incoming), the claw page (/claw) and Today (/today) were here too: they open 移货 and 首页 now (movedAddresses).
  staff: ['/', '/checkout', '/summary', '/stock', '/restock', '/special-orders', '/trades', '/schedule', '/products', '/dex',
    // 可疑人员 Watch list and 员工折扣 Staff discounts came after the redesign (owner, 2026-11-19). 网站订单 came with
    // them and left again: it is the store computer's and the admin's (owner, 2026-11-26).
    '/watch-list', '/staff-discounts',
    // 移货 Move stock (owner, 2026-11-24) is the one way to move goods; 入店 and 补货 left the menus for it.
    '/move',
    // 收工 Close out (owner, 2026-11-28): 晚盘, 夜间补货 and the 审核 on one page; 补货 opens from there.
    '/closeout'],
}
// Only admins have 动态, 销售, 报表, 网站 and 网站订单 (owner, 2026-11-26): a manager's menus are the staff ones.
// A 店长 also has 异常提醒 (owner, 2026-11-27: before, they needed its address).
before.manager = [...before.staff, '/watch']
before.admin = [...before.manager, '/web-orders', '/activity', '/sales', '/reports', '/website', '/users', '/settings']

// Special orders sit inside Checkout, so anyone who can open Checkout reaches them from there.
// 历史日报 (/sales) is a tab of 销售, whose menu entry opens 每日汇总 (/summary).
const viaCheckout = (keys: string[], admin = false) => [...new Set([...keys, ...(keys.includes('/checkout') ? ['/special-orders'] : []), ...(admin ? ['/sales'] : [])])]
const rail = (access: NavAccess) => viaCheckout(railGroups(access).flatMap(group => group.items.map(entry => entry.key)), access.admin)
const phone = (access: NavAccess) => viaCheckout([...bottomItems(access, '/'), ...moreItems(access), ...homeShortcuts(access)].map(entry => entry.key), access.admin)

test('Trades and 补货 are in no menu, and neither is an old address that moved', () => {
  assert.deepEqual(removedFromMenus, ['/trades', '/restock'])
  for (const access of Object.values(roles)) {
    for (const key of [...removedFromMenus, ...Object.keys(movedAddresses), '/sales/day/2026-10-22', '/stock/products']) {
      assert.ok(!rail(access).includes(key), `${key} still in rail`)
      assert.ok(!phone(access).includes(key), `${key} still on phone`)
    }
  }
})

test('every old address opens the screen that took its place, one the staff menus offer', () => {
  // Today → 首页, the old 收工 → 收工 Close out, 补录 → 买单, 入店 / 入 display / the claw page → 移货 (popcore-work#210).
  assert.deepEqual(movedAddresses, {
    '/today': '/', '/closing': '/closeout', '/sales/entry': '/checkout',
    '/incoming': '/move', '/incoming/display': '/move', '/claw': '/move', '/stock/claw': '/move',
  })
  for (const [from, to] of Object.entries(movedAddresses)) {
    assert.ok(!(to in movedAddresses), `${from} lands on another old address`)
    // Staff, managers and admins all find the new screen in their menus (unpicked staff too: 移货 and 收工 need no 库存查看).
    for (const access of [roles.staff, roles.manager, roles.admin, unpicked]) {
      assert.ok(rail(access).includes(to), `${from} → ${to} is not in the rail`)
      assert.ok(phone(access).includes(to), `${from} → ${to} is not on the phone`)
    }
    // The section the new screen lights up is its own.
    assert.equal(activeSection(to, false), to)
  }
})

test('名称记忆 and 核对旧名称 open their tab of 名称 Names, which is 销售\'s and in no menu', () => {
  assert.deepEqual(movedToNames, { '/sales/name-picks': '/sales/names', '/sales/matching': '/sales/names/past' })
  for (const [from, to] of Object.entries(movedToNames)) {
    assert.ok(!(to in movedToNames) && !(to in movedAddresses), `${from} lands on another old address`)
    assert.ok(!(from in movedAddresses), `${from} is moved twice`)
    for (const access of Object.values(roles)) {
      for (const key of [from, to]) assert.ok(!rail(access).includes(key) && !phone(access).includes(key), `${key} in a menu`)
    }
  }
})

test('every other page stays reachable from the rail, and on phone from the menus or Home tiles', () => {
  for (const [role, access] of Object.entries(roles)) {
    const kept = before[role].filter(key => !removedFromMenus.includes(key))
    assert.deepEqual([...rail(access)].sort(), [...kept].sort(), `${role} rail`)
    assert.deepEqual([...new Set(phone(access))].sort(), [...kept].sort(), `${role} phone`)
  }
})

test('menus never offer a page above the role', () => {
  assert.ok(!rail(roles.viewer).includes('/checkout'))
  assert.ok(!rail(roles.viewer).includes('/staff-discounts') && !phone(roles.viewer).includes('/staff-discounts'))
  assert.ok(!rail(roles.staff).includes('/sales'))
  assert.ok(!railGroups(roles.staff).flatMap(group => group.items).some(entry => entry.zh === '销售'))
  assert.ok(!rail(roles.manager).includes('/users'))
  // 动态, 销售, 报表 and 网站 are the admin's (owner, 2026-11-26).
  for (const access of [roles.viewer, roles.staff, roles.manager, unpicked]) {
    const menus = [...railGroups(access).flatMap(group => group.items), ...moreItems(access), ...bottomItems(access, '/')]
    for (const key of ['/activity', '/reports', '/website', '/sales']) assert.ok(!menus.some(entry => entry.key === key), key)
    assert.ok(!menus.some(entry => entry.zh === '销售'))
  }
  assert.ok(!moreItems(roles.manager).some(entry => entry.key === '/settings'))
})

test('更多 lists 移货, 库存, 收工, 网站订单, 可疑人员, 产品, 图鉴, 销售, 员工折扣, 报表, 网站, 员工, 设置 in order, by role', () => {
  assert.deepEqual(moreItems(roles.admin).map(entry => entry.zh), ['移货', '库存', '收工', '网站订单', '动态', '可疑人员', '产品', '图鉴', '异常提醒', '销售', '员工折扣', '报表', '网站', '员工', '设置'])
  // Staff and managers have no 网站订单 (owner, 2026-11-26) and find 员工折扣 after 库存; an admin finds it beside 销售.
  assert.deepEqual(moreItems(roles.staff).map(entry => entry.zh), ['移货', '库存', '收工', '员工折扣', '可疑人员', '产品', '图鉴'])
  assert.deepEqual(moreItems(roles.manager).map(entry => entry.zh), [...moreItems(roles.staff).map(entry => entry.zh), '异常提醒'])
  assert.equal(moreItems(roles.admin).find(entry => entry.zh === '销售')?.key, '/summary')
  assert.deepEqual(moreItems(roles.viewer).map(entry => entry.key), ['/watch-list', '/products', '/dex'])
})

test('rails follow the Figma groups', () => {
  assert.deepEqual(railGroups(roles.admin).map(group => group.label), ['日常', '查看', '计划与管理'])
  assert.deepEqual(railGroups(roles.staff).map(group => group.label), ['日常', '计划'])
  assert.deepEqual(railGroups(roles.admin)[1].items.map(entry => entry.zh), ['销售', '员工折扣', '报表', '网站'])
  assert.deepEqual(railGroups(roles.admin)[0].items.map(entry => entry.zh), ['首页', '买单', '移货', '库存', '收工', '网站订单', '动态', '可疑人员'])
  assert.deepEqual(railGroups(roles.staff)[0].items.map(entry => entry.zh), ['首页', '买单', '移货', '汇总', '库存', '收工', '员工折扣', '可疑人员'])
  // A manager keeps store work: the staff's daily group, with 排班, 产品 and 图鉴 under 计划与管理.
  assert.deepEqual(railGroups(roles.manager).map(group => group.label), ['日常', '计划与管理'])
  assert.deepEqual(railGroups(roles.manager)[0].items.map(entry => entry.zh), railGroups(roles.staff)[0].items.map(entry => entry.zh))
})

test('the bottom bar promotes the open 更多 section before 排班', () => {
  assert.deepEqual(bottomItems(roles.staff, '/').map(entry => entry.zh), ['首页', '买单', '排班'])
  assert.deepEqual(bottomItems(roles.staff, '/stock').map(entry => entry.zh), ['首页', '买单', '库存', '排班'])
  assert.deepEqual(bottomItems(roles.viewer, '/').map(entry => entry.zh), ['首页', '产品'])
  assert.deepEqual(bottomItems(roles.admin, '/summary').map(entry => entry.zh), ['首页', '买单', '销售', '排班'])
  assert.deepEqual(bottomItems(roles.manager, '/summary').map(entry => entry.zh), ['首页', '买单', '排班'])
  assert.deepEqual(bottomItems(roles.staff, '/summary').map(entry => entry.zh), ['首页', '买单', '排班'])
})

test('special orders and 换现金 open from Checkout, not the menus', () => {
  for (const access of Object.values(roles)) {
    const menus = [...railGroups(access).flatMap(group => group.items), ...moreItems(access)].map(entry => entry.key)
    assert.ok(!menus.includes('/special-orders'))
  }
  assert.deepEqual(checkoutSections, ['/sales/quick', '/special-orders', '/checkout/cash-exchange', '/checkout/history'])
  assert.equal(activeSection('/sales/quick', false), '/checkout')
  assert.equal(activeSection('/special-orders', false), '/checkout')
  assert.equal(activeSection('/checkout/cash-exchange', false), '/checkout')
})

test('晚盘 opens from Inventory, not the menus', () => {
  for (const access of Object.values(roles)) {
    const menus = [...railGroups(access).flatMap(group => group.items), ...moreItems(access)].map(entry => entry.key)
    for (const key of inventorySections) assert.ok(!menus.includes(key))
  }
  assert.deepEqual(inventorySections, ['/stock/count'])
  assert.equal(activeSection('/stock/count', false), '/stock')
  assert.equal(activeSection('/stock/loss', true), '/stock')
})

test('nested pages light up their section', () => {
  assert.equal(activeSection('/goods/counts', false), '/stock')
  // 盘点 Stocktake and 分区盘点 are opened from 库存 (owner, 2026-12-01: one 盘点).
  assert.equal(activeSection('/count', false), '/stock')
  assert.equal(activeSection('/count/sections/3', true), '/stock')
  assert.equal(activeSection('/goods/receiving', false), '/move')
  assert.equal(activeSection('/restock', false), '/closeout')
  assert.equal(activeSection('/sales', true), '/summary')
  assert.equal(activeSection('/sales/web-orders', true), '/summary')
  // 名称 Names and its three tabs are 销售's; so are the two old addresses on their way there (popcore-work#211).
  for (const path of ['/sales/names', '/sales/names/aliases', '/sales/names/past', '/sales/name-picks', '/sales/matching']) {
    assert.equal(activeSection(path, true), '/summary', path)
  }
  assert.equal(activeSection('/sales/documents/4', true), '/summary')
  assert.equal(activeSection('/sales/documents/4', false), '/checkout')
  assert.equal(activeSection('/products/clover-matching', true), '/products')
  assert.equal(activeSection('/dex/12', false), '/dex')
  // A saved closing (/closing?closing_id=…) is still a record under 销售.
  assert.equal(activeSection('/closing', true), '/summary')
})

test('without 库存查看 there is no 库存: 晚盘 opens from 收工, and 入店 leaves the menus', () => {
  assert.deepEqual(railGroups(unpicked)[0].items.map(entry => entry.zh), ['首页', '买单', '移货', '汇总', '收工', '员工折扣', '可疑人员'])
  assert.deepEqual(moreItems(unpicked).map(entry => entry.key), ['/move', '/closeout', '/staff-discounts', '/watch-list', '/products', '/dex'])
  assert.deepEqual(homeShortcuts(unpicked).map(entry => entry.key), ['/checkout', '/move', '/closeout', '/summary'])
  assert.deepEqual(homeShortcuts(roles.staff).map(entry => entry.key), ['/checkout', '/move', '/stock', '/closeout', '/summary'])
  // The last tile is named as the menu names /summary for the role: 汇总, and 销售 for an admin.
  for (const access of [roles.staff, roles.manager, unpicked]) assert.equal(homeShortcuts(access).at(-1)?.zh, '汇总')
  assert.equal(homeShortcuts(roles.admin).at(-1)?.zh, '销售')
  assert.equal(homeShortcuts(roles.admin).at(-1)?.zh, railGroups(roles.admin).flatMap(group => group.items).find(entry => entry.key === '/summary')?.zh)
  const everywhere = [...rail(unpicked), ...phone(unpicked)]
  for (const key of ['/stock', '/incoming', '/claw']) assert.ok(!everywhere.includes(key), key)
  assert.equal(activeSection('/stock/count', false, false), '/closeout')
  assert.equal(activeSection('/goods/counts', false, false), '/closeout')
  assert.deepEqual(bottomItems(unpicked, '/closeout').map(entry => entry.zh), ['首页', '买单', '收工', '排班'])
})

test('the viewer is the store computer: 网站订单, 库存, 可疑人员, 产品, 图鉴 and no 排班', () => {
  // Owner, 2026-11-24: "specific for the store computer, where it is able to see the order we need to prepare in store,
  // see the stock, dex, no need for shift, able to view products". 店铺电脑 ticked in Users = operations + 库存查看.
  const counter: NavAccess = { ...roles.viewer, operations: true, inventory: true }
  // Its home is 网站订单, so there is no separate 首页.
  assert.deepEqual(railGroups(counter).map(group => group.items.map(entry => entry.zh)), [['网站订单', '库存', '可疑人员'], ['产品', '图鉴']])
  assert.deepEqual(moreItems(counter).map(entry => entry.key), ['/web-orders', '/stock', '/watch-list', '/products', '/dex'])
  assert.deepEqual(bottomItems(counter, '/web-orders').map(entry => entry.zh), ['网站订单', '库存', '产品'])
  assert.deepEqual(bottomItems(counter, '/dex').map(entry => entry.zh), ['网站订单', '库存', '图鉴', '产品'])
  for (const key of ['/', '/schedule', '/checkout', '/move', '/activity', '/incoming', '/restock', '/summary', '/stock/count', '/closeout', '/staff-discounts']) {
    assert.ok(!rail(counter).includes(key), key)
    assert.ok(!phone(counter).includes(key), key)
  }
  // Until a store is ticked it keeps 首页, which says so.
  assert.deepEqual(railGroups(roles.viewer)[0].items.map(entry => entry.key), ['/', '/watch-list'])
  assert.ok(!rail(roles.viewer).includes('/schedule') && !phone(roles.viewer).includes('/schedule'))
})

test('every role finds 可疑人员 Watch list in the rail and in 更多, the counter account included', () => {
  // Owner, 2026-11-19: "so everyone can recognize the people that stole from the store ... also something showing in the
  // store computer". Managers and up edit it on the same page.
  const counter: NavAccess = { ...roles.viewer, operations: true, inventory: true }
  for (const access of [...Object.values(roles), unpicked, counter]) {
    assert.ok(railGroups(access)[0].items.some(entry => entry.key === '/watch-list'))
    assert.ok(moreItems(access).some(entry => entry.key === '/watch-list'))
  }
  assert.equal(activeSection('/watch-list', false), '/watch-list')
  assert.deepEqual(bottomItems(roles.viewer, '/watch-list').map(entry => entry.zh), ['首页', '可疑人员', '产品'])
})

test('staff see no 买单 where checkout waits for Clover (owner, 2026-11-20)', () => {
  const waiting: NavAccess = { ...roles.staff, checkout: false }
  const keys = [...railGroups(waiting).flatMap(group => group.items), ...bottomItems(waiting, '/'), ...homeShortcuts(waiting)].map(entry => entry.key)
  assert.ok(!keys.includes('/checkout'))
  assert.deepEqual(bottomItems(waiting, '/').map(entry => entry.zh), ['首页', '排班'])
  assert.deepEqual(homeShortcuts({ ...unpicked, checkout: false }).map(entry => entry.zh), ['移货', '收工', '汇总'])
  assert.deepEqual(railGroups({ ...unpicked, checkout: false })[0].items.map(entry => entry.zh), ['首页', '移货', '汇总', '收工', '员工折扣', '可疑人员'])
  // Managers and admins keep it, and an open store shows it as before.
  assert.ok(railGroups({ ...roles.manager, checkout: false })[0].items.some(entry => entry.key === '/checkout'))
  assert.deepEqual(bottomItems({ ...roles.staff, checkout: true }, '/').map(entry => entry.zh), ['首页', '买单', '排班'])
})
