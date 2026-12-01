"""Inventory lots, receipt returns, and cash shifts for the desktop POS."""

from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

MYANMAR = ZoneInfo("Asia/Yangon")


def today():
    return datetime.now(MYANMAR).date().isoformat()


def initialize_operations(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS lots (
            id INTEGER PRIMARY KEY, sku TEXT NOT NULL REFERENCES products(sku),
            supplier TEXT NOT NULL, invoice TEXT NOT NULL, batch TEXT NOT NULL,
            received INTEGER NOT NULL CHECK(received > 0),
            remaining INTEGER NOT NULL CHECK(remaining >= 0),
            cost INTEGER NOT NULL CHECK(cost >= 0), expiry TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(sku, supplier, invoice, batch)
        );
        CREATE TABLE IF NOT EXISTS lot_uses (
            sale_id TEXT NOT NULL, lot_id INTEGER NOT NULL REFERENCES lots(id),
            quantity INTEGER NOT NULL CHECK(quantity > 0),
            PRIMARY KEY(sale_id, lot_id)
        );
        CREATE TABLE IF NOT EXISTS returns_log (
            id TEXT PRIMARY KEY, sale_id TEXT NOT NULL, sku TEXT NOT NULL REFERENCES products(sku),
            quantity INTEGER NOT NULL CHECK(quantity > 0), amount INTEGER NOT NULL CHECK(amount >= 0),
            method TEXT NOT NULL, condition TEXT NOT NULL, reason TEXT NOT NULL,
            operator TEXT NOT NULL, replacement TEXT, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS shifts (
            id INTEGER PRIMARY KEY, opened TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            opened_by TEXT NOT NULL, opening_cash INTEGER NOT NULL, closed TEXT, closed_by TEXT,
            counted_cash INTEGER, expected_cash INTEGER, pending_qr INTEGER, close_note TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_open_shift ON shifts((1)) WHERE closed IS NULL;
        CREATE TABLE IF NOT EXISTS drawer_events (
            id INTEGER PRIMARY KEY, shift_id INTEGER NOT NULL REFERENCES shifts(id),
            amount INTEGER NOT NULL, kind TEXT NOT NULL, reference TEXT NOT NULL,
            reason TEXT NOT NULL, operator TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS shift_orders (
            sale_id TEXT PRIMARY KEY, shift_id INTEGER NOT NULL REFERENCES shifts(id),
            method TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS returns_by_sale ON returns_log(sale_id, sku);
    """)


def receive_lot(db, sku, supplier, invoice, batch, quantity, cost, expiry):
    if not supplier.strip() or not invoice.strip() or not batch.strip():
        raise ValueError("Enter a supplier, invoice and batch.")
    if not 1 <= quantity <= 1_000_000 or not 0 <= cost <= 1_000_000_000:
        raise ValueError("Enter a valid quantity and unit cost.")
    if date.fromisoformat(expiry).isoformat() != expiry or expiry < today():
        raise ValueError("Use an unexpired YYYY-MM-DD date.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute("""
            UPDATE products SET stock=stock+? WHERE sku=?
            AND sku NOT IN (SELECT sku FROM archived_products)
        """, (quantity, sku))
        if not cursor.rowcount:
            raise ValueError("Choose an active SKU.")
        db.execute("""
            INSERT INTO lots(sku,supplier,invoice,batch,received,remaining,cost,expiry)
            VALUES (?,?,?,?,?,?,?,?)
        """, (sku, supplier.strip(), invoice.strip(), batch.strip(), quantity, quantity, cost, expiry))
        db.execute("INSERT INTO stock_adjustments(sku,delta,reason) VALUES (?,?,?)",
                   (sku, quantity, f"Delivery · {supplier} · {invoice} · batch {batch}"))


def allocate_stock(db, sale_id, sku, quantity, stock):
    lots = db.execute("""
        SELECT id, remaining, expiry FROM lots WHERE sku=? AND remaining>0
        ORDER BY expiry, id
    """, (sku,)).fetchall()
    current_day = today()
    needed = quantity
    for lot_id, available, expiry in lots:
        if expiry < current_day:
            continue
        taken = min(needed, available)
        db.execute("UPDATE lots SET remaining=remaining-? WHERE id=?", (taken, lot_id))
        db.execute("INSERT INTO lot_uses VALUES (?,?,?)", (sale_id, lot_id, taken))
        needed -= taken
        if not needed:
            return
    untracked = stock - sum(lot[1] for lot in lots)
    if needed > untracked:
        raise ValueError(f"{sku} has insufficient unexpired stock.")


def reduce_unallocated(db, sku, stock, quantity):
    """Keep anonymous counts from silently assigning changes to a batch."""
    tracked = db.execute("SELECT COALESCE(SUM(remaining),0) FROM lots WHERE sku=?", (sku,)).fetchone()[0]
    if stock - quantity < tracked:
        raise ValueError(f"{sku} has batch-tracked units. Use Write off batch for those units.")


def write_off_lot(db, lot_id, qty, reason):
    if qty <= 0 or not reason.strip():
        raise ValueError("Enter a positive number of units and a reason.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT sku,batch,remaining FROM lots WHERE id=?", (lot_id,)).fetchone()
        if row is None or qty > row[2]:
            raise ValueError("The batch does not have that many units.")
        sku, batch, _ = row
        db.execute("UPDATE lots SET remaining=remaining-? WHERE id=?", (qty, lot_id))
        db.execute("UPDATE products SET stock=stock-? WHERE sku=?", (qty, sku))
        db.execute("INSERT INTO stock_adjustments(sku,delta,reason) VALUES (?,?,?)",
                   (sku, -qty, f"Batch {batch} write-off · {reason.strip()}"))


def refundable_items(db, sale_id):
    header = db.execute("SELECT method, verified_at FROM register_history WHERE order_id=?",
                        (sale_id,)).fetchone()
    if not header or not header[1]:
        raise ValueError("The original sale must be confirmed before refunding it.")
    lines = db.execute("""
        SELECT sku,name,quantity,price_mmk FROM order_items WHERE order_id=?
        UNION ALL
        SELECT sales.sku,p.name,quantity,unit_price_mmk FROM sales JOIN products p USING(sku)
        WHERE sale_id=? ORDER BY sku
    """, (sale_id, sale_id)).fetchall()
    discount_row = db.execute("SELECT discount FROM sale_details WHERE order_id=?", (sale_id,)).fetchone()
    discount = discount_row[0] if discount_row else 0
    total = sum(qty * price for _, _, qty, price in lines)
    prior = 0
    result = {}
    for sku, name, qty, price in lines:
        line_end = prior + qty * price
        allocation = (line_end * discount // total - prior * discount // total) if total else 0
        prior = line_end
        returned = db.execute("""
            SELECT COALESCE(SUM(quantity),0) FROM returns_log WHERE sale_id=? AND sku=?
        """, (sale_id, sku)).fetchone()[0]
        if returned < qty:
            result[sku] = (name, qty, returned, qty * price - allocation)
    return header[0], result


def refund_value(line, quantity):
    _, sold, returned, net = line
    if not 1 <= quantity <= sold - returned:
        raise ValueError("That quantity exceeds the remaining refundable units.")
    return (returned + quantity) * net // sold - returned * net // sold


def process_return(db, sale_id, sku, quantity, condition, reason, operator, replacement=None,
                   expected_difference=None):
    from orders import SaleDetails, record_order_in_transaction

    if condition not in {"Sealed", "Opened", "Damaged"} or not reason.strip():
        raise ValueError("Choose a condition and enter a return reason.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        method, items = refundable_items(db, sale_id)
        if sku not in items:
            raise ValueError("This item has already been fully returned.")
        amount = refund_value(items[sku], quantity)
        replacement_price = None
        if replacement:
            if method != "Cash":
                raise ValueError("Record the wallet refund and the replacement as separate transactions.")
            row = db.execute("SELECT price_mmk FROM products WHERE sku=?", (replacement,)).fetchone()
            if not row:
                raise ValueError("The replacement was not found.")
            replacement_price = row[0] * quantity
            if expected_difference is not None and replacement_price - amount != expected_difference:
                raise ValueError("The exchange amount changed. Review it before recording.")
        if condition == "Sealed":
            if not db.execute("""
                UPDATE products SET stock=stock+? WHERE sku=?
                AND sku NOT IN (SELECT sku FROM archived_products)
            """, (quantity, sku)).rowcount:
                raise ValueError("This SKU is archived. Record it as a non-restock return.")
            restore_return_lots(db, sale_id, sku, items[sku][2], quantity)
            db.execute("INSERT INTO stock_adjustments(sku,delta,reason) VALUES (?,?,?)",
                       (sku, quantity, f"Sealed return · {sale_id}"))
        key = "RETURN-" + uuid4().hex
        exchange = uuid4().hex if replacement else None
        db.execute("""
            INSERT INTO returns_log(id,sale_id,sku,quantity,amount,method,condition,reason,operator,replacement)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (key, sale_id, sku, quantity, amount, method, condition, reason.strip(), operator, exchange))
        if method == "Cash":
            drawer_event(db, -amount, "Refund", key, reason.strip(), operator)
        if replacement:
            record_order_in_transaction(db, exchange, {replacement: quantity}, "Cash", SaleDetails(),
                                        expected_subtotal=replacement_price, operator=operator)
        return key, (replacement_price - amount if exchange else -amount)


def restore_return_lots(db, sale_id, sku, previously_returned, quantity):
    # Allocate returns to the original sold units in the same lot order as checkout.
    rows = db.execute("""
        SELECT l.id, u.quantity, l.expiry FROM lot_uses u JOIN lots l ON l.id=u.lot_id
        WHERE u.sale_id=? AND l.sku=? ORDER BY l.expiry,l.id
    """, (sale_id, sku))
    position = 0
    for lot_id, sold, expiry in rows:
        restored = min(position + sold, previously_returned + quantity) - max(position, previously_returned)
        if restored > 0:
            if expiry < today():
                raise ValueError("This batch has expired. Record a non-restock return.")
            db.execute("UPDATE lots SET remaining=remaining+? WHERE id=?", (restored, lot_id))
        position += sold


def refund_receipt(db, key):
    row = db.execute("""
        SELECT r.sale_id, p.name, r.quantity, r.amount, r.method, r.condition, r.reason,
               r.operator, r.replacement, datetime(r.created,'+6 hours','+30 minutes')
        FROM returns_log r JOIN products p USING(sku) WHERE r.id=?
    """, (key,)).fetchone()
    if not row:
        return None
    sale_id, name, quantity, amount, method, condition, reason, operator, replacement, created = row
    return ("test  /  BEAUTY POS\n" + f"Refund {key}\nOriginal sale {sale_id}\n{created}  Myanmar time\n\n"
            + f"{name} × {quantity}\nRefund  {amount:,} MMK · {method}\n"
            + f"Condition: {condition}\nReason: {reason}\nRecorded by: {operator}\n"
            + (f"Replacement sale: {replacement}\n" if replacement else ""))


def open_shift(db, operator, opening_cash):
    if not 0 <= opening_cash <= 1_000_000_000:
        raise ValueError("Enter a valid opening cash amount.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM shifts WHERE closed IS NULL").fetchone():
            raise ValueError("A shift is already open.")
        db.execute("INSERT INTO shifts(opened_by,opening_cash) VALUES (?,?)", (operator, opening_cash))


def drawer_event(db, amount, kind, reference, reason, operator):
    db.execute("""
        INSERT INTO drawer_events(shift_id,amount,kind,reference,reason,operator)
        SELECT id,?,?,?,?,? FROM shifts WHERE closed IS NULL
    """, (amount, kind, reference, reason, operator))


def log_sale(db, sale_id, method, total, operator):
    db.execute("""
        INSERT INTO shift_orders SELECT ?,id,? FROM shifts WHERE closed IS NULL
    """, (sale_id, method))
    if method == "Cash":
        drawer_event(db, total, "Sale", sale_id, "", operator)


def cash_movement(db, operator, amount, reason):
    if not amount or not reason.strip() or abs(amount) > 1_000_000_000:
        raise ValueError("Enter a non-zero cash change and a reason.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not active_shift(db):
            raise ValueError("Open a shift before recording a cash movement.")
        drawer_event(db, amount, "Cash in" if amount > 0 else "Payout", "", reason.strip(), operator)


def active_shift(db):
    return db.execute("""
        SELECT s.id,s.opened_by,s.opening_cash,
               s.opening_cash+COALESCE((SELECT SUM(e.amount) FROM drawer_events e WHERE e.shift_id=s.id),0),
               COALESCE((SELECT SUM(h.total) FROM shift_orders o JOIN register_history h ON h.order_id=o.sale_id
                   WHERE o.shift_id=s.id AND h.verified_at IS NULL),0)
        FROM shifts s WHERE s.closed IS NULL
    """).fetchone()


def close_shift(db, operator, counted, note):
    if not 0 <= counted <= 1_000_000_000:
        raise ValueError("Enter a valid counted cash amount.")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = active_shift(db)
        if not row:
            raise ValueError("There is no open shift.")
        key, _, _, expected, pending = row
        if counted != expected and not note.strip():
            raise ValueError("Explain the cash difference before closing.")
        db.execute("""
            UPDATE shifts SET closed=CURRENT_TIMESTAMP,closed_by=?,counted_cash=?,expected_cash=?,
            pending_qr=?,close_note=? WHERE id=?
        """, (operator, counted, expected, pending, note.strip(), key))
        return counted - expected
