# Website stock and price sync (popcore.ca)

Status (2026-11-10): built on branch `claude/website-sync` (2026-11-01); items link by the website's POPCORE ID field since branch `claude/website-link-by-popcore-id` (2026-11-07); regular prices since branch `claude/website-prices` (2026-11-10); Whole Sets also count the whole sets floor boxes are sure to have since branch `claude/website-whole-sets` (2026-11-10); confirmed designs get the prices a manager sets on 确认款价格 Design prices since branch `claude/design-prices-244851` (2026-11-12); each item's count per store since branch `claude/store-stock` (2026-11-27). The unit tests and the browser check pass against a fake WooCommerce. The live website and the production database are untouched. The sync stays off until an admin turns it on (below).

POPCORE owns stock (owner, 2026-10-25) and, since 2026-11-10, the regular prices of linked boxes, Whole Sets and items; since 2026-11-12 also the prices a manager sets for confirmed designs. popcore.ca (WooCommerce) takes its stock numbers and those prices from POPCORE, and paid web orders take their items out of POPCORE stock. Everything runs on the POPCORE side through WooCommerce's REST API; there is no website plugin. Code: `popcore_app/website_sync.py`, routes in `blueprints/website.py`, page 网站 Website (`/website`).

Owner decisions, 2026-11-01:

