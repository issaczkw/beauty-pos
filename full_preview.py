"""Public sample POS. Each visitor receives a separate fictional store."""

from contextlib import closing
import csv
from datetime import date, datetime, timedelta
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from admin import clear_sales, delete_stock, factory_reset, zero_stock
from beauty import adjust_stock, expiry_status, initialize_beauty, product_rows, receipt, save_product
from orders import PAYMENT_METHODS, SHOP_TIME, SaleDetails, daily_totals, initialize_orders, record_order, sales_on_day, shop_day_bounds, verify_payment
from pos import initialize
from web_preview import PreviewHandler

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "full_web"
SAMPLE = json.loads((WEB / "designer-sample.json").read_text())
FIELDS = ("sku", "name", "brand", "category", "variant", "barcode", "price", "cost", "reorder", "expiry")
ARCHIVE = ROOT.parent / "beauty-pos-full-sample.zip"


def db_open(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def seed(path):
    with closing(db_open(path)) as db:
        initialize(db)
        initialize_orders(db)
        initialize_beauty(db)
        today = datetime.now(SHOP_TIME).date()
        with db:
            db.execute("DELETE FROM products")
            db.execute("INSERT INTO store_settings VALUES ('skip_demo_seed', '1')")
            for product in SAMPLE:
                sku = product["sku"]
                expiry = (today + timedelta(days=32 if sku in
                          {"DIO-LG-004", "YSL-AH-MW3", "NAR-RC-GIN"} else 270)).isoformat()
                db.execute("INSERT INTO products VALUES (?, ?, ?, ?)",
                           (sku, product["name"], product["price"], product["stock"]))
                db.execute("""
                    INSERT INTO product_details VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (sku, product["brand"], product["category"], product["variant"],
                      product["barcode"], product["cost"], product["reorder"], expiry))
                if product["stock"]:
                    db.execute("INSERT INTO stock_adjustments(sku, delta, reason) VALUES (?, ?, ?)",
                               (sku, product["stock"], "Sample opening stock"))
        record_order(db, "SAMPLE-TODAY-01", {"DIO-RD-999": 1}, "Cash", SaleDetails(discount=4000))
        record_order(db, "SAMPLE-TODAY-02", {"YSL-AH-LN4": 1}, "MMQR", SaleDetails(reference="DEMO-QR"))
        record_order(db, "SAMPLE-YESTERDAY", {"NAR-RC-CUS": 1}, "Cash")
        start, _ = shop_day_bounds(today - timedelta(days=1))
        with db:
            db.execute("""UPDATE orders SET created_at=datetime(?, '+12 hours'),
                       verified_at=datetime(?, '+12 hours') WHERE order_id='SAMPLE-YESTERDAY'""",
                       (start, start))


class FullServer(ThreadingHTTPServer):
    def __init__(self, address, data_dir, public_origin):
        super().__init__(address, FullHandler)
        self.data_dir = Path(data_dir)
        self.public_origin = public_origin
        self.hostnames = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}
        if public_origin:
            self.hostnames.add(urlsplit(public_origin).netloc)
        self.sessions = {}
        self.lock = Lock()


class FullHandler(PreviewHandler):
    def end_headers(self):
        if getattr(self, "new_session", None):
            secure = "; Secure" if self.server.public_origin else ""
            self.send_header("Set-Cookie", f"sample={self.new_session}; Path=/; HttpOnly; SameSite=Strict{secure}")
        super().end_headers()

    def session(self, create=False):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        value = cookie.get("sample")
        with self.server.lock:
            entry = self.server.sessions.get(value.value) if value else None
            if entry or not create:
                return entry
            if len(self.server.sessions) >= 100:
                raise ValueError("This preview has reached its visitor limit.")
            self.new_session = token_urlsafe(24)
            path = self.server.data_dir / (self.new_session + ".sqlite3")
            seed(path)
            entry = {"path": path, "role": "owner"}
            self.server.sessions[self.new_session] = entry
            return entry

    def do_GET(self):
        if not self.permitted():
            return
        url = urlsplit(self.path)
        static = {"/": ("index.html", "text/html"), "/full.js": ("full.js", "text/javascript"),
                  "/full.css": ("full.css", "text/css")}
        if url.path in static:
            name, kind = static[url.path]
            self.respond(200, (WEB / name).read_bytes(), kind + "; charset=utf-8")
            return
        if url.path == "/download":
            if not ARCHIVE.exists():
                self.respond(404, {"error": "Desktop sample unavailable."})
                return
            self.respond(200, ARCHIVE.read_bytes(), "application/zip")
            return
        try:
            session = self.session(create=url.path == "/api/session")
            if not session:
                self.respond(401, {"error": "Open a new sample session."})
                return
            with closing(db_open(session["path"])) as db:
                result = self.read_api(url, session, db)
            self.respond(*result)
        except (ValueError, OverflowError) as error:
            self.respond(400, {"error": str(error)})
        except sqlite3.Error:
            self.respond(503, {"error": "Sample database busy. Try again."})

    def read_api(self, url, session, db):
        params = parse_qs(url.query)
        role = session["role"]
        today = datetime.now(SHOP_TIME).date()
        if url.path == "/api/session":
            return 200, {"role": role, "day": today.isoformat(), "methods": PAYMENT_METHODS}
        if url.path == "/api/catalog":
            rows = []
            for sku, name, brand, category, variant, barcode, price, cost, reorder, expiry, stock in product_rows(db):
                item = dict(sku=sku, name=name, brand=brand, category=category, variant=variant,
                            barcode=barcode, price=price, stock=stock)
                if role == "owner":
                    item.update(cost=cost, reorder=reorder, expiry=expiry, alert=expiry_status(expiry))
                rows.append(item)
            return 200, {"products": rows}
        if url.path == "/api/recent":
            rows = db.execute("""
                SELECT order_id, created_at, method, verified_at, total FROM register_history
                ORDER BY verified_at IS NOT NULL, created_at DESC LIMIT 50
            """)
            return 200, {"sales": [sale(row) for row in rows]}
        if url.path == "/api/receipt":
            key = params.get("id", [""])[0]
            return 200, {"receipt": receipt(db, key)}
        if role != "owner":
            return 403, {"error": "Switch to Owner to use this page."}
        if url.path == "/api/records":
            day = date.fromisoformat(params.get("date", [""])[0])
            return 200, {"sales": [sale(row) for row in sales_on_day(db, day)]}
        if url.path == "/api/inventory":
            rows = db.execute("SELECT sku, delta, reason, created_at FROM stock_adjustments ORDER BY id DESC LIMIT 50")
            return 200, {"history": [dict(row) for row in rows]}
        if url.path == "/api/reports":
            best = db.execute("""
                SELECT i.name, SUM(i.quantity) AS units, SUM(i.price_mmk*i.quantity) AS value
                FROM order_items i JOIN orders o USING(order_id)
                WHERE o.created_at >= datetime('now', '-30 days')
                GROUP BY i.sku ORDER BY units DESC, i.name LIMIT 12
            """)
            return 200, {"totals": tuple(daily_totals(db)), "best": [dict(row) for row in best]}
        if url.path == "/api/sales.csv":
            output = StringIO()
            writer = csv.writer(output)
            writer.writerow(("Sale ID", "Created UTC", "Payment", "Verified UTC", "Total MMK"))
            writer.writerows(db.execute("""
                SELECT order_id, created_at, method, verified_at, total FROM register_history
                ORDER BY created_at DESC
            """))
            return 200, output.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8"
        return 404, {"error": "Page not found."}

    def do_POST(self):
        if not self.permitted():
            return
        origin = self.headers.get("Origin")
        if origin not in (self.server.public_origin, f"http://{self.headers['Host']}", None):
            self.respond(403, {"error": "Use this demo page to make changes."})
            return
        if self.headers.get("Sec-Fetch-Site") == "cross-site" or self.headers.get_content_type() != "application/json":
            self.respond(403, {"error": "Use this demo page to make changes."})
            return
        try:
            session = self.session()
            if not session:
                self.respond(401, {"error": "Open a new sample session."})
                return
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Invalid request.")
            with closing(db_open(session["path"])) as db:
                self.respond(*self.write_api(self.path, session, db, data))
        except (ValueError, OverflowError, UnicodeError) as error:
            self.respond(400, {"error": str(error)})
        except sqlite3.IntegrityError:
            self.respond(400, {"error": "That SKU or barcode already exists."})
        except sqlite3.Error:
            self.respond(503, {"error": "Sample database busy. Try again."})

    def write_api(self, path, session, db, data):
        if path == "/api/role":
            if data.get("role") not in ("owner", "staff"):
                raise ValueError("Choose an available sample role.")
            session["role"] = data["role"]
            return 200, {"role": session["role"]}
        if path == "/api/sale":
            key, method, cart = data.get("id"), data.get("method"), data.get("cart")
            if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
                raise ValueError("Invalid order ID.")
            if not isinstance(cart, dict) or not 1 <= len(cart) <= 50 or method not in PAYMENT_METHODS:
                raise ValueError("Choose items and a payment method.")
            if any(len(sku) > 80 or type(num) is not int or not 1 <= num <= 999 for sku, num in cart.items()):
                raise ValueError("Invalid quantities.")
            discount = whole(data, "discount")
            tendered = whole(data, "tendered") if data.get("tendered") is not None else None
            details = SaleDetails(discount, tendered, str(data.get("customer", ""))[:100],
                                  str(data.get("reference", ""))[:100])
            total = record_order(db, key, cart, method, details)
            return 200, {"total": total, "receipt": receipt(db, key)}
        if path == "/api/verify":
            verify_payment(db, str(data.get("id", "")))
            return 200, {"ok": True}
        if session["role"] != "owner":
            return 403, {"error": "Only Owner can change inventory or reset the store."}
        if path == "/api/product":
            values = [str(data.get(field, "")).strip()[:120] for field in FIELDS]
            save_product(db, values, editing=data.get("editing") is True)
        elif path == "/api/stock":
            delta = data.get("delta")
            if type(delta) is not int or not -1_000_000 <= delta <= 1_000_000:
                raise ValueError("Enter a valid stock change.")
            adjust_stock(db, str(data.get("sku", "")), delta, str(data.get("reason", ""))[:120])
        elif path == "/api/reset":
            action = data.get("action")
            if action == "factory" and data.get("confirmation") == "RESET":
                factory_reset(db)
            elif action == "zero":
                zero_stock(db)
            elif action == "stock":
                delete_stock(db, data.get("sku"))
            elif action == "sales":
                clear_sales(db)
            else:
                raise ValueError("Confirm a valid reset action.")
        else:
            return 404, {"error": "Page not found."}
        return 200, {"ok": True}


def whole(data, key):
    value = data.get(key, 0)
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise ValueError("Enter a valid MMK amount.")
    return value


def sale(row):
    key, created, method, verified, total, *details = row
    return {"id": key, "utc": created.replace(" ", "T") + "Z", "method": method,
            "status": "Confirmed" if verified else "Pending", "total": total,
            "customer": details[0] if details else "", "reference": details[1] if details else ""}
