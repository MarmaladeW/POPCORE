# POP MART 价格 POP MART prices

Owner, 2026-11-25 (MarmaladeW/popcore-work#91): read POP MART Canada's names, prices and stock as "a weekly regular
thing" in popcore.store. The owner chose:

- a **compare screen**: same / we are higher / we are lower / not found. It changes no price and sends nothing to the
  website, apart from the website sales below (owner, 2026-11-30).
- a weekly read on **Monday at 6:00 AM** Toronto time.
- the **March scraper removed** (`scraper.py`, with Mr. Pen and Whoopea and the old title matcher).

POP MART US is read too, in US dollars, as a reference. Prices are compared only with POP MART Canada.

## Where

Products → **POP MART 价格 POP MART prices** (`/products/popmart-prices`). Managers only.

The screen has:

- **Figures**: we are higher, we are lower, same price, not at POP MART CA.
- **Filters**: by those states, by kind (box, whole set, item), and a search.
- **One row per POPCORE product**:
  - our price;
  - POP MART CA's price, option, and in stock or sold out, with a link to the product on popmart.com;
  - the difference;
  - POP MART US's price and stock.
- **Read now**: the read starts within a minute and takes about two.
- **Link**, for a product whose name differs from POP MART's. See Matching.

## Reading

`popmart_prices.py`:

- POP MART's search pages, `https://www.popmart.com/{ca,us}/search/<word>?page=N&pageSize=100`, carry their products in
  the page (`<script id="__NEXT_DATA__">` → `props.pageProps.serverSearchRaw`: `total`, `list[]` with `id`, `title` and
  `skus[]`). A plain request reads them; no browser is needed.
- Seven words reach the catalogue: Series, Figure, Plush, Pendant, Box, MEGA, POP BEAN. Each is read to its last page,
  with a pause of one second between pages.
- 25 Nov 2026: 1,030 CA products (1,726 options) and 1,314 US products (2,184 options). Both regions took 90 s. The
  server reached both.
- **Price** is `skus[].price` in cents. `discountPrice` lower than it is POP MART's sale price, and that is the price
  compared.
- **Stock** is `skus[].stock.onlineStock`. It is a flag (0, 1 or 2), never a count, so the screen says only in stock or
  sold out.
- Each region keeps only its newest good list (`popmart_items`, one row per POP MART option). Every read is logged in
  `popmart_reads`.

**A bad read keeps the earlier list**, and the screen shows why. A read is bad when:

- a page fails or has no product data (for example, the site changed or blocked the read);
- it finds under 60% of the products of the last good read.

## When

`app.py` runs `popmart_prices.run_due()` every minute, never two at once, while the scheduler is on. It reads:

1. at once, when a manager pressed Read now (`app_settings.popmart_read_requested`);
2. otherwise, once Monday 6:00 AM Toronto time has passed (EST or EDT) and a region has no good read since then. A failed
   region tries again an hour later, until a read works that week.

A deploy with no read yet that week reads within its first minute.

A read still "running" after 20 minutes was cut off by a restart: it is closed as failed, and the next minute's check
may start again.

## Matching

POP MART's product numbers differ per region, so products are joined **by name**, never by number. `norm()` compares
names:

- in lower case;
- with × read as x and & as and;
- without punctuation;
- without a plural s;
- without the words POP MART writes on some names and not others: Blind Box, The, POP MART.

POPCORE's side:

- verified POP MART products (`PM…`) that are a box (`random_box`), an item (`ordinary`) or a whole set (`sealed_set`).
- Confirmed designs are left out: POP MART does not sell them.
- A box compares with POP MART's **Single box** option.
- An item compares with its one option, or the cheapest.
- A whole set compares with its box's POP MART product's **Whole Set** option.

On 25 Nov 2026, 446 of the 753 rows matched by name. Most of the 307 that did not are products POP MART CA does not
sell: older MEGA, regional exclusives, sold-through series. Others are named differently, often by a typo on our
side. For those:

- The screen offers up to three close POP MART names ("Is it: …?").
- A manager can link a product to any POP MART CA name (`popmart_links`, one per product). A whole set follows its box's
  link. The old fuzzy `match_title` paired unrelated products at its 85 score and is gone.

## Website sales (owner, 2026-11-30)

Owner (#91): "find the things that we sell cheaper than POPMART, and put them in sales, and mark the original price as
POPMART's price, and we mark a sale that discounts to our price". Asked, the owner chose a real website sale (not a
labelled POP MART price beside ours), the normal Sale tag, and kept the Monday-only read.

The screen's **网站促销 Website sales** panel says On or Off. An admin switches it (`POST /api/popmart-prices/sales`,
app setting `popmart_sales`); managers see it. While it is on, the website sync puts every linked box, Whole Set and
item that POPCORE sells for less than POP MART Canada on sale at popcore.ca: POP MART's price as the regular price,
POPCORE's price as the sale price. How, and when a sale ends, is in
[website-sync.md](website-sync.md#pop-mart-sales-owner-2026-11-30).

**At least 5% off, and never at the same price** (owner, 2026-12-02, after the first day: "for the ones that are $0.04
lower than POPMART, dont list it, and there are prices that are the same that are being listed too"; then, asked whether
$4.91 off a $334.90 MEGA, 1%, is a sale: "No, need 5% off"). A box, item or Whole Set goes on sale only when POPCORE's
price is at least 5% under POP MART's (`website_sync.POPMART_SALE_MIN_PCT`), so the tag always says "Sale -5%" or more.
POPCORE's .95 against POP MART's .99 had shown a bare "Sale". A Whole Set also goes on sale only while its box does,
since the shop shows the box's price: on 2 Dec the CRYBABY Plush Card Holder was on /sales at its box price, $26.99
against POP MART's $26.99, because only its Whole Set was under POP MART's set price. From 30 Nov to 2 Dec there was no
minimum.

Daily Shop products take part and stay out of the Daily Shop while on sale. The owner, 2026-11-30: "keep the ones that
are in sales out of daily shop".

`sale_prices()` gives the website sync POP MART Canada's price for each POPCORE product, by the same match as the
screen (a box with the Single box option, a Whole Set with Whole Set, a link first). It gives nothing while the switch is
off, or when the newest good Canada read finished more than 8 days ago (`SALE_MAX_AGE`): a Monday read that fails ends
every POP MART sale on Tuesday, until a read works. The panel says so.

**The "we are lower" list is longer than the website's sales.** It lists every product under POP MART, by any amount.
On 2 Dec 2026 it had 51 rows, and popcore.ca showed 7 products on sale. A row is not on the website's /sales when:

- it is less than 5% under POP MART (most are 4¢), or a Whole Set whose box is not on sale (above);
- it is a Daily Shop product: its sale starts only in the hour after the 20:00 reset, like any price change (the
  sales were switched on at 23:08 on 1 Dec, so those waited for 20:00 on 2 Dec);
- the change waits for a manager's OK on the Website page (on 2 Dec two MEGA 400%s, for a POPCORE product with no
  Clover name);
