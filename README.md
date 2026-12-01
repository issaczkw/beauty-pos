# Myanmar POS

First milestone: record a cash sale offline and verify that it survives restarting the program. This prototype uses Python 3 and SQLite and runs locally.

## Quick start

1. Accept the GitHub collaborator invitation, then clone the private repository. In VS Code, open the Command Palette, choose **Git: Clone**, and enter `https://github.com/issaczkw/beauty-pos.git`. Open the cloned folder when prompted.
2. Open **Terminal → New Terminal** in VS Code. Run `python3 --version` to check that Python 3 is installed. The app uses Python’s standard library and SQLite. On Windows, use `py -3` in place of `python3` in the commands below.
3. Choose the desktop app or a browser demo.

### Desktop POS

```sh
python3 -m tkinter
python3 gui.py --db trial.sqlite3
```

The first command opens a small Tk test window. Close it before starting the POS. If it fails, install Tkinter for the Python installation you’re using. On first launch with a new database, save the generated **owner** and **staff** passwords shown on screen. Sign in as **owner**, open **Catalog**, and click **Add demo cosmetics** to load sample items. Use the same database filename on later runs to keep your demo stock and sales.

### Browser demos

- **Quick preview.** Run `python3 web_preview.py` and open [localhost:8000](http://localhost:8000). You can also use **Terminal → Run Task → POS: Start localhost preview** in VS Code.
- **Full designer cosmetics demo.** Run the command below and open [localhost:8001](http://localhost:8001). You can switch between the sample Owner and Staff roles in the demo.

```sh
python3 -c "from tempfile import TemporaryDirectory; from full_preview import FullServer; d = TemporaryDirectory(); FullServer(('127.0.0.1', 8001), d.name, None).serve_forever()"
```

Keep the terminal running while using a browser demo. Press **Ctrl+C** to stop it. The full demo starts a fresh sandbox each time. Each person can clone the repo and run their own preview on their computer.

## Cashier window

Run `python3 gui.py` from this folder using a Python distribution with Tkinter.
Search by product name or SKU, set a quantity, and click **Add to cart**.
Add additional products, choose a payment method, and click **Record sale**.
The checkout saves all cart items and updates stock in one transaction.

KBZPay, Wave Money and MMQR sales start pending. Check the merchant app, then
select the matching sale and click **Confirm selected QR**. The app records
staff confirmation locally and does not contact payment providers. The summary
shows cash and verified QR collected today in Myanmar time plus all outstanding QR.

The desktop and CLI share stock and the database. The desktop history includes
earlier CLI cash sales. The CLI demo lists the single-item sales created by the CLI.
To open a separate demo, use `python3 gui.py --db trial.sqlite3`.

## Command-line demo

Open a terminal in this folder and run:

```sh
python3 pos.py products
python3 pos.py sell demo-001 RICE 2
python3 pos.py sales
python3 pos.py products
python3 pos.py sell demo-001 RICE 2
```

Each command starts a fresh process. On a fresh database, the sale totals 7,000 MMK and rice stock falls from 20 to 18. Reusing the same sale ID with the same item and quantity reports the existing sale without reducing stock again. Give each new sale a new ID.

The sample database lives beside the script. To run a fresh trial in another database, pass `--db trial.sqlite3` before the command.

## Cosmetics shop edition

- **Checkout:** Search by name, brand, category, shade, size, SKU or barcode. A keyboard
  scanner can enter a barcode followed by Enter to add one unit. Open a saved sale
  to view its itemized receipt and copy the receipt text.
- **Beauty catalog:** Add and edit variants, store barcode and cost, set reorder
  thresholds, and record stock deliveries or write-offs with a reason. The expiry
  field tracks the earliest date for each SKU, with a 60-day alert. Update that
  date as stock changes. It is a reminder and does not allocate lots at checkout.
- **Reports:** See Myanmar-day payment totals, 30-day best sellers, and export
  catalog or sales CSV. Save a local SQLite backup to a private location. The
  backup is unencrypted and can be opened with `python3 gui.py --db backup.sqlite3`.
- **Demo:** Click **Add demo cosmetics** in the Beauty catalog on a trial database
  to populate five sample cosmetics. The normal database remains compatible with
  your earlier cart, products and sales.

The shop name is **test**. Use **Review & pay** to add a fixed MMK discount,
record cash received and see change, or save an optional customer name and QR
reference. Receipts and sales CSVs include these details. Collection totals use
the amount after discounts. Best-seller values are shown before order discounts.

## Test shop admin

Use **Admin** to zero all stock while keeping the catalog, or to clear all sales,
receipts, and pending payment records. Clearing sales resets the sales reports
and leaves current stock quantities in place. Each action asks for confirmation
and applies only to the database opened in that window.

To remove one product, open **Admin**, choose the SKU under the stock item
selector, and click **Delete selected stock item**. This removes the SKU and
its remaining quantity from the active catalog and checkout. Historic sales
and receipts retain the item.
**Delete all stock** sits beside that action and applies it to every active SKU
after confirmation. **Zero all stock** keeps the product listings available.

**Factory reset** clears all shop records in the open database. Type
`RESET` to confirm. The catalog stays empty on restart, and you can add new
products or explicitly load sample cosmetics. Files exported or backed up
outside the open database are separate.

## Daily sales records

Open **Records**, choose a date from **Calendar** or type it as `YYYY-MM-DD`
and press Return. **Previous day**, **Next day**, and **Today** also change the
date. The list uses the sale date in Myanmar time and shows the current
payment status for each sale. Select a sale to open its receipt.

## Owner and staff sign-in

The desktop app opens to sign-in each time. A fresh database generates two
accounts, **owner** and **staff**, and shows their passwords before the first
sign-in. Use **Change password** to update your own password and **Sign out**
before handing the counter to another person.

- **Owner** can use Checkout, Catalog, Records, Reports and Admin.
- **Staff** can ring up sales, view recent sale receipts and confirm QR payments
  at Checkout.

Account hashes are stored in the local SQLite database. A shop factory reset
keeps accounts so the permissions still apply when signing back in. Use macOS
file permissions to control who can directly open or replace the database file.

## Browser preview in VS Code

Use **Terminal → Run Task → POS: Start localhost preview**, or run
`python3 web_preview.py` from the project folder. Open
`http://localhost:8000` on this Mac.

To share with someone on the same Wi-Fi, stop the localhost task and use
**POS: Start shared Wi-Fi preview**. Enter the address printed by
`ipconfig getifaddr en0`, then send the same-Wi-Fi URL printed by the task.
Leave the preview running while they use it. This is a local-network link.

The browser preview is a shared sandbox with its own `web-demo.sqlite3`.
It includes sample products, checkout, date-filtered sales, and receipts.
Everyone using the shared preview can make demo sales. Desktop accounts, stock,
and sales are separate. Use demo data only.

## Store operations

- **Returns and shade exchanges.** Owner opens a confirmed sale receipt from
  Records or Checkout and selects **Return / exchange**. Choose an item, quantity,
  condition and reason. Only sealed returns replenish sellable stock. Cash
  exchanges record the original refund and replacement sale together. Wallet
  refunds are recorded locally after they are issued in the merchant app, and
  wallet replacements are recorded separately.
- **Shifts.** Staff or owner opens a shift with an opening float, then logs
  cash in or payouts with reasons. Cash sales and refunds are added automatically
  while the shift is open. Owner closes with the counted cash and a note if
  there is a variance. Pending QR belongs to its own total.
- **Supplier batches.** Owner uses **Operations → Receive delivery** for supplier,
  invoice, batch, cost, expiry and quantity. Checkout allocates the earliest
  unexpired batch first. Use **Write off batch** for expired or damaged lot units.
- **Burmese checkout and thermal receipts.** Use the language button in the
  header. Open a receipt and choose **Print 58 mm** or **Print 80 mm**, then select
  matching paper and turn off browser headers and footers in the print dialog.
  Burmese characters need a Myanmar-capable system font or fallback.
- **Phone stocktake.** Owner exports a count sheet from **Operations**, counts
  items with a stocktake client that supports the exported JSON format, and imports the resulting file with
  **Review phone counts**. Review and approve before stock changes. Counts
  with stale quantities are rejected. For a negative variance among
  batch-tracked units, use **Write off batch** so the affected lot is explicit.

### Desktop language

The header language switch applies across sign-in, both roles, registers,
Catalog, Records, Reports, Operations, Admin, and receipt previews. Product
names, brands, colors, shades, categories, saved monetary amounts, IDs,
barcodes and entered notes keep their original values. Burmese mode localizes
the interface labels and controls. Native file dialogs use the system language
for their built-in controls.
