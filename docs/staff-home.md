# Staff home

Implemented locally on `codex/staff-home`, based on `codex/catalog-sales-rework` at `32b7a9cf`, with the existing uncommitted checkout implementation brought across from `popcore-checkout`. The source workspaces are unchanged. This branch has not been deployed or built into the committed production bundle.

The staff entrance `/` offers 买单 (`/checkout`), 入店 (`/incoming`), 娃娃机 (`/claw`), and 汇总 (`/summary`). Managers and admins land on a store overview using the scoped Today review queues, with quick access to the same four actions. A 查看者 Viewer is the store computer's account (owner, 2026-11-24): it opens on 网站订单 Web orders, or on a 店铺电脑 page until an admin ticks a store for it, and has no Schedule (see docs/web-orders-board.md). Home, Checkout and Schedule stay in staff mobile navigation. Staff open Store tasks from Home at `/today`, including older unfinished goods work. Order history and completed-sale intake live under Checkout; closing lives under Summary; Products, Restock and Trades are reachable from Inventory.

Since popcore-work#210 (2026-12-02) the addresses in this document that were replaced open the current screen:
`/incoming`, `/incoming/display`, `/claw` and `/stock/claw` open 移货 (`/move`), which records arrivals, display pieces
and the claw machine's 出奖 / 补货 as stock moves; `/today` opens the home, where staff see 我的班次 first and the whole
待处理 list in place (on a phone, the 待处理 row opens it); 换现金 stays at `/checkout/cash-exchange`. The records the
old forms made stay in 汇总. The paragraphs below describe those older forms as they were built.

Special orders (`/special-orders`) is a separate Daily work page for customer-requested items. Staff record a free-text request, customer phone, total price, and each payment as a separate entry. Full payment is required before recording that the customer received the item. Managers and admins can always view the phone number; staff can view it only while assigned the `Cashier` position on that Toronto calendar day. Admins can correct creator/completer attribution and dates. These records do not post inventory, checkout, sale, closing, or Clover activity and are not tied to a store.

The existing attendance component shows the employee's assigned shift and punch-in before the four choices. It disappears only after the server confirms punch-in for the Toronto business date. Schedule retains attendance and shift access. Home keeps recent events and personal shifts below the choices.

### 打卡 only at the store (owner, 2026-11-27)

"Make sure they dont click 打卡 when they are not in the store yet." Markham has no store computer, so the owner picked GPS:

- Tapping 打卡 asks the phone for its location and sends it with the punch. The server counts the punch only when the phone is within 150 m of the shift's store, the phone's own accuracy is within 150 m, and it is no earlier than 30 minutes before the shift starts (`PUNCH_RADIUS_M`, `PUNCH_ACCURACY_M`, `PUNCH_EARLY_MINUTES` in `blueprints/schedule.py`). Otherwise the card says why in the server's words (too early, how far, location off) and tapping 打卡 again is the retry. A punch already saved stays saved; a retry answers with it wherever the phone is.
- Each store's spot is saved by an admin in 设置 → 打卡位置 Punch-in: "用我现在的位置 Use where I am now" while standing in the store (refused when the fix is rougher than 150 m), or a pin pasted from Google Maps. It is one `app_settings` row, `punch_places`. A store with no spot saved takes no punches and its card says to ask an admin.
- The staff member's coordinates are never stored. The punch's 动态 line records only how many metres from the store it was.
- A phone can fake its location with effort; the time on the punch is the server's, and the cameras remain the check.

入店 links the receipt workflow and an incoming-transfer chooser that includes unfinished deliveries from earlier days, lists today's authorized incoming documents, and provides display-arrival recording. Managers can create a transfer separately from the chooser. Existing opening-count, inventory access, version, transit, and manager-draft safeguards remain in force.

娃娃机 records prizes, replenishments and card/e-transfer exchanged for equal cash. Product choices use exact catalog IDs; actor, date and timestamp come from the server. Cash exchange requires a payment reference/note and explicit UI confirmation that payment was received and the same cash handed over. The backend writes its event and one cash payout in a transaction, reducing the expected drawer through the existing closing calculation. It creates no merchandise sale. Unknown write outcomes retain the request key and original payload; retry does not post again.

Display arrivals are operational records only: **they do not change stock balances**, and the UI says so. 补货 Refill asks where the stock came from (从哪里拿 / Take from: the store's floor or upstairs/warehouse). Once inventory is authoritative, a refill moves that stock into the claw machine location and a prize takes it out; before that they are records only, and the UI says so. See *Claw machine* in `docs/inventory-core.md`. No opening balances or existing legacy stock are inferred from these records.

汇总 presents recorded completed checkouts, operational events and authorized incoming documents with copyable text. Order items and actual payment methods remain explicit; split orders appear once. The familiar headings distinguish claw prizes, replenishment, exchanges and display arrivals. Historical imports remain available to managers via Sales; they are not combined again with newly generated checkout totals. Staff see only their own checkout/event history, plus goods allowed by inventory access. Managers use today's assigned locations; admins retain all-store read scope. The page refreshes authorization across Toronto midnight even when a historical date is selected.

Clover remains disconnected. This implementation does not verify live order synchronization, provider tax/discount behavior, Auth0 login or physical phone cameras. The summary is not evidence that all external sales were imported; closing still requires source-completeness checks.

## Verification

Run backend tests with `python -m unittest discover -s popcore_app/tests -v`. Run `npm test` and `npm run build -- --outDir ../../.local/frontend-build` from the frontend directory; the latter preserves committed release assets. Browser checks: `check_staff_home.py`, `check_store_navigation.py`, `check_transfer_receiving.py`, `check_checkout_focus.py`, `check_attendance.py`, `check_punch_places.py`, `check_special_orders.py`, and `check_foundation.py` under `popcore_app/tests/browser`. Home and checkout checks include actual Flask/SQLite flows with disposable data and test authentication. Never deploy test authentication.