- the website item is a draft or private;
- it is a website Whole Set with no Whole Set record in POPCORE (website-sync.md, *What is not covered*).

The screen compares the Whole Set record's own price; the website compares the Whole Set's website price (boxes per set
× the box), which can differ a little.

## Not done (owner's decisions in #91)

What to do with "we are higher" products (match, or a list to approve). Nothing here does that.

## Checks

`python -m unittest discover -s popcore_app/tests -p test_popmart_prices.py` covers:

- reading every page, with a fake POP MART;
- same, higher, lower and not found, and a set following its box;
- × and plural names;
- a POP MART sale price;
- links;
- managers only;
- a failed or thin read keeping the list;
- the Monday 6:00 timing in winter and summer time, and the hourly retry;
- Read now;
- a read cut off by a restart.

`test_website_popmart_sales.py` covers the website sales: off until an admin turns them on; the box and its Whole Set
on sale with POP MART's price as the regular price; nothing again once there; a new POPCORE price; the end when POP MART
is no dearer, when switched off, and when the list is over 8 days old; never over a sale set on the website; a sale
cleared on the website set again; no sale for 4¢, under 5% or the same price (4.97% none, 5.01% one), a 4¢ sale from
before ending, and a Whole Set going on and off sale with its box but never under 5% itself.
