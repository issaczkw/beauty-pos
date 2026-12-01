"""Cosmetics catalog, stock adjustments, and receipts."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from operations import reduce_unallocated, refund_receipt
from orders import sale_details

SHOP_NAME = "test"

YANGON = ZoneInfo("Asia/Yangon")
CATEGORIES = ("Makeup", "Skincare", "Haircare", "Fragrance", "Body care", "Tools", "Other")
FIELDS = (
    ("sku", "SKU"), ("name", "Product name"), ("brand", "Brand"),
    ("category", "Category"), ("variant", "Shade / size"), ("barcode", "Barcode"),
    ("price", "Retail price (MMK)"), ("cost", "Unit cost (MMK)"),
    ("reorder", "Reorder at"), ("expiry", "Earliest expiry (YYYY-MM-DD)"),
)
SAMPLES = (
    ("LIP-01", "Velvet Lip Tint", "Petal Studio", "Makeup", "Rose Tea · 4 ml", "", 18500, 10500, 4, ""),
    ("SPF-50", "Daily UV Fluid SPF50", "Dew Lab", "Skincare", "50 ml", "", 32000, 21000, 5, ""),
    ("BLUSH-02", "Soft Focus Blush", "Petal Studio", "Makeup", "Peach Bloom", "", 24000, 14000, 3, ""),
    ("CLEANSER", "Cloud Gel Cleanser", "Dew Lab", "Skincare", "120 ml", "", 26500, 16500, 4, ""),
    ("MIST-01", "Amber Veil Body Mist", "Serein", "Fragrance", "100 ml", "", 39000, 25000, 2, ""),
)


def initialize_beauty(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS product_details (
            sku TEXT PRIMARY KEY REFERENCES products(sku),
            brand TEXT NOT NULL, category TEXT NOT NULL, variant TEXT NOT NULL,
            barcode TEXT UNIQUE, cost INTEGER NOT NULL, reorder INTEGER NOT NULL,
            expiry TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS stock_adjustments (
            id INTEGER PRIMARY KEY,
            sku TEXT NOT NULL REFERENCES products(sku),
            delta INTEGER NOT NULL, reason TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)


def save_product(db, values, editing=False):
    sku, name, brand, category, variant, barcode, price, cost, reorder, expiry = (
        value.strip() for value in values
    )
    sku = sku.upper()
    if not sku or not name:
        raise ValueError("SKU and product name are required.")
    price, cost, reorder = [int(value or "0") for value in (price, cost, reorder)]
    if min(price, cost, reorder) < 0:
        raise ValueError("Price, cost and reorder level must be zero or more.")
    if expiry and date.fromisoformat(expiry).isoformat() != expiry:
        raise ValueError("Enter the expiry as YYYY-MM-DD.")
    with db:
        if editing:
            cursor = db.execute("UPDATE products SET name = ?, price_mmk = ? WHERE sku = ?",
                                (name, price, sku))
            if cursor.rowcount != 1:
                raise ValueError("Product no longer exists.")
        else:
            db.execute("INSERT INTO products VALUES (?, ?, ?, 0)", (sku, name, price))
        db.execute("""
            INSERT INTO product_details VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sku) DO UPDATE SET brand=excluded.brand, category=excluded.category,
                variant=excluded.variant, barcode=excluded.barcode, cost=excluded.cost,
                reorder=excluded.reorder, expiry=excluded.expiry
        """, (sku, brand, category, variant, barcode or None, cost, reorder, expiry))
    return sku


def adjust_stock(db, sku, delta, reason):
    if not delta or not reason.strip():
        raise ValueError("Enter a non-zero change and a reason.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT stock FROM products WHERE sku=?", (sku,)).fetchone()
        if previous and delta < 0:
            reduce_unallocated(db, sku, previous[0], -delta)
        updated = db.execute("""
            UPDATE products SET stock = stock + ? WHERE sku = ? AND stock + ? >= 0
              AND sku NOT IN (SELECT sku FROM archived_products)
        """, (delta, sku, delta))
        if updated.rowcount != 1:
            raise ValueError("The adjustment would make stock negative, or the SKU is missing.")
        db.execute("INSERT INTO stock_adjustments(sku, delta, reason) VALUES (?, ?, ?)",
                   (sku, delta, reason.strip()))


def product_rows(db):
    rows = db.execute("""
        SELECT p.sku, p.name, COALESCE(d.brand, ''), COALESCE(d.category, ''),
               COALESCE(d.variant, ''), COALESCE(d.barcode, ''), p.price_mmk,
               COALESCE(d.cost, 0), COALESCE(d.reorder, 0),
               COALESCE((SELECT MIN(l.expiry) FROM lots l WHERE l.sku=p.sku AND l.remaining>0),
                        d.expiry, ''), p.stock
        FROM products p LEFT JOIN product_details d USING(sku)
        WHERE p.sku NOT IN (SELECT sku FROM archived_products)
    """).fetchall()
    return sorted(rows, key=lambda row: tuple(row[index].casefold() for index in (1, 2, 4, 0)))


def expiry_status(expiry):
    if not expiry:
        return ""
    today = datetime.now(YANGON).date()
    if date.fromisoformat(expiry) < today:
        return "Expired"
    if date.fromisoformat(expiry) <= today + timedelta(days=60):
        return "Expires soon"
    return ""


def receipt(db, order_id):
    if order_id.startswith("RETURN-"):
        body = refund_receipt(db, order_id)
        if body is None:
            raise ValueError("Return could not be found.")
        return body
    header = db.execute("""
        SELECT method, datetime(created_at, '+6 hours', '+30 minutes'), verified_at, total
        FROM register_history WHERE order_id = ?
    """, (order_id,)).fetchone()
    if header is None:
        raise ValueError("Sale could not be found.")
    method, time, verified, total = header
    items = db.execute("""
        SELECT name, quantity, price_mmk FROM order_items WHERE order_id = ?
        UNION ALL
        SELECT products.name, quantity, unit_price_mmk
        FROM sales JOIN products USING(sku) WHERE sale_id = ?
        ORDER BY 1
    """, (order_id, order_id)).fetchall()
    details = sale_details(db, order_id)
    lines = [
        f"{SHOP_NAME}  /  BEAUTY POS", f"Sale {order_id}", f"{time}  Myanmar time", "",
        *(f"{name}  × {qty}   {price * qty:,} MMK" for name, qty, price in items),
    ]
    if details.customer:
        lines.insert(3, f"Customer  {details.customer}")
    if details.discount:
        lines.append(f"Discount  −{details.discount:,} MMK")
    lines.extend(("", f"Total  {total:,} MMK", f"{method}  ·  {'Confirmed' if verified else 'Pending'}"))
    if details.tendered is not None:
        lines.extend((f"Received  {details.tendered:,} MMK",
                      f"Change  {details.tendered - total:,} MMK"))
    if details.reference:
        lines.append(f"Reference  {details.reference}")
    return "\n".join(lines) + "\n"
