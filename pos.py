"""Offline, single-counter cash checkout prototype."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).with_name("pos.sqlite3")
PRODUCTS = (
    ("RICE", "Rice (1 kg)", 3500, 20),
    ("WATER", "Water (1 L)", 800, 24),
    ("TEA", "Tea mix", 1000, 15),
    ("NOODLES", "Instant noodles", 1200, 30),
    ("SOAP", "Bar soap", 1800, 12),
)


def initialize(database):
    database.executescript("""
        CREATE TABLE IF NOT EXISTS store_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
            sku TEXT PRIMARY KEY, name TEXT NOT NULL,
            price_mmk INTEGER NOT NULL, stock INTEGER NOT NULL CHECK (stock >= 0)
        );
        CREATE TABLE IF NOT EXISTS archived_products (
            sku TEXT PRIMARY KEY REFERENCES products(sku),
            archived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS sales (
            sale_id TEXT PRIMARY KEY,
            sku TEXT NOT NULL REFERENCES products(sku),
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            unit_price_mmk INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)
    with database:
        database.executemany("""
            INSERT INTO products (sku, name, price_mmk, stock)
            SELECT ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM store_settings WHERE key = 'skip_demo_seed'
            )
            ON CONFLICT(sku) DO NOTHING
        """, PRODUCTS)


def sell(database, sale_id, sku, quantity):
    if quantity <= 0:
        raise ValueError("Quantity must be positive.")
    with database:
        database.execute("BEGIN IMMEDIATE")
        existing = database.execute(
            "SELECT sku, quantity, unit_price_mmk FROM sales WHERE sale_id = ?",
            (sale_id,),
        ).fetchone()
        if existing:
            if existing[:2] != (sku, quantity):
                raise ValueError("Sale ID already belongs to a different sale.")
            return existing[2] * quantity, False

        product = database.execute(
            """SELECT price_mmk, stock FROM products WHERE sku = ?
               AND sku NOT IN (SELECT sku FROM archived_products)""", (sku,)
        ).fetchone()
        if product is None:
            raise ValueError(f"Unknown SKU: {sku}")
        unit_price, stock = product
        if stock < quantity:
            raise ValueError(f"Only {stock} units available.")
        if database.execute("SELECT 1 FROM sqlite_master WHERE name='lots'").fetchone():
            from operations import allocate_stock, log_sale

            allocate_stock(database, sale_id, sku, quantity, stock)
            log_sale(database, sale_id, "Cash", unit_price * quantity, "CLI")
        database.execute(
            "INSERT INTO sales (sale_id, sku, quantity, unit_price_mmk) VALUES (?, ?, ?, ?)",
            (sale_id, sku, quantity, unit_price),
        )
        database.execute(
            "UPDATE products SET stock = stock - ? WHERE sku = ?", (quantity, sku)
        )
        return unit_price * quantity, True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("products", help="Show the five sample products and stock")
    commands.add_parser("sales", help="Show saved cash sales")
    checkout = commands.add_parser("sell", help="Record a cash sale")
    checkout.add_argument("sale_id", help="Unique ID for this sale. Reuse it when retrying.")
    checkout.add_argument("sku")
    checkout.add_argument("quantity", type=int)
    args = parser.parse_args()

    try:
        with closing(sqlite3.connect(args.db)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            initialize(database)
            if args.command == "products":
                for sku, name, price, stock in database.execute(
                    """SELECT sku, name, price_mmk, stock FROM products
                       WHERE sku NOT IN (SELECT sku FROM archived_products) ORDER BY sku"""
                ):
                    print(f"{sku:8} {name:18} {price:>6,} MMK    stock {stock}")
            elif args.command == "sales":
                rows = database.execute("""
                    SELECT sale_id, sku, quantity, unit_price_mmk
                    FROM sales ORDER BY created_at, sale_id
                """).fetchall()
                for sale_id, sku, quantity, price in rows:
                    print(f"{sale_id}  {quantity} × {sku}  {quantity * price:,} MMK")
                print(f"{len(rows)} saved sale(s)")
            else:
                total, created = sell(database, args.sale_id, args.sku.upper(), args.quantity)
                status = "Saved" if created else "Already saved"
                print(f"{status}  {args.sale_id}  {total:,} MMK")
    except (sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
