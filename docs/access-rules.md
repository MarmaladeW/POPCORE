# Who sees what

Owner, 2026-11-26, before every employee got an account: only the admin sees 动态, sales, the value of stock and
summaries; each employee sees only their own schedule, monthly hours, 员工折扣 and 记一笔; employees do not see the
website section. This page is the rule for every screen and every API answer. Where an older document says
"managers and admins" about something listed under *Admin only* here, this page wins.

Roles: `viewer` (the shared store computer), `staff`, `manager` (店长, 副店长), `admin`. The server checks every
call; hiding a menu is never the check.

## Admin only

- 动态: `GET /api/activity` gives everyone else only the lines they made themselves. A line opened
  (`GET /api/activity/<id>`, what it changed before → after) is the admin's only.
- Sales: every route in `blueprints/sales.py` except `submit_daily_report` (the 店长's 审核 in 记一笔 calls it) and
  the staff stock route `/api/stock/batch_operation`; the five financial reports and `/api/reports/overview`; the
  `financial` and `report_stock` sections of `/api/today`; the whole-store scope of `GET /api/store-events`.
- Stock value: `GET /api/inventory/value`, the overview's `value` and its figures' `value_cents`,
  `total_stock_value` in `/api/stock/summary`, the Stock Value column in 库存 → All products.
- Sales figures in the 库存 overview: units sold, pace, days left, last sale, best sellers, 日报 dates. The refill,
  running-low and sold-out lists stay for everyone who sees the overview.
- The 网站 page: `/api/website/status`, `preview`, `orders`, price OK, retry, dismiss.
- POP MART sales on the website (owner, 2026-11-30, popcore-work#91): `POST /api/popmart-prices/sales`, the switch on
  Products → POP MART 价格. Managers see the screen and its state; only an admin switches it.
- 网站订单记录 Web order records (owner, 2026-11-28, popcore-work#157): `GET /api/website/records` (销售 → 网站订单)
  and the `web_orders` of `/api/store-events`, which only the whole-store (admin) scope carries. 每日汇总 shows the
  day's in-store orders and the store's web orders as two lines; a web order never adds to the store's total.

## Store computer and admin only

网站订单 (owner, 2026-11-26: "网站订单 pick board close to staff but available to viewer which is store computer"): the
board, the code box, Ready, Handed over and Packed (`/api/website/board…`) answer only a 查看者 Viewer or an admin with 门店操作权限
at the store. Staff and managers get 403 `board_store_computer_only`, their menus have no 网站订单, and `/web-orders`
shows the no-access page. A new web order is pushed only to the store computer's and admins' devices. Managers keep
a device switch on 异常提醒 for its alerts; staff cannot turn a device on (`notifications_not_for_staff`) but can turn
their own off.

## Managers keep

审核 of the day's 记一笔 (the whole day's list and totals, and its row in 收工), 损耗, a look at the next two weeks of 排班
(their own 月工时 only), 员工折扣 management with amounts, 异常提醒, products (with Products → POP MART prices), 图鉴 editing, section counts.

### 排班: look only, the next two weeks only

2026-11-28: 店长 and 副店长 must not edit the schedule, and always see the next two weeks: today and the 13 days after
it, no past days (picked over the wage month chosen earlier that day). Replaces 2026-11-27's "this month + next", in
which they could still change shifts inside the window.

- Only an admin changes the team's 排班. `blueprints/schedule.py` `admin_changes` answers a `manager` 403
  `schedule_read_only` on adding, changing (times, store, position, notes, 实际下班 actual finish) and removing
  shifts, the conflict check (asked only before saving), period notes, the checklist, the shared reminder and
  schedule-only trainees. Staff get the plain 403 as before.
- `_manager_window` limits a manager's reads of the team's shifts, availability, notes and checklist to today in
  Toronto and the 13 days after it (`MANAGER_DAYS`): reads are cut to it, anything wholly outside is 403
  `schedule_month_closed`.
  `GET /api/schedule/config` gives the page `manager_window` so its arrows (titled with the dates) stop there.
- 月工时 is one's own (2026-11-28: "manager can only see their own monthly report"). The team report
  (`reports/monthly`), another person's month (`reports/monthly/<id>`) and another person's hours
  (`employees/<id>/hours`) answer only the admin; a manager reads their own month from `reports/monthly/me`, in every
  month, as staff do.
- The page shows a manager 只能查看 View only, a day's shifts without Assign or Edit buttons, no shift dialog, no
  checklist and no one's hours in the team details; a manager has 我的可上时间 and 月工时 My hours, as staff do.
- One's own shifts, own availability, own 月工时, 打卡 and own calendar feed stay one's own in every month; admins see
  and change every month.

## Own records only (below manager)

- 记一笔: `GET /api/quick-sales` returns the caller's own sales and totals from those.
- 员工折扣: the caller's own row and uses; `GET /api/staff-discounts/buyers` gives names only for the buyer picker.
- 排班: own shifts and availability; own month from `GET /api/schedule/reports/monthly/me`.
- The old 收工 at `/closing`: no day totals, expected drawer or variance, and today only. (It left the menus on
  2026-11-27, see below; the rule still holds for a closing opened by its number, `/closing?closing_id=N`.)
- 特殊订单: orders of stores the account has 门店操作权限 for, or its own.
- 移货 day list: today only, and 不在了 moves only for whoever recorded them.

## 记一笔 guards (below manager)

- A typed price only for a product with no list price (`price_needs_manager`).
- That typed price is the sale's only. Keeping it as the product's price (the 也存为这个产品的价格 tick, `save_price`,
  popcore-work#213) is a manager's, as setting a price in Products is: staff are not shown the tick and the quote and
  the save answer them 403 `price_save_needs_manager`. It writes only a product that still has no price.
- A "+ 优惠" amount only with a named 员工折扣 buyer (`discount_needs_manager`); the buyer must be eligible and
  have a use left this month (`staff_discount_none_left`).
- 补录 (`POST /api/sale-documents`) is for managers; a staff checkout is always dated today. (Its screen, `/sales/entry`,
  is gone since popcore-work#210 and the address opens 买单; the server rule stays.)

## 在这家店: 排班 includes 门店操作

Owner, 2026-12-02 (popcore-work#212): the site asked the same fact twice, a 排班 tick and a 门店操作 tick per store, and
someone scheduled at a store still could not work there until the second was ticked. 排班 at a store now includes
门店操作 there; 门店操作 alone stays possible; 库存查看 (below) stays its own tick, and so does the store computer's.

- 员工 → a person shows one pick per store, 在这家店: 不在 / 排班 + 操作 / 只操作, saved at once into the same two lists
  as before (`employee_stores`, `inventory_access`). Someone who has not signed in yet has no schedule record: 不在 /
  只操作 only. A store with no inventory locations has no 门店操作 to give: 不在 / 排班.
- `PUT /api/employees/<id>/stores` from an admin also adds the 门店操作 grant at every store in the list (accounts only,
  never an old schedule-only trainee record). It only adds: a store taken off the list keeps its grant, which is
  只操作. From a manager the route saves the schedule only, as before (whether managers keep this route is open in
  popcore-work#156).
- `DELETE /api/inventory/access` answers 409 `scheduled_here` while the person is on that store's schedule (an active,
  可排班 employee with that store), so the schedule comes off first. The store computer (a 查看者 is never 可排班) and
  the website and Clover system accounts are never on a schedule.
- Nothing stored was changed for this. A grant without a schedule is 只操作. An older schedule without a grant shows as
  排班 + 操作 with a mark and gets its grant when an admin taps it or next saves that person's stores.

What each check accepts is unchanged. The ledger, 移货, 盘点, 记一笔, checkout and Today take the 门店操作 grant only
(`inventory_commands.require_inventory_access`). The legacy writes (日报 paste, 晚盘, restock sheets, legacy stock) take
the grant, or the store on the person's 排班, or a shift there today (`store_access.can_write_legacy_store`).

Open, not decided: someone with a shift today at a store that is neither on their 排班 nor granted can do the legacy
writes there and not the others. This change leaves that as it was.

## 库存查看

Stock numbers need the tick at that store. 移货 stays open to everyone with 门店操作权限 (owner, 2026-11-24) but
answers only `short`, never how many, without the tick. Goods counts, 晚盘 expected numbers, the 晚盘 list's floor
numbers and trade-slot quantities are hidden without it. Ids are read the same way before the check and by the
command, so an id sent as text cannot skip it.

## The store computer asks nothing

Owner, 2026-11-26: "PIN not necessary", then "dont need the 谁在操作 on the store computer, we have cameras". The
查看者 counter account makes its changes (Ready, Handed over, Packed) as itself: 动态 and the website note name the shared
account ("Ready in popcore.store by DT 柜台"), and who was at the computer is the cameras' answer. There is no PIN
and no name list: their routes are gone and migration `employee_pins_cleared` wiped every kept PIN. Nobody below
admin changes their own name or email.

## 收工 Close out: the night's jobs on one page

Owner, 2026-11-27: "Drop 收工 instead". The old 收工 could not be submitted on a normal day: it wanted a manager-approved
盘点 of every bestseller for that day (the 晚盘 does not count) and every 记一笔 cash payment verified one by one, and
none was ever submitted on live. `/closing`, its API and every record stay; no menu, tab or page links to it any more.
Since popcore-work#210 the bare address `/closing` opens `/closeout` and nothing in the app starts a closing; a closing
already on record still opens at `/closing?closing_id=N` (报表 and Today rows link there).

### Old addresses open the screen that took their place (popcore-work#210)

A bookmark to a screen that was replaced goes to the current one: `/today` → `/` (the home shows the same lists),
`/closing` → `/closeout`, `/sales/entry` → `/checkout`, `/incoming`, `/incoming/display`, `/claw` and `/stock/claw` →
`/move` (the list is `movedAddresses` in `lib/navigation.ts`), and `/sales/day/:date` → `/sales?date=` (admin). Someone the
new screen is closed to goes home (`/`), never to the no-access page. Nothing on the server was removed: every record
those screens made is still read where it was read before (汇总, 库存, the sale and closing record pages, 报表).

### 名称 Names: one screen for the 日报 names (popcore-work#211)

销售 → 历史日报 had three buttons for "which product does this 日报 name mean". They are one screen now, `/sales/names`,
with three tabs: 名称记忆 (`/sales/names`), 名称对应 (`/sales/names/aliases`) and 核对旧名称 (`/sales/names/past`). It is the
admin's, as each of the three was (the 名称对应 panel only ever showed inside 历史日报), and lights up 销售 in the menu.
`/sales/name-picks` and `/sales/matching` open their tab and keep what the address asked for (a pasted day, the 记住的 view,
dates, a page, a search); anyone else goes home (`movedToNames` in `lib/navigation.ts`). 核对旧名称 left the 报表 tabs.
Nothing on the server changed: each tab sends the requests its screen sent before, and a product's own 别名 still edits
the same `product_aliases` list as 名称对应.

Clover 对应 (`/products/clover-matching`, managers) left the 产品 tabs: it was the one-off review before the opening count.
Its address opens it as before, and 名称 carries one quiet link to it.

Owner, 2026-11-28: "we need to get the closeout back, because 补货, 晚盘, and some other feature all belong to the
closeout", then "yes that list, build it". 收工 (`/closeout`) is back in the menus and on Home as one page listing the
night's jobs at the selected store, in order, each with where it stands today and who did it last, and opening the
page that does it:

1. 晚盘 (`/stock/count`): how many bestsellers are counted, how many differ.
2. 夜间补货 (`/restock`): today's sheets; one left half-way opens straight to it. 移货 does not make this list, so the
   sheet page is reached from here (it had no menu entry from 2026-11-25).
3. 审核 in 记一笔, managers and admins only: reviewed or not, by whom, the 数到的现金.

It blocks nothing and stores nothing of its own: it reads the pages' own answers (`/api/inventory-check/today`,
`/api/restock/sessions/today`, `/api/quick-sales`), so each row shows only what that page already shows the person,
and a row the person may not open says so. The 店长's 审核 still closes the day. Without 库存查看 there is no 库存 entry:
晚盘 opens from 收工.

## A page someone cannot open

One page for every closed address (`pages/Unauthorized.tsx`): Chinese first, who the page is for (管理员, 店长和管理员,
or "网站订单在店铺电脑上处理") and one button, 回首页. It never says what the page holds. 库存 without the 库存查看 tick uses the
same look and offers 晚盘 and 移货.
