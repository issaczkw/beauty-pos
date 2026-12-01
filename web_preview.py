"""Local, shareable POS preview with its own demo database."""

import argparse
from contextlib import closing
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

from beauty import initialize_beauty, product_rows, receipt
from orders import PAYMENT_METHODS, SHOP_TIME, initialize_orders, record_order, sales_on_day

ROOT = Path(__file__).resolve().parent
DEMO_PATH = ROOT / "web-demo.sqlite3"
DEMO_PRODUCTS = (
    ("DIO-RD-999", "Rouge Dior Lipstick", "Dior", "999 · Velvet", 138000, 14),
    ("DIO-LG-001", "Dior Addict Lip Glow", "Dior", "001 · Pink", 122000, 18),
    ("YSL-AH-LN4", "All Hours Foundation", "YSL Beauty", "LN4 · Light Neutral 4", 185000, 13),
    ("YSL-AH-MN4", "All Hours Foundation", "YSL Beauty", "MN4 · Medium Neutral 4", 185000, 8),
    ("CHN-LB-B20", "Les Beiges Healthy Glow Foundation", "Chanel", "B20", 209000, 10),
    ("ARM-LS-55", "Luminous Silk Foundation", "Armani Beauty", "5.5 · Light Medium", 219000, 4),
    ("GIV-PL-01", "Prisme Libre Loose Powder", "Givenchy", "01 · Mousseline Pastel", 179000, 9),
    ("NAR-RC-CUS", "Radiant Creamy Concealer", "NARS", "Custard", 112000, 15),
)
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def connect():
    db = sqlite3.connect(DEMO_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize_demo():
    from pos import initialize

    with closing(connect()) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS store_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)
        """)
        with db:
            db.execute("INSERT OR IGNORE INTO store_settings VALUES ('skip_demo_seed', '1')")
        initialize(db)
        initialize_orders(db)
        initialize_beauty(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            inserted = db.execute("""
                INSERT OR IGNORE INTO store_settings VALUES ('web_demo_seeded', '1')
            """)
            if inserted.rowcount:
                for sku, name, brand, shade, price, stock in DEMO_PRODUCTS:
                    db.execute("INSERT INTO products VALUES (?, ?, ?, ?)", (sku, name, price, stock))
                    db.execute("""
                        INSERT INTO product_details VALUES (?, ?, 'Makeup', ?, NULL, 0, 3, '')
                    """, (sku, brand, shade))


class PreviewHandler(BaseHTTPRequestHandler):
    def respond(self, status, payload, content_type="application/json; charset=utf-8"):
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def permitted(self):
        if self.headers.get("Host") not in self.server.hostnames:
            self.respond(403, {"error": "Use the URL printed by the preview server."})
            return False
        return True

    def do_GET(self):
        if not self.permitted():
            return
        target = urlsplit(self.path)
        try:
            if target.path in FILES:
                filename, content_type = FILES[target.path]
                self.respond(200, (ROOT / "web" / filename).read_bytes(), content_type)
                return
            with closing(connect()) as db:
                if target.path == "/api/catalog":
                    rows = product_rows(db)
                    self.respond(200, {
                        "products": [
                            {"sku": sku, "name": name, "brand": brand, "shade": shade,
                             "price": price, "stock": stock}
                            for sku, name, brand, _, shade, _, price, _, _, _, stock in rows
                        ],
                        "methods": PAYMENT_METHODS, "day": datetime.now(SHOP_TIME).date().isoformat(),
                    })
                elif target.path == "/api/records":
                    requested = parse_qs(target.query).get("date", [""])[0]
                    day = date.fromisoformat(requested)
                    rows = sales_on_day(db, day)
                    self.respond(200, {"sales": [
                        {"id": key, "utc": created.replace(" ", "T") + "Z", "method": method,
                         "status": "Confirmed" if verified else "Pending", "total": amount}
                        for key, created, method, verified, amount, _, _ in rows
                    ]})
                elif target.path == "/api/receipt":
                    key = parse_qs(target.query).get("id", [""])[0]
                    self.respond(200, {"receipt": receipt(db, key)})
                else:
                    self.respond(404, {"error": "Page not found."})
        except (ValueError, OverflowError) as error:
            self.respond(400, {"error": str(error)})
        except sqlite3.Error:
            self.respond(503, {"error": "The demo database is temporarily unavailable."})

    def do_POST(self):
        if not self.permitted():
            return
        origin = self.headers.get("Origin")
        if (origin and origin != f"http://{self.headers['Host']}") or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.respond(403, {"error": "Open the checkout from the preview page."})
            return
        if self.path != "/api/sale":
            self.respond(404, {"error": "Page not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"error": "Expected a JSON order."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("Invalid order size.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Invalid order.")
            key, method, cart = data.get("id"), data.get("method"), data.get("cart")
            if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
                raise ValueError("Invalid order ID.")
            if method not in PAYMENT_METHODS or not isinstance(cart, dict) or not 1 <= len(cart) <= 32:
                raise ValueError("Choose a payment method and add items.")
            if any(not re.fullmatch(r"[A-Z0-9-]{1,32}", sku) or type(qty) is not int
                   or not 1 <= qty <= 99 for sku, qty in cart.items()):
                raise ValueError("Check the item quantities.")
            with closing(connect()) as db:
                total = record_order(db, key, cart, method)
                body = receipt(db, key)
                self.respond(200, {"total": total, "receipt": body})
        except (ValueError, UnicodeError) as error:
            self.respond(400, {"error": str(error)})
        except sqlite3.Error:
            self.respond(503, {"error": "The demo database is busy. Try again."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--lan", type=IPv4Address, help="Mac’s private IPv4 address for same-Wi-Fi sharing.")
    args = parser.parse_args()
    if args.lan and not args.lan.is_private:
        parser.error("--lan must be a private address")
    initialize_demo()
    bind = "0.0.0.0" if args.lan else "127.0.0.1"
    with ThreadingHTTPServer((bind, args.port), PreviewHandler) as server:
        port = server.server_port
        hosts = ["localhost", "127.0.0.1"]
        if args.lan:
            hosts.append(str(args.lan))
        server.hostnames = {f"{host}:{port}" for host in hosts}
        print(f"Local preview: http://localhost:{port}", flush=True)
        if args.lan:
            print(f"Same-Wi-Fi preview: http://{args.lan}:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
