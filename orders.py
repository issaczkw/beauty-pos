"""Multi-item orders and manually verified payments."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from operations import allocate_stock, initialize_operations, log_sale

SHOP_TIME = ZoneInfo("Asia/Yangon")
UTC = ZoneInfo("UTC")

PAYMENT_METHODS = ("Cash", "KBZPay", "Wave Money", "MMQR")


@dataclass(frozen=True)
class SaleDetails:
    discount: int = 0
    tendered: int | None = None
    customer: str = ""
    reference: str = ""


def initialize_orders(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            method TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            verified_at TEXT
        );
        CREATE TABLE IF NOT EXISTS order_items (
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            sku TEXT NOT NULL REFERENCES products(sku),
            name TEXT NOT NULL,
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            price_mmk INTEGER NOT NULL,
            PRIMARY KEY(order_id, sku)
        );
        CREATE TABLE IF NOT EXISTS sale_details (
            order_id TEXT PRIMARY KEY REFERENCES orders(order_id),
            discount INTEGER NOT NULL CHECK(discount >= 0),
            tendered INTEGER, customer TEXT NOT NULL, reference TEXT NOT NULL
        );
        CREATE VIEW IF NOT EXISTS register_history AS
            SELECT orders.order_id, method, orders.created_at, verified_at,
                   SUM(quantity * price_mmk) - COALESCE(sale_details.discount, 0) AS total
            FROM orders JOIN order_items USING(order_id)
            LEFT JOIN sale_details USING(order_id)
            GROUP BY orders.order_id
            UNION ALL
            SELECT sale_id, 'Cash', created_at, created_at, quantity * unit_price_mmk
            FROM sales;
    """)
    initialize_operations(db)


def record_order(db, order_id, cart, method, details=SaleDetails(), *, expected_subtotal=None,
                 operator=""):
    with db:
        db.execute("BEGIN IMMEDIATE")
        return record_order_in_transaction(db, order_id, cart, method, details,
                                           expected_subtotal=expected_subtotal, operator=operator)


def record_order_in_transaction(db, order_id, cart, method, details, *, expected_subtotal=None,
                                operator=""):
    if method not in PAYMENT_METHODS or not cart or any(qty < 1 for qty in cart.values()):
        raise ValueError("Choose a payment method and add at least one item.")
    if details.discount < 0 or (method != "Cash" and details.tendered is not None):
        raise ValueError("Invalid discount or cash amount.")
    existing = db.execute("SELECT method FROM orders WHERE order_id = ?", (order_id,)).fetchone()
    if existing:
        lines = db.execute("SELECT sku, quantity FROM order_items WHERE order_id = ?",
                           (order_id,)).fetchall()
        if existing[0] != method or dict(lines) != cart or sale_details(db, order_id) != details:
            raise ValueError("Order ID is already used for a different checkout.")
        return db.execute("SELECT total FROM register_history WHERE order_id = ?",
                          (order_id,)).fetchone()[0]
    if db.execute("SELECT 1 FROM sales WHERE sale_id = ?", (order_id,)).fetchone():
        raise ValueError("Order ID is already used for a cash sale.")
    db.execute("""
        INSERT INTO orders (order_id, method, verified_at)
        VALUES (?, ?, CASE WHEN ? = 'Cash' THEN CURRENT_TIMESTAMP END)
    """, (order_id, method, method))
    total = 0
    for sku, qty in cart.items():
        product = db.execute("""
            SELECT name, price_mmk, stock FROM products WHERE sku = ?
            AND sku NOT IN (SELECT sku FROM archived_products)
        """, (sku,)).fetchone()
        if product is None or product[2] < qty:
            raise ValueError(f"Insufficient stock for {sku}. Update the cart and try again.")
        name, price, stock = product
        allocate_stock(db, order_id, sku, qty, stock)
        db.execute("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)",
                   (order_id, sku, name, qty, price))
        db.execute("UPDATE products SET stock = stock - ? WHERE sku = ?", (qty, sku))
        total += qty * price
    if expected_subtotal is not None and total != expected_subtotal:
        raise ValueError("Prices changed. Review the cart and try again.")
    if details.discount >= total and details.discount:
        raise ValueError("The discount must be smaller than the subtotal.")
    total -= details.discount
    if details.tendered is not None and details.tendered < total:
        raise ValueError("Cash received is less than the amount due.")
    db.execute("INSERT INTO sale_details VALUES (?, ?, ?, ?, ?)",
               (order_id, details.discount, details.tendered, details.customer, details.reference))
    log_sale(db, order_id, method, total, operator)
    return total


def sale_details(db, order_id):
    row = db.execute("""
        SELECT discount, tendered, customer, reference FROM sale_details WHERE order_id = ?
    """, (order_id,)).fetchone()
    return SaleDetails(*row) if row else SaleDetails()


def verify_payment(db, order_id):
    with db:
        db.execute("""
            UPDATE orders SET verified_at = CURRENT_TIMESTAMP
            WHERE order_id = ? AND method <> 'Cash' AND verified_at IS NULL
        """, (order_id,))


def shop_day_bounds(day):
    start = datetime.combine(day, time.min, SHOP_TIME)
    return tuple(moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
                 for moment in (start, start + timedelta(days=1)))


def sales_on_day(db, day):
    return db.execute("""
        SELECT h.order_id, h.created_at, h.method, h.verified_at, h.total,
               COALESCE(d.customer, ''), COALESCE(d.reference, '')
        FROM register_history h LEFT JOIN sale_details d USING(order_id)
        WHERE h.created_at >= ? AND h.created_at < ?
        UNION ALL
        SELECT id, created, method, created, -amount, '', reason FROM returns_log
        WHERE created >= ? AND created < ?
        ORDER BY 2 DESC, 1 DESC
    """, shop_day_bounds(day) * 2).fetchall()


def daily_totals(db):
    bounds = shop_day_bounds(datetime.now(SHOP_TIME).date())
    return db.execute("""
        WITH payments AS (
            SELECT method, verified_at, total FROM register_history
            UNION ALL SELECT method, created, -amount FROM returns_log
        )
        SELECT COALESCE(SUM(CASE WHEN method = 'Cash' AND verified_at >= ? AND verified_at < ?
                                 THEN total ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN method <> 'Cash' AND verified_at >= ? AND verified_at < ?
                                 THEN total ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN verified_at IS NULL THEN total ELSE 0 END), 0)
        FROM payments
    """, bounds + bounds).fetchone()