- **Live stores only.** The website sells what the live stores hold: DT now. MK joins by itself on its count day. Until then MK is never offered for pickup, and every web order is filled from DT.
- ~~**Stock only.** Prices and sale prices stay managed on the website.~~ Replaced on 2026-11-10, below.
- **Web orders are separate Website orders.** They take stock out but stay out of the store's sales, closing and cash/card count.
- **Keeping pieces back for the shop follows the daily report** (owner, 2026-11-02). Until a shop day's report is in, each item holds back what the shop sold of it on its best day. See [The shop's sales since its last report](#the-shops-sales-since-its-last-report).

Owner decision, 2026-11-10: the website's prices should "keep up with our clover price". Asked whether that should happen by itself, the owner said: "Yes, automatically, but it should be POPCORE automatically sending price to the website too". So POPCORE writes the **regular price** of linked boxes, Whole Sets and items. Sale prices stay managed on the website, and the website's POPCORE → Sales screen keeps working. ~~The prices of confirmed designs stay managed on the website: the owner sets design prices separately.~~ Replaced on 2026-11-12, below. See [Prices](#prices).

Owner decisions, 2026-11-12: designs are priced "based on the market price of the day". Asked where those daily prices should be set, the owner answered: "we have a place that is easy to set them in bulk, either POPCORE or something on the website, actually thinking about it POPCORE might be better". Asked whether they go straight to the website, the owner chose "Manager OK on big jumps": a change over 30% waited for a manager's OK, the way box prices do (replaced on 2026-11-14, below). So POPCORE now writes a confirmed design's regular price too, but **only a price a manager set for that design**: never the box price a design is created with. See [Design prices](#design-prices-owner-2026-11-12).

Owner decision, 2026-11-14: "for these confirmed option because i update it every week, so we dont approve these". So a confirmed design's price **never waits for an OK because of how much it changed**. Only a change that would end or restart a sale waits, and a Daily Shop product still waits for the hour after its reset. Boxes, Whole Sets and items keep every check, the 30% one included.

## How items are linked

Each website product and variation carries its POPCORE ID in its own field, `_popcore_id` (owner, 2026-11-05). The website's `popcore-catalog` plugin writes it. POPCORE reads it from each item's REST `meta_data` and links the item to the POPCORE product with that ID. POPCORE keeps its own IDs in `products.sku`. The match ignores case and surrounding spaces.

| Website item | POPCORE ID | POPCORE product |
|---|---|---|
| Simple product, or the Single Box option | `PM0123` | the product (a blind box counts loose boxes) |
| Whole Set option | `PM0123-SET` | its sealed set (整端), in sets, plus the whole sets its floor boxes are sure to have ([Whole Sets](#whole-sets)) |
| A design (Vault) | `PM0123-05` | the confirmed design, in pieces |
| A colour or size twin | its own ID | that product |

**The website's SKU is never read and never written.** On popcore.ca it holds barcodes (owner, 2026-11-07). An item whose SKU happens to look like a POPCORE ID still links only by its `_popcore_id`. Until 2026-11-07 the link went by SKU, and no website item had a POPCORE ID as its SKU, so it would have matched nothing.

**A variable parent never holds an ID;** its options do. POPCORE ignores any ID found on a parent. The parent only carries the product's pickup stores.

There are four cases where an item does not link:

- **A POPCORE ID that POPCORE does not have.** The item shows **sold out**, because POPCORE holds none of it. Most of these are Whole Sets whose blind box has no `<box>-SET` sealed-set product yet: see [Sealed-set products for Whole Set options](#sealed-set-products-for-whole-set-options). Once POPCORE has the product, the next catalogue read links it. The Website page lists these items.
- **The same POPCORE ID on two or more website items.** One ID is on at most one item (owner, 2026-11-05). If two items carry the same ID, both would show the same stock and could sell it twice, so POPCORE links neither. Both show **sold out** and are listed as "Another website item carries this POPCORE ID too" until the website is fixed.
- **No POPCORE ID.** The item is left as the website has it. The Website page lists these items with their SKU (a barcode), to help find them.
- **A variable parent,** as above.

### Drafts and disabled options

The catalogue read asks WooCommerce for `status=any`. WooCommerce 10.9.1 (the version on the review copy) runs that as a WordPress `any` query, which leaves out only trash and auto-drafts. So the read includes **draft, pending, scheduled and private products**, such as the Clover drafts (`_popcore_source`). The variations list uses the same default, so it includes **disabled (private) options** and options of draft parents. Each of these that carries a POPCORE ID is linked and written like a published item.

This is deliberate. The catalogue is reread only once a day, or when an admin presses **Read website products**. If POPCORE skipped drafts, an item published on the website would keep its old number until the next read. Writing to drafts keeps their number right from the moment they are published. Customers cannot see or buy a draft or a disabled option. The website's own observers act only on published products: restock emails, the Dex arrival and `popcore-catalog`'s publish step. One exception remains. Those checks look at an option's own status, and an option of a draft parent stays `publish`. WooCommerce also lets the Shop Manager POPCORE writes as buy unpublished items. So a write that brings such an option back in stock can email its followers. That matters only for a product that had followers and was then set back to draft; a new Clover draft has none.

Trashed products are not read, so the POPCORE ID on a trashed item is ignored.

### WooCommerce's meta_data

WooCommerce 10.9.1 returns custom meta in `meta_data` for products (`WC_REST_Products_V2_Controller::api_get_meta_data`) and for variations (`WC_REST_Product_Variations_Controller`). It includes keys that start with an underscore. It leaves out only its own internal keys (`_sku`, `_stock`, `_price`, …), keys starting with `wp_`, and, for variations, `attribute_*` (`WC_Data_Store_WP::exclude_internal_meta_keys`). `_popcore_id` and `_popcore_pickup_stores` come back as written. POPCORE writes its own fields the same way, in `meta_data` of the batch update: `_popcore_pickup_stores`, `_popcore_store_stock` and `_popcore_store_sets` ([Each store's count](#each-stores-count-popcore-work140)), and `_popcore_design_price_at` with a design's price ([Design prices](#design-prices-owner-2026-11-12)). The website must not add a `woocommerce_data_store_wp_post_read_meta` filter or an `exclude_meta` default that drops them.

## The website's number

For each linked item, the website number is built like this:

1. Take the saleable stock at the live stores' **floor, upstairs and warehouse**. Display pieces and the claw machine never count.
2. For a blind box, leave out boxes kept in an opened set.
3. Take off what the shop may have sold since its last daily report (below), store by store.
4. Take off the units of paid web orders POPCORE could not record yet (below). The website already took those off its own number, and POPCORE must not put them back.
5. Take off `WEBSITE_KEEP_BACK`, an extra margin on every item (0 by default).
6. Never go below 0.

The sync sets `manage_stock` on every linked item and writes this number. An item with a POPCORE ID POPCORE does not have, or with an ID another item also carries, gets 0.

A product's pickup stores (`_popcore_pickup_stores`, on the parent) become the live stores that still have it after steps 3 and 5. For a Whole Set, a store's sets of either kind count. It is empty when no store does, which leaves delivery only.

### Whole Sets

A Whole Set option (`<box>-SET`) counts two kinds of set (owner, 2026-11-10):

- **Sealed sets (整端)** at the live stores' floor, upstairs and warehouse, as above. A sealed set upstairs is certainly a whole set.
- **The whole sets the floor's single boxes are sure to have.** The floor keeps blind boxes only as single boxes, so a whole set is assumed there only from more than twice a set's worth of boxes. With N boxes per set and b loose boxes on a store's floor, the floor has **at least ceil(b / N) − 2** whole sets, never below 0. With 12 per set: 24 boxes, none for sure; 25 or 36, at least 1; 37, at least 2.
  - This is a minimum, not how many sets the floor has (owner, 2026-11-10: "25 doesnt mean 1 set, it means at least one set"). There may be more; only the sure ones count online.
  - b is the store's **floor** boxes of the blind box, after boxes kept in opened sets and after that store's hold for the shop's unreported sales. Loose boxes upstairs or in the warehouse are not part of this rule.
  - Each store is counted on its own: 25 boxes at DT and 25 at MK count at least 2 sets, not the at least 3 that 50 boxes in one place would be sure of.
  - N is the set's recorded size (its conversion, 1 set = N boxes). A sealed set with no conversion takes its blind box's boxes per set. With N unknown, the floor adds no sets.
- The website number is sealed sets + the floor's sure sets, summed over the live stores, less the held web-order units and `WEBSITE_KEEP_BACK`.

The same floor boxes still count for the Single Box, so a Whole Set and single boxes can both sell from them before the next 30-second write.

A web Whole Set order is filled from **sealed sets only**. When the store has none, the order waits for a manager (`not_enough_stock`) and holds its set off the website, as any order that cannot be filled (owner, 2026-11-10: "Ask a manager"). Nothing is taken from the floor boxes. The manager decides as for any waiting order: **Try again** once sealed sets are counted or received, or **Settled** with a reason.

The Website page shows, for each Whole Set, its sealed sets and the at-least number from floor boxes that make its number (`整端 2 sealed + at least 1 from floor boxes (12 per set)`), and its boxes per set. **What turning on changes** says how many Whole Sets count sure sets from floor boxes and how many have no boxes per set.

### Sealed-set products for Whole Set options

A Whole Set option links only to a `<box>-SET` sealed-set product. On 2026-11-10, 57 website Whole Set options belonged to blind boxes with no such product, so they showed sold out. `scripts/create_sealed_sets.py --boxes-file scripts/data/website-whole-sets-2026-11-10.txt` creates them (see `docs/inventory-core.md`, Sealed sets):

- The dry run (the default) opens the database read-only and lists the sets it would create.
  - It also lists each named ID that gets no set, and why: not a product (`not_found`); not a blind box, such as an `ordinary` item (`not_blind_box`); not verified as a blind box yet (`unverified`); no boxes per set recorded (`no_set_size`).
  - The script never retypes a product. Set those in Products: **子项 → 整端** verifies an untyped product as a blind box and adds its sealed set in one step.
- `--apply --backup <new path>` creates every listed set in one transaction, after a checked backup.
- Running it again creates nothing: a box that has its set is listed under `done`.

A new sealed set starts with no stock. Until whole sets are counted upstairs or received, its Whole Set shows only the sets the floor boxes are sure to have. Once the sets exist, the website session puts the `<box>-SET` IDs on the website options.

### The shop's sales since its last report

Until Clover is connected, a live store's sales reach POPCORE only when its daily report is pasted. Until then, the website cannot see what the shop sold today. So for each product, at each live store:

- **Best day:** the most of it the store's reports took off in one day, over the store's last 30 report days. A whole set sold counts as its boxes, as the report takes them off the floor.
- **Days not reported:** the shop days after the store's last reported business day. That is its latest daily report, or the day before its opening count when no report came since. Today counts from `WEBSITE_SHOP_OPENS`, 12:00 by default (DT opens at noon).
- **Held back:** best day × days not reported.

Once a day's report is pasted after closing, nothing is held back until the shop opens the next day, so the website is exact overnight. A late report holds back more: one day's worth for each day it is late. The Website page shows each store's last reported day and how much is held back.

On the 2026-11-01 data (395 in-stock linked items), one day not reported holds back 7 items completely. On their best recent day, none of the 395 would sell out in the shop while the website still showed it. A flat `WEBSITE_KEEP_BACK=1` hides 39 items and still leaves 4 at risk. The last piece of a slow seller can still sell twice. In that case the night's report shows a floor shortfall (日报差异) for it, and the web order needs a refund or a swap.

POPCORE writes an item only when its number, count per store, price or pickup list differs from what POPCORE last saw or wrote there. An edit made by hand on the website is corrected at the next full catalogue read: every day, and whenever an admin presses **Read website products**.

## Prices

POPCORE writes each linked item's regular price in the same push as its stock (owner, 2026-11-10):

| Website item | Regular price POPCORE writes |
|---|---|
| Simple product, or the Single Box option (`PM0123`) | the product's `price`: its Clover price |
| Whole Set option (`PM0123-SET`) | boxes per set × the single box's price. Clover never stores a set price, so the sealed set record's own `price` is never read (owner, 2026-11-10) |
| A design (`PM0123-05`) | the price a manager set for it in POPCORE ([Design prices](#design-prices-owner-2026-11-12)); **none** while it has no such price |
| A website Vault product (`_popcore_is_vault`, or `_popcore_kind` = `confirmed_design`) whose POPCORE ID is not a POPCORE confirmed design | **none** |

The 2026-11-09 check found POPCORE's prices to be Clover's. All 394 records with a Clover item name matched the 8 Oct Clover export to the cent, and every sealed set cost `boxes_per_dan` × its box (241 sets). Designs are different. POPCORE copies the box price into every design (1,487 of 1,820), while the website's Vault designs carry collector prices. That copy is why a design's price goes only once a manager has set it.

Boxes per set is the sealed set record's `boxes_per_dan`, else its box's. It is never taken from the set's opening conversion (`product_conversions.output_per_input`), which can disagree. DR0051 is 6 per set (owner, 2026-11-10): both records say 6, but its opening conversion said 12 on 2026-11-10, and that conversion is the wrong one.

POPCORE leaves the website's price alone for:

- an item with no POPCORE ID, an ID POPCORE does not have, or an ID on two items;
- an item whose POPCORE record is not a verified Clover item (an old record), or has no price;
- the **sale price**, always, apart from a [POP MART sale](#pop-mart-sales-owner-2026-11-30) it sets, changes or ends.
  POPCORE never writes any other `sale_price`.

The Website page's **价格 Prices** panel lists the changes that go by themselves and counts the items left alone. Its **Prices POPCORE wrote lately** lists the last 30 writes. Every write is kept in `website_price_writes` with the website's price before, the time, and who gave the OK, so a change can be explained or undone.

### Changes that wait for a manager's OK

A price change goes with the next write unless one of these holds:

- the website has **no price** for the item yet (or $0). A first price makes buyable an item the website could not sell;
- it is more than **30%** up or down (not for a confirmed design: [Design prices](#design-prices-owner-2026-11-12));
- the box or item has **no Clover item name** in POPCORE, so its price was never checked against Clover. A Whole Set goes by its box's name;
- the website's Whole Set does not cost POPCORE's boxes per set times its Single Box, within 2%. The Single Box price can be the one the website shows, or the one POPCORE last replaced: if the website took the box but refused its set in the same batch, the set goes a pass later. For example, Marvel Deadpool is 9 boxes on the website and 12 in POPCORE;
- the item has a **sale price** that would stop or start discounting:
  - a sale at or above the new price would end. For example, #21007 had a $66.99 sale and Clover's $54.99. WooCommerce 10.9.4 deletes a sale price that is not below the regular price whenever either is saved (`WC_Product_Data_Store_CPT::handle_updated_props`), so the OK ends the sale;
  - a sale that does not discount today would start again. Then the Dex emails the product's followers that it is on sale. WooCommerce deletes such a sale on any price save, so only a sale saved some other way can be in this state.

Such a change waits under **价格待确认 Prices waiting for an OK**, with its reasons. The other options of the same website product wait with it, so a box and its Whole Set never part ways.

A manager presses **确认 OK** for the product. The OK covers exactly the change shown: each option's website price and sale price, and POPCORE's new price. If any of them changes before the write, the change waits again. An OK that was used once never covers a later change.

Fixing the cause also releases a change. A manager can:
- correct the price or the boxes per set in POPCORE, which counts at the next pass;
- clear the sale on the website (POPCORE → Sales → Clear), which counts at the next catalogue read.

On the 2026-11-10 data, the first write would change 147 prices. This used the owner's 10 Nov product export and POPCORE's 10 Nov backup, as a dry run of this code:
- 121 at once;
- 4 Daily Shop ones after the reset (Sonny Angel Snack and Hippers, box and set);
- 22 waiting for an OK:
  - the 17 "look first" rows of the 2026-11-09 comparison;
  - #21007's sale;
  - the first prices of two old drafts (PM0321, PM0334);
  - PM0278, box and set, whose website set ($260.91, 9 × $28.99) no longer matches its Single Box ($37.99).

### POP MART sales (owner, 2026-11-30)

Owner (MarmaladeW/popcore-work#91): "find the things that we sell cheaper than POPMART, and put them in sales, and mark
the original price as POPMART's price, and we mark a sale that discounts to our price". The owner chose a real website
sale and the normal Sale tag, knowing the page then shows POP MART's price as the regular price.

While an admin has the **网站促销 Website sales** on (Products → POP MART 价格, [popmart-prices.md](popmart-prices.md)),
each linked box, Whole Set or item whose POPCORE price is below POP MART Canada's price for the same thing gets, in one
write (but see *At least 5% off* below):

- `regular_price`: POP MART Canada's price (its own sale price when POP MART has one);
- `sale_price`: POPCORE's price, the one this page would otherwise write as the regular price;
- `_popcore_popmart_cents`: that POP MART price in cents. The mark is how POPCORE knows the sale is its own.

Designs and Vault products never get one.

**A POP MART sale ends by itself**: the regular price goes back to POPCORE's, and the sale price and the mark are emptied,
when POP MART is no dearer, when the sales are switched off, or when the newest good POP MART Canada read is more than
8 days old. Reads are weekly, so a Monday read that fails ends them all on Tuesday, until a read works.

**Never over a sale set on the website.** An item with a sale price and no mark keeps its own sale and gets no POP MART
sale. A marked item's sale is POPCORE's: a sale typed over it on the website is replaced. Clearing it on the website
(POPCORE → Sales → Clear) leaves POP MART's price as the price customers pay until the next catalogue read, when
POPCORE sets the sale again. To end POP MART sales, switch them off in POPCORE.

**Checks.** A POP MART sale is judged by the item's own price (its sale price), never by POP MART's. So starting or
ending one while POPCORE's price stays the same waits for nothing, and its sale never waits for an OK: switching the
sales on is that OK. A change of POPCORE's own price waits as above. A Whole Set is checked against its Single Box's own
price, not the POP MART price above the box's sale. A Daily Shop product waits for the hour after the reset as any price
change does. An OK given before covers no POP MART sale (`_ok_key`).

**On the website** a POP MART sale is an ordinary WooCommerce sale: the product is on `/sales`, its card and page show
the Sale tag with the percentage off POP MART's price, the Dex emails its followers when it first sees the sale, and the
Daily Shop leaves on-sale products out of its rolls. Daily Shop products take part like any other. Told on 2026-11-30 that
19 of the 29 products on the first list were only 4¢ under POP MART, and that most of them were Daily Shop products,
the owner answered "keep the ones that are in sales out of daily shop". Such a product rolls again from the first reset
after its sale ends. Its sale starts and ends only in the hour after the reset, as above.

**At least 5% off, and never at the same price** (owner, 2026-12-02, after the first day on: "for the ones that are
$0.04 lower than POPMART, dont list it, and there are prices that are the same that are being listed too"; then, asked
whether $4.91 off a $334.90 MEGA, 1%, is a sale: "No, need 5% off"):

- A box, item or Whole Set is a POP MART sale only when POPCORE's price is at least `POPMART_SALE_MIN_PCT` (5%) under
  POP MART's (`_popmart_cheaper`), so the Sale tag always says -5% or more. POPCORE's prices end in .95 where POP
  MART's end in .99; those 4¢ had shown a bare "Sale".
- A Whole Set is one only while its Single Box's own prices make one (`_popmart_box`). The shop shows the box's price,
  so a set alone on sale listed the product on /sales at a box price no lower than POP MART's (on 2 Dec, the CRYBABY
  Plush Card Holder: $26.99 against $26.99; only its set, 6 × $26.99, was under POP MART's $167.88).

A sale written before this rule that does not meet it ends at the next write like any other ending (the regular price
goes back to POPCORE's). On 2 Dec 2026 that was 10 items: PINO JELLY Sweet Like Me, Teletubbies Companion and
Teletubbies Vibrancy (box and set each), the CRYBABY Card Holder's set, Eggy Party (a draft, 3.9% off), and the private
SPY x FAMILY Daily Life box and set. Of the 33 Daily Shop items waiting for 20:00 that day, 30 never went on sale: 29 4¢
ones and MEGA SPACE MOLLY 400%+100% Powerpuff Girls (1.5% off).

**What is not covered.** A website Whole Set with no Whole Set record in POPCORE (its POPCORE ID, `…-SET`, is not a
POPCORE product) is not priced by POPCORE at all, so it gets no POP MART sale either. On 2026-11-30 that was 20
published Whole Sets, among them `PM0450-SET` (SPY x FAMILY Anya's Daily Life DLC), whose box is on the list
(MarmaladeW/popcore-work#71).

`website_items.popmart_sale` is the mark as last written or read. `website_price_writes` keeps the item's own price
before and after (`old_cents`, `new_cents`) and, for a POP MART sale, the POP MART price set (`popmart_cents`). The
Website page's Prices panel shows a POP MART sale as "POP MART sale: $X crossed out, sale $Y".

### Read again just before the write

The catalogue is read once a day, so its prices, sale prices and Daily Shop marks can be a day old. Just before it writes any price, POPCORE reads those items and their products from the website again, by ID: one request for the products and one for each variable product's options. The checks above then run on what the website shows at that moment:
- a sale added since the daily read holds the change;
- a Daily Shop mark added since makes it wait for the reset;
- a website price that already equals POPCORE's means nothing is written.

If one of those items is gone, or carries another POPCORE ID than at the last read, no price is written. POPCORE rereads the whole catalogue first (the next pass), then judges again. Stock writes go on as before.

### Daily Shop products

popcore.ca's Daily Shop prices a customer's deal from the product's price at the moment it is read. So a price change during the day changes the price of a deal already in a customer's bag. popcore.ca's runbook (`docs/runbook/shop.md`, the Daily Shop invariants) asks for pooled products to be repriced right after the reset.

A product with `_popcore_daily_pool` = yes, and each of its options, is repriced only in the hour after the daily reset. The reset is `WEBSITE_DAILY_RESET`, 20:00 Toronto time by default, the Daily Shop's default `reset_time`. On 2026-11-10 popcore.ca's time zone was `America/Toronto`, so its 20:00 is POPCORE's 20:00.
- Until that hour, the change shows under Prices with "after the 20:00 reset".
- If the website cannot be reached in that hour, the change waits for the next day.
- If the Daily Shop's reset time is changed on the website, set `WEBSITE_DAILY_RESET` to match.

The pool mark is read again just before each price write (above), so a product added to the pool during the day waits too.

### Design prices (owner, 2026-11-12)

A confirmed design is created with its box's price (`inventory_catalog.add_designs`); that copy is not a price of the design's own. On the 11 Nov backup, 1,646 of POPCORE's 1,828 designs carried exactly their box's price, 107 had none and 66 another price. On the owner's 10 Nov website export, 1,473 of the 1,521 design drafts carried their box's price and 47 none; of the 87 live designs, 73 matched POPCORE's design price, 12 did not (#PM0027-08 The Sea Otter (Secret): $109.99 on the website, POPCORE's copy $30.99) and 2 were at their box's price.

**Where design prices are set.** Products → **确认款价格 Design prices** (`/products/design-prices`, managers). It lists every design under its box, with its IP, POPCORE's price, and the website's price and whether that listing is live or a draft. A manager can:
- type a price, or paste a column copied from a spreadsheet: one price per line fills the designs shown from that row down (a blank line leaves one as it is); lines that carry a POPCORE ID (`PM0123-05`) go to that design instead;
- select designs (one by one, a whole box, or a box's regular or secret designs) and set them to one price, or raise or lower them by a percentage or an amount;
- show only one IP, regular or secret designs (a design whose name says 隐藏, secret, hidden or chase), designs with no price set yet, designs changed today, designs live on the website, or the ones edited and not saved; and search by box, design or ID.

Nothing is saved until **检查并保存 Review & save**. The summary shows, before anything changes, each new price and what the website will do with it, judged by the website sync's own rules: which go with the next write, which are first prices, which wait for a manager's OK and why, and which designs are not on the website. **保存 Save** then sets them all in one go. A save is refused as a whole if any of those designs' prices changed since the page was loaded.

A saved price is POPCORE's price for the design (`products.price`): what the shop charges for it and what stock value counts. Each one is also kept in `design_prices`, with the price before, who set it and when. A price a manager types in the design's own editor (子项 list, 编辑) counts the same way; a rename alone sets no price.

**How recent a price is (owner, 2026-12-02: "show when was the last time the confirmed option's price was updated"; 2026-12-03: no checked mark, "just show how recent are they").** Each design shows its price's age in words and the day it was set (今天 · Dec 3, 3天前 · Nov 30, 2周前 · Nov 14; days up to two weeks, then weeks, months, years; the year is added once it is not this year), and the person's name when it was someone other than the one reading. A price a week old or more (`STALE_DAYS` in `designPriceMath.ts`: he reprices weekly) is in the warning colour, and the **一周没改 Not changed in a week** filter lists those. On a phone it sits under the price box, so a design stays one line; the wide table has it in the 现价 POPCORE column, with the full time on hover. The date comes from the design's newest `design_prices` row, and only while `products.price` still holds that price. Every other design says 无改价记录: one still at the price it was made with (its box's copy, or a price from before 2026-11-11, when prices started being recorded), and one whose price a script or an import changed since. No date is made up for those (`product_price_history` leaves confirmed designs out on purpose, so there is nothing else to read one from).

**Only a set price goes to the website.** A design's price goes out only when its latest `design_prices` row still equals its POPCORE price. Never sent:
- the price a design was created with (its box's);
- a design price written any other way: a script or import, such as the 2026-11-12 one that copied new box prices into the Kiss Kiss and Hanami designs;
- a set price later overwritten some other way. The screen marks such a design **他处改过 Changed elsewhere: not sent**, and the website keeps the last price POPCORE sent, until a manager sets a price again.

So turning the price link on, or deploying this, sends no design price at all. The 85 live designs keep their collector prices until a manager sets prices for them on this screen.

**The website can tell which designs POPCORE prices** (website session, 2026-11-12). Every design price POPCORE writes also sets the product field `_popcore_design_price_at` on that product or option, in the same write: the time of the write in UTC, ISO 8601 (`2026-11-12T20:15:30+00:00`). A later price writes the new time over it. Box, Whole Set and item prices, stock and pickup writes carry none. It goes in `meta_data` of the batch update, like `_popcore_pickup_stores`, so a pickup change in the same write keeps both. The website reads it to show "Set by POPCORE" and lock the price field on exactly those designs. POPCORE never reads it back and never removes it. A design that has the field keeps it if a manager later stops pricing it in POPCORE (its price then changed some other way), so the website should treat it as "POPCORE has priced this design", not "POPCORE will write its next price".

**No OK for a design's size of change** (owner, 2026-11-14: "for these confirmed option because i update it every week, so we dont approve these"). A design's price goes with the next write however far it moves, from a live price customers see as from a draft's copied box price. ~~A change of more than 30% from the design's own website price waited for a manager's OK (owner, 2026-11-12, "Manager OK on big jumps").~~ The summary and the Website page still say **首次定价 first price** when a design has no price of its own there yet: a draft whose price POPCORE never wrote, which nearly always carries its box's price, or a listing with no price at all.

The other checks still hold for designs: a sale price that would end or start again waits for an OK (a sale starting again emails the product's followers), a Daily Shop product waits for the reset, and the price is read again just before the write. The Clover item-name check does not apply, since designs have no Clover item. A design that shares a website product with an option that waits, waits with it.

**The website's side** (read 2026-11-12 in `popcore_plugins`, `develop` 2a425c68; nothing there was changed). popcore.ca takes a design's `regular_price` from the REST batch as it stands: designs are simple products, and no plugin or theme code locks, overrides or recalculates a Vault product's price. The storefront shows `get_price()`. What the website side still needs:
- **Dex 2.14.4 on the site before design prices go** (file 09, packaged 2026-11-05, not uploaded). Production's Dex 2.14.3 re-announces a live design's arrival on every save, at most once an hour, and each price write is a save. Stock writes already do this, so the step is on the turn-on list anyway.
- **The product screen rebuild** (website branch `claude/product-screen-ready-to-sell-4c74f1`, not merged). Its `pcat_popcore_controls()` gives designs no price lock, so the product editor would stay open and POPCORE would overwrite hand edits. Designs that POPCORE prices need the `'lock'` treatment there too.
- **Its docs**, which still say POPCORE never writes design prices: `docs/runbook/decisions.md` (*Website prices follow POPCORE…*), `docs/runbook/vault.md` (*Publish a confirmed-design draft*, step 2, and the gotcha *A Clover confirmed-design draft's price is a placeholder*), `docs/runbook/tools.md` (the publish checklist), `docs/integration/popcore-sync-probe.md` question 9.

A design price write is a product save, so the website's own observers run as for any price write (below). A live, in-stock design not yet linked to its Dex figure is linked on save (`PCAT_Publish::on_save`), which announces its arrival and emails the figure's followers. Drafts are never linked.

### What a price write does on the website

A price write saves the product through WooCommerce, so the website's own observers run:

- **Restock emails.** Followers waiting for the product are emailed when it is available. This is expected (owner, 2026-11-10).
- **Dex sale notice.** The Dex announces a sale when a save finds one it has not seen yet (`_popcore_on_sale_seen`). A sale that would start again waits for an OK. A sale that runs before and after the write is announced only if the Dex never saw it; on the 2026-11-10 data, no price that goes at once has a sale.
- **The design marker.** A design's price write also sets `_popcore_design_price_at` ([Design prices](#design-prices-owner-2026-11-12)).
- **Dex arrival.** A price write to a live design is a save. On Dex 2.14.3 that re-announces the design's arrival (at most once an hour), as a stock write does; Dex 2.14.4 announces only a real change to live. See [Design prices](#design-prices-owner-2026-11-12).

**Change a box's or an item's price in POPCORE (Clover), and a design's on 确认款价格 Design prices, not on the website.** An edit made on the website is put back at the next full catalogue read. A design no manager has priced in POPCORE keeps the website's price.

## Web orders

The sync reads orders changed since its last read, with two minutes of overlap, using the `_gmt` dates. A paid order is one with `date_paid`. Its status must not be pending, failed or checkout-draft.

- **Paid.** POPCORE keeps a Website order. It holds the order number, status, paid time, totals, payment title, Stripe transaction id, delivery or pickup, pickup store, and lines (POPCORE ID, name, quantity, line total, website product and variation). Since 2026-11-19 it also keeps the pickup code and the delivery facts for the [web orders board](web-orders-board.md), refreshed on every read. It never keeps names, emails, phones, addresses or notes.
  - Each line is linked by the POPCORE ID of the item it sold, as the last catalogue read found it. The line's SKU is a barcode and is not read. If that read found no ID on the item, POPCORE reads the ID from that one product or variation on the website. This covers an item added, or given its ID, since the last read. An item deleted from the website leaves its line unlinked.
  - Its items are taken out of stock in one `consume`, by the actor `popcore:website` (named "Website"), with the reason `网站订单 Website order #<n>`.
  - **A pickup comes off its pickup store first** (owner, 2026-11-22: "for markham pickup they come off markham floor"), then `WEBSITE_DELIVERY_STORE` (DT), then any other live store. A pickup store that is not live yet is skipped.
  - **A delivery comes off one store when one store has all of it** (owner, 2026-11-26: the courier collects from the store the order was filled from). DT if it has the whole order (owner, 2026-11-19: "we ship our product from downtown"), else the next live store that has the whole order. Only when no store has all of it is it taken from DT first and then the others.
  - **A store's own sealed sets count as its boxes** (popcore-work#128, 2026-11-27). Order #42170 took a Smiski Living box off MK's floor, though DT had it as one sealed set upstairs and no loose box; the owner said it should have come from DT. Since then, when a store's loose boxes of a blind box run out, the order opens as few of that store's own sealed sets as it needs before another store is asked. This holds for every check above: whether DT (or MK) has the whole delivery, the DT-then-others fallback, and a pickup's own store.
    - **A set comes down to the floor and opens there** (owner, 2026-11-27, popcore-work#149: "we do not open sets upstairs, we take single box from downstairs"): set −1 where it is kept and its boxes +N on that store's floor, then the order's boxes are taken off the floor. The boxes not taken stay loose on the floor. A set on the floor opens first, then upstairs, then the warehouse. Until 2026-11-28 a set opened where it was kept, and its boxes stayed there.
    - **The order is marked 请核对 Check** (owner, 2026-11-27: "take the order, but make sure it is flagged"): `website_orders.checks` keeps `set_opened` with the store and the number of sets, and the [board](web-orders-board.md) shows it on the card.
    - The opening is its own `correction` (`网站订单开端 Website order opened a set #<n>`, source `website_order_open`), posted in the same transaction just before the order's consume, by the same actor. It stays out of the store's closing, like the order. The order is still one consume of its boxes, so the board, `_popcore_fill_stores` and a cancel read it as before.
    - Only a set the 日报 paste may open opens: a verified blind box whose verified sealed set has a recorded size (its conversion, `product_conversions.output_per_input`). A confirmed design or an item never opens a set.
    - In an order that also sells the Whole Set, the Whole Set takes its sealed sets first, and the boxes open only the sets left.
    - The website numbers are unchanged: a Single Box still counts loose boxes only, and a Whole Set still counts sealed sets (below).
  - **What a store may have sold since its last report does not count when the order picks its stores** (popcore-work#144, 2026-11-27). Order #42224 went to DT for a Sonny Angel Animal Ver.1 box DT had sold out of that afternoon: DT's report was not in, so POPCORE still had 2 on DT's floor, though the website number already left them out (the [shop hold](#the-shops-sales-since-its-last-report)). Since then every check above (the one store with the whole delivery, the DT-then-others fallback, a pickup's own store) leaves each store's shop hold out of its loose units, floor first, as the website number does. Only an order that cannot be filled with the hold left out also takes the held boxes, rather than wait for a manager.
    - **A store with sealed sets of the box keeps the order and takes its floor boxes first** (popcore-work#149, Black Friday 2026-11-27). Neither store's report was in, so the hold left out 1,177 DT units, and orders #42224, #42232 and #42233 opened sealed sets upstairs although DT's floor had the boxes (Sa圣诞: 18 on the floor, hold 35). Staff take single boxes from the floor. So when such a store's loose boxes less the hold run short, the order takes the boxes the hold guessed sold, floor first, before any set comes down. A store with no sealed set of the box still goes as above: its held boxes count as gone, and the order goes to a store that has it.
    - **Every order that takes boxes the hold guessed sold is marked 请核对 Check** (`maybe_sold` in `website_orders.checks`, with the store and the boxes), the last-try orders above included.
  - For a pickup, and for a delivery no single store can fill, what the first store lacks comes from the next, so one order can come from DT and MK together. The order's store is the first one it took from; a waiting order shows the first store it would take from.
    - Until 2026-11-26 a delivery always took DT's part first, so an order DT had only part of came from both stores.
    - Until 2026-11-19 a pickup at a live store was filled from that store alone, and a delivery from DT alone. From 2026-11-19 to 2026-11-22 every order came off DT first, pickups too. Orders recorded then keep the places they were taken from, and a cancel puts their items back there.
  - In each store, units are picked **from the floor first, then upstairs, then the warehouse** (owner, 2026-11-19: "stock should be taken from floor first, as we have many loose box orders, those are always taken from floor"). Staff pick web orders from the floor. Boxes kept in opened sets on the floor never count.
    - The order is the same for every kind of stock. A confirmed design or an item on the floor comes off the floor first too; one with no floor stock comes from upstairs.
    - A Whole Set (`<box>-SET`) is its own product, and sealed sets are kept upstairs or in the warehouse, so a Whole Set order still takes a sealed set and never loose floor boxes ([Whole Sets](#whole-sets)).
    - Before the owner's 2026-11-19 change, web orders were picked upstairs and warehouse first, then the floor. Orders recorded before it keep the places they were taken from, and a cancel still puts their items back there.
  - Orders paid before the sync was turned on are ignored, because the opening count already holds them.
- **Cancelled after it was recorded.** The items go back exactly where they came from, as a `correction` of the order's consume (`网站订单取消 Website order cancelled`). WooCommerce restores its own number too.
  - A set the order opened stays open: the boxes taken from it go back loose where it was opened (popcore-work#128).
  - If POPCORE cannot put them back, for example because it no longer has access, the order waits as *cancelled, not yet back in stock*.
- **Refunded.** The order is marked refunded, but no stock moves. WooCommerce does not restock a refund either, unless staff tick "Restock refunded items". A returned piece is received in POPCORE like any return.
- **Cannot be filled.** The order waits on the Website page with its reason, and its units stay off the website number. The reasons are:
  - an item with no POPCORE ID on the website, or with an ID POPCORE does not have (`unknown_item`);
  - the live stores together do not have enough (`not_enough_stock`);
  - no live store can fill it (`no_live_store`);
  - the website has no stock access at a store it needs to take from (`no_store_access`);
  - the order was paid again after a cancel (`reopened`).

  The Website page names each order line as staff know it (owner, 2026-11-19): the product's 记账名, or its official name when it has none, or the website's name for a line POPCORE could not link. A recorded order shows the stores it came from (`出库 DT`, `出库 DT + MK`).

  A manager then either presses **Try again** (after counting, receiving, or setting the item's POPCORE ID on the website), or **Settled** with a reason. Try again reads a missing ID from the item on the website straight away. Settled takes nothing out of stock.

### Where the courier collects a delivery

Owner, 2026-11-26 (popcore-work#121), after a FleetNow driver came to Downtown for a box only Markham had: the driver collects from the store the order was filled from. popcore.ca books FleetNow with that store's address, and for that it needs POPCORE's answer. POPCORE writes it on the website's order, in the field `_popcore_fill_stores` (`PUT /orders/<id>` with `meta_data`):

| POPCORE's state of a delivery | `_popcore_fill_stores` | What the website does (FleetNow 1.2.13, switch on) |
| --- | --- | --- |
| Taken out of stock at one store | `dt` or `mk` | Books FleetNow from that store |
| Taken from two stores | `dt,mk` (the order's own store first) | Books nothing; staff bring it to one store, then Dispatch via Fleetnow |
| Waiting for a manager, whatever the reason | `none` | Books nothing until staff dispatch it |
| No answer within 15 minutes | | Books from Downtown, with a note on the order |

- The answer goes in the same 30-second pass that records the order, after the orders are read and before the stock numbers. After **Try again** fills a waiting order, it goes at once.
- It is written only when it changes. POPCORE keeps what it last told the website (`website_orders.fill_stores`), so an order is not written twice. The write changes the order on the website, so the next pass reads that order once more and finds nothing new.
- Only deliveries get an answer, and only while they are open (not completed, cancelled or refunded). A pickup has no courier. An order settled by hand keeps `none`: staff choose the store when they dispatch it.
- If the website refuses the write, the stock numbers still go out, the Website page shows the error, and the next pass tries again. An order the website no longer has is left alone.
- Store codes are the website's lowercase ones. POPCORE sends its own store codes in lowercase, so a third live store would be sent as its code and the website would hold the booking until it has an address for it.
- The [web orders board](web-orders-board.md) shows each delivery at the store it leaves from.

### Each store's count (popcore-work#140)

The courier collects a delivery at one store (above). POPCORE picks that store only when it records the paid order. The owner wants the customer told before paying when an order will come from two stores. The website cannot tell from its own numbers. It has each item's total and, on the product, which stores have it, but not how many each store has.

So POPCORE writes each linked item's count per store in the product field `_popcore_store_stock`:

- The value is a JSON string, compact, with its keys sorted: `{"dt":3,"mk":0}`. Every live store is named by its lowercase code, with 0 when it has none. A store that is not live is not named.
- It goes on every linked simple product and option: Single Box, Whole Set, design or item. Never on a variable parent, and never on an item POPCORE cannot link.
- Each number is how many units of the item one order line could take from that store alone, as a web order is filled (`_take`):
  - the loose units at the store's floor, upstairs and warehouse, without boxes kept in opened sets, less the store's shop hold (since 2026-11-27, popcore-work#144: an order leaves it out too);
  - for a blind box, also the store's own sealed sets of it times boxes per set, when such a set may open (a verified blind box whose verified sealed set has a recorded size);
  - for a Whole Set, its sealed sets only. No order makes a Whole Set from loose boxes, so the floor's sure sets do not count here.
- It is not the website number. `WEBSITE_KEEP_BACK`, the floor's sure sets and the units of orders waiting for a manager stay out, because the count says where an order would be filled from. A Single Box with 4 loose boxes and one sealed set of 12 at DT shows 4 on the website and `{"dt":16}` here.
- The website's delivery checkout compares the bag with these counts. When no one store has the whole bag, it tells the customer before paying that the order comes from two stores.
- It goes in the same batch write as the item's other changes, and only when it changes. `website_items.store_stock` keeps what the website was last told or read. The daily catalogue read reads it back, so a hand edit is put back. A value that is not a string counts as none and is written again.
- Upgrading (migration `website_items_store_stock`) adds the column empty. The next pass then writes the count on every linked item once, in batches of 100. After that, an item is written whenever a store's count changes, even when its website number does not, for example when a sealed set arrives.

Each count is for one order line. A Single Box and its own Whole Set in one bag both use the same store's sealed sets, so each line can fit its count and the bag still not fit that store: with 14 loose boxes and 2 sealed sets of 12 at DT, the box counts 38 and the Whole Set 2, yet 16 boxes and 2 Whole Sets do not fit DT (`_take` gives the Whole Set line the 2 sets first, and the box then has only its 14 loose). So a blind box also carries its sealed sets, in the product field `_popcore_store_sets`:

- The value is a JSON string, compact, with its keys sorted: `{"dt":2,"mk":0,"per":12,"set":34567}`. Every live store is named by its lowercase code with its sealed sets of the box, `per` is the boxes per set, and `set` is the website item (product or option id) that holds that set.
- It goes on every linked blind box whose sealed set may open: the same sets its count already includes. Every other linked item gets `''`, so a value left from before (a set that may no longer open) is cleared. Never on a variable parent or an item POPCORE cannot link.
- `set` is the website item linked to the very set `_take` opens for this box, found by the box's latest conversion (`_set_to_open`), not by the `<ID>-SET` naming. It is left out when no linked item holds that set; then nothing in a bag shares the box's sets. POPCORE writes the pairing rather than letting the website pair the two by their POPCORE IDs, because the set an order opens is the conversion's, and an ID can point elsewhere.
- With both lines in one bag, a store fits when it has the Whole Sets (the set's own count) and its loose boxes (the box's count less sets × `per`) plus the sets left × `per` cover the boxes. Across stores, the Whole Set line takes its sets store by store first, then the box takes loose boxes and opens only the sets left in each store, as `_take` does. popcore.ca's `pcc_store_plan()` decides this way; a test proves it matches `_take_order` on every bag of up to 44 boxes and 4 Whole Sets (`test_a_box_and_its_whole_set_in_one_bag_are_judged_as_take_order_fills_them`).
- It goes in the same batch write as the item's count, and only when it changes. `website_items.store_sets` keeps what the website was last told or read. The daily catalogue read reads it back, so a hand edit is put back. A value that is not a string is written again.
- Upgrading (migration `website_items_store_sets`) adds the column empty. The next pass then writes the field on every linked blind box with a set, once. After that, a box is written when its sealed sets change, which nearly always changes its count in the same write.
- POPCORE still decides when it records the order. The website's note is a forecast from the last pass's numbers.

Web orders take stock but are not POPCORE sales. Closing leaves their documents out of the store day's source token, so a web order paid while the manager reviews closing never makes it stale. Store reports and closing totals do not include them.

The website's stock access is an ordinary **Users → Store operations access** grant for `popcore:website`. It is given once for each store when that store is first seen live. An admin can revoke it, and it is never granted again behind their back.

## Turning it on

This order matters: the first write reaches real customers and staff email.

1. **WordPress must see HTTPS** (website session).
   - The 2026-10-25 probe found that WooCommerce ignores a correct key, because WordPress believes requests come over plain HTTP (Cloudflare Flexible SSL).
   - Fix it with Cloudflare SSL/TLS mode **Full (strict)**, or the host's equivalent.
   - Then Tools → Site Health must say "Your site is using HTTPS".
   - Until then, POPCORE shows "The website refused POPCORE's key".
2. **A sync user and key** (website admin).
   - Users → Add New: `popcore-sync`, role **Shop Manager**, an owner-controlled email, and a long random password nobody uses.
   - WooCommerce → Settings → Advanced → REST API → Add key for that user, **Read/Write**.
   - Revoke keys that are no longer used ("Popmart Upload", maybe "Stallion Express").
3. **Stock emails** (website admin). The first write sets every linked item's stock.
   - WooCommerce → Settings → Products → Inventory: turn off or repoint the low-stock and out-of-stock emails. They go to a workshown.com address today; the 2026-11-01 dry run would send about 80 low-stock and 180 out-of-stock emails.
   - Restock and Dex followers are emailed when an item comes back in stock. That is about 10 items in the dry run.
4. **POPCORE IDs on the website** (website session). Each product and option POPCORE should keep in step carries its ID in `_popcore_id`, written by the `popcore-catalog` plugin. There is no SKU import: SKUs stay barcodes, and POPCORE never changes them.
5. **Server settings** (POPCORE admin, on the droplet). In `/root/POPCORE/popcore_app/.env`:
   - set `WEBSITE_URL=https://popcore.ca`, `WEBSITE_KEY` and `WEBSITE_SECRET`;
   - optionally set `WEBSITE_SHOP_OPENS` (12:00), `WEBSITE_DAILY_RESET` (20:00), `WEBSITE_KEEP_BACK` (0) and `WEBSITE_DELIVERY_STORE` (DT);
   - restart POPCORE.
   The background job starts only when the key is set. Never print the key lines.
6. **POPCORE → 网站 Website** (admin).
   - Press **Read website products**. It takes a minute or two.
   - Read **What turning on changes**: the items that sell out, come back or are low, the pickup changes, the POPCORE IDs not in POPCORE, any ID on two items, and the items without an ID.
   - Read **价格 Prices**, the prices the first write changes, and **价格待确认 Prices waiting for an OK**. A manager can OK held prices before or after turning on.
   - Design prices go only after a manager sets them on Products → 确认款价格 Design prices; Dex 2.14.4 must be on the site first.
   - Press **Turn on**. The first write follows within 30 seconds.
   - **Turn off** stops every write and order reading. The website keeps its last numbers and prices.

### On staging

POPCORE staging (`staging.popcore.store`) talks to the test copy `staging.popcore.ca` only: with `APP_ENV=staging`, `config()` refuses any other `WEBSITE_URL` (`STAGING_WEBSITE_HOST`), so every website call there fails rather than reach popcore.ca. Its scheduler is off, so the 30-second job starts only with `WEBSITE_BACKGROUND_SYNC=1`. Setup: [operations-resilience.md](operations-resilience.md), Staging.

## Limits

- **In-store sales at DT reach POPCORE only when the day's report is pasted,** until Clover is connected. The hold above covers each item's best day, not every day. Paste each day's report after closing: a report pasted during the day stops the hold for the rest of that day. Reading Clover alone would not close the gap, because 47% of DT's units are sold off the card machine (随手记: cash, transfer, WeChat, Alipay). POPCORE's Clover checkout, where every sale is rung through POPCORE, removes it.
- **Between the order read and the stock write** of one 30-second pass, a newly paid order can be overwritten by a number POPCORE just changed for the same item. WooCommerce's own 32-minute checkout hold still protects the moment of payment.
- **A Single Box counts loose boxes only,** never boxes inside sealed sets. Its count per store does count them, as an order can open them ([Each store's count](#each-stores-count-popcore-work140)). A Whole Set counts sealed sets and the whole sets the floor boxes are sure to have ([Whole Sets](#whole-sets)).
- **Sealed sets opened since the last report.** The daily report's 出库入店 lines open sealed sets upstairs (or in MK's warehouse) onto the floor as boxes. Until that day's report is pasted, POPCORE still counts those sealed sets, and the Whole Set still shows them. No hold covers this yet. Between 2026-11-01 and 2026-11-08, DT's reports opened 8 to 19 sealed sets a day, at most 3 of one set; MK's opened 4 to 23. The daily report records no Whole Set sold as a set (a set sold counts as its boxes, off the floor).
- **Other ways to pay.** The PayPal gateway, WooCommerce POS and the website's own Special Orders "Arrived" button change stock outside POPCORE's checkout. Keep them off while the sync is on (probe questions 5 and 6).
- **Vault products** follow their POPCORE IDs like any item. Vault items without an ID keep their placeholder quantities.
- **Upgrading from the SKU link** (migration `website_items_popcore_id`) adds the `popcore_id` column. It also empties the saved catalogue read, because the links it held were made by SKU. Press **Read website products** before the preview or turning on.
- **Upgrading to prices** (migration `website_prices`) adds the price, Daily Shop and Vault columns, the OK table `website_price_oks` and the log `website_price_writes`. It also empties the saved catalogue read, because that read holds no prices: without them POPCORE could neither tell a change nor judge it. Press **Read website products** before the preview or turning on. When the sync is on, the next pass rereads the catalogue before it writes anything.
- **A Whole Set POPCORE has no sealed set for** shows sold out (above) and keeps the website's price.
- **A batch the website takes only in part** can leave a box at its new price and its Whole Set at the old one. The rest is written in the next pass, or waits for an OK: a new OK is needed, because an OK covers only the change it was given for.
- **Partial refunds** never move stock.
- **Upgrading to design prices** (migration `design_prices`) adds the table `design_prices`, empty, so no design price goes until a manager sets one. The catalogue read stays as it is.
- **A design set aside before 2026-11-12.** A price typed in the design's editor before this release is not recorded as set, so it does not go until a manager sets it again.

## Local checks

- `tests/test_website_sync.py`: the floor-set rule (24, 25, 36, 37 boxes at 12 per set), Whole Sets counting sealed sets and the floor's sure sets store by store after opened sets and the shop hold, an unknown set size, a Whole-Set-only listing's pickup stores, a Whole Set order with only floor sets waiting for a manager and holding its set, linking by `_popcore_id` (any case, never by SKU, a parent's stray ID ignored, an ID on two items linking neither), drafts and disabled options, the upgrade from the SKU link, an order line whose item was added since the last read or deleted, the website number, keep-back, the hold until the daily report is in, opened sets, turning on, writes only on change, the floor first then upstairs, a pickup from its own store first and a delivery from one store when one has all of it (DT first, one order from both when neither does, a cancel back to both, a short pickup waiting at its store), a store's own sealed sets opened for its boxes on its floor (DT's set before MK's loose boxes, DT's sets and then MK's when neither has it all, an MK pickup from MK's set, the Whole Set taking its sets first, a cancel leaving the set open), a store with sealed sets taking its held floor boxes before a set opens, the 请核对 Check marks, the website told which store filled each delivery (`none` while it waits, the store after Try again, never twice, a refused write tried again without holding up stock), order lines named by 记账名 or official name, closing exclusion, cancel, orders that wait and hold their units, MK pickup while MK is not live, orders from before the switch, and a refused key. It uses a fake WooCommerce and blocks every real request.
  - Prices: boxes and items get POPCORE's price, and Whole Sets boxes per set × the box, never the set record's own price. Designs, Vault products, old records and records without a price keep theirs. The sale price is never written. Only changes are written, and a website edit is put back at the next read. The log.
  - Changes held for being big, a first price, unchecked against Clover, or a set unlike its box, with the other option. A set the website refused goes once its box has.
  - The manager's OK, for exactly the change shown and used only once. Sales that would end or start.
  - The read just before a write: a new sale, a new Daily Shop mark, and swapped POPCORE IDs.
  - The Daily Shop hour, `WEBSITE_DAILY_RESET`, and the upgrade.
  - Each store's count (popcore-work#140): every count equals the most `_take` fills one line with from that store alone (loose units, boxes kept in an opened set, a set that opens and one that may not, a Whole Set), checked against `_take` itself. Every live store is named and no other. The count is never the website number (floor sure sets, shop hold, waiting orders, keep-back). It goes with the item's other changes, only when it changes, and is remembered after the website takes it; a refused write goes again. A hand edit is put back at the next read. A parent or an unlinked item gets none. The upgrade writes every linked item's count once.
- `tests/test_design_prices.py`: a design's box price is never sent, at turn-on, after a new box price copied into designs, or over a price a manager set; a price set on the screen or in the design's editor goes, and a rename sets none; first prices (a draft at its box's price, or none, or a hand-set draft price) go without an OK; a live design's +36% and a draft's +50% over the price POPCORE wrote go without an OK too (owner, 2026-11-14), while a change that would restart a sale waits; every design price write sets `_popcore_design_price_at` (a simple product, an option, beside a pickup change in the same write), and box prices carry none; the summary before saving matches what the sync does; the list, grouped by box, with secrets, website prices and "changed today"; a save refused as a whole when a price moved, input refusals, idempotent saves; removing a design with a set price; the upgrade.
- `tests/browser/check_design_prices.py`: the 确认款价格 screen at 390 and 1440 px, against the real Flask app and the same fake: typing, a pasted column, one price for a box's regular designs then +10%, the secret apart, the review, the save, and the writes, a +36% jump included, with nothing waiting on 网站 Website. Staff cannot open it. `frontend/src/pages/Products/designPriceMath.test.ts` covers reading prices and pasted columns.
- `tests/browser/check_website_sync.py`: the page at 390 and 1440 px, against the real Flask app and the same fake. It covers reading products, the preview (including where a Whole Set number comes from), turning on, an order that waits and is settled, a price that goes and one a manager OKs, managers unable to turn the sync on, and staff unable to open the page.
