"""Catalog and reporting tabs for the cosmetics cashier."""

import csv
import sqlite3
from pathlib import Path
from tkinter import StringVar, Toplevel, ttk
from i18n import (
    Choice, error_text, is_burmese, messagebox, money, number, pick_file, set_title,
    simpledialog, stock_reason, tr, ui_button, ui_label,
)

from beauty import CATEGORIES, FIELDS, SAMPLES, adjust_stock, expiry_status, product_rows, save_product
from orders import daily_totals


class BeautyDesk:
    def __init__(self, cashier, catalog_page, report_page):
        self.cashier = cashier
        self.db = cashier.database
        self.catalog_page = catalog_page
        self.report_page = report_page
        self.scope = StringVar(value="All products")
        self.query = StringVar()
        self.catalog_rows = []
        self.stats = StringVar()
        self.collection_amounts = [StringVar() for _ in range(3)]

        catalog_header = ttk.Frame(catalog_page, style="Desk.TFrame")
        catalog_header.grid(row=0, sticky="ew", pady=(0, 9))
        ui_label(catalog_header, text="Catalog", style="Title.Desk.TLabel").pack(side="left")
        ui_label(catalog_header, textvariable=self.stats, style="Muted.Desk.TLabel").pack(
            side="right", anchor="s", pady=(0, 4)
        )
        bar = ttk.Frame(catalog_page, style="Desk.TFrame")
        bar.grid(row=1, sticky="ew", pady=(0, 8))
        for label, action in (
            ("New product", self.new_product), ("Edit product", self.edit_product),
            ("Adjust stock", self.adjust), ("Export CSV", self.export_catalog),
            ("Add demo cosmetics", self.add_samples),
        ):
            style = "Cash.TButton" if label == "New product" else "TButton"
            ui_button(bar, text=label, style=style, command=action).pack(side="left", padx=(0, 6))
        search_bar = ttk.Frame(catalog_page, style="Desk.TFrame")
        search_bar.grid(row=2, sticky="ew", pady=(0, 8))
        ui_label(search_bar, text="Search products", style="Desk.TLabel").pack(
            side="left", padx=(0, 8)
        )
        search = ttk.Entry(search_bar, textvariable=self.query, width=28)
        search.pack(side="left", fill="x", expand=True)
        ui_button(search_bar, text="Clear", command=lambda: self.query.set("")).pack(
            side="left", padx=(6, 0)
        )
        search.bind("<Escape>", lambda _: self.query.set(""))
        selector = Choice(search_bar, textvariable=self.scope, state="readonly", width=18,
                                values=("All products", "Low stock", "Expiry alerts"))
        selector.pack(side="right")
        selector.bind("<<ComboboxSelected>>", lambda _: self.render_catalog())
        self.query.trace_add("write", lambda *_: self.render_catalog())
        catalog_page.columnconfigure(0, weight=1)
        catalog_page.rowconfigure(3, weight=1)
        self.items = cashier.table(catalog_page, 3, (
            ("item", "Product", 160, "w"), ("brand", "Brand", 85, "w"),
            ("group", "Category", 75, "w"), ("variant", "Shade / size", 105, "w"),
            ("price", "Price (MMK)", 75, "e"), ("stock", "Stock", 55, "e"),
            ("expiry", "Expiry alert", 100, "w"),
        ), height=13)
        self.items.tag_configure("alert", foreground="#9a374a")
        self.items.bind("<Double-1>", lambda _: self.edit_product())
        ui_label(catalog_page, text="Stock adjustment history", style="Section.Desk.TLabel").grid(
            row=4, sticky="w", pady=(12, 5)
        )
        self.changes = cashier.table(catalog_page, 5, (
            ("time", "Myanmar time", 170, "w"), ("sku", "SKU", 100, "w"),
            ("delta", "Change", 60, "e"), ("reason", "Reason", 240, "w"),
        ), height=4)

        report_page.columnconfigure(0, weight=1)
        report_page.rowconfigure(3, weight=1)
        heading = ttk.Frame(report_page, style="Desk.TFrame")
        heading.grid(row=0, sticky="ew", pady=(0, 3))
        ui_label(heading, text="Reports", style="Title.Desk.TLabel").pack(side="left")
        ui_label(heading, text="Myanmar time", style="Muted.Desk.TLabel").pack(side="right")
        cards = ttk.Frame(report_page, style="Desk.TFrame")
        cards.grid(row=1, sticky="ew", pady=(8, 20))
        for column, (label, amount) in enumerate(zip(
            ("Cash today", "QR verified today", "Outstanding QR"), self.collection_amounts
        )):
            cards.columnconfigure(column, weight=1, uniform="collections")
            card = ttk.Frame(cards, style="Card.TFrame", padding=(14, 10))
            card.grid(row=0, column=column, sticky="ew", padx=(0, 10 if column < 2 else 0))
            ui_label(card, text=label, style="Muted.Card.TLabel").pack(anchor="w")
            ui_label(card, textvariable=amount, style="CardTotal.TLabel").pack(anchor="w")
        ui_label(report_page, text="Best sellers · last 30 days",
                  style="Section.Desk.TLabel").grid(row=2, sticky="w", pady=(0, 8))
        self.best = cashier.table(report_page, 3, (
            ("name", "Product", 245, "w"), ("units", "Units ordered", 110, "e"),
            ("value", "Value before discounts (MMK)", 150, "e"),
        ), height=8)
        actions = ttk.Frame(report_page, style="Desk.TFrame")
        actions.grid(row=4, sticky="w", pady=(15, 0))
        ui_button(actions, text="Export sales CSV", command=self.export_sales).pack(side="left")
        ui_button(actions, text="Save database backup", command=self.backup).pack(
            side="left", padx=8
        )

    def render_catalog(self):
        rows = self.catalog_rows
        terms = self.query.get().casefold().split()
        scope = self.scope.get()
        selected = self.items.selection()
        self.items.delete(*self.items.get_children())
        low_count = expiry_count = shown = 0
        for sku, name, brand, category, variant, barcode, price, _, reorder, expiry, stock in rows:
            low = stock <= reorder
            alert = expiry_status(expiry)
            low_count += low
            expiry_count += bool(alert)
            if scope == "Low stock" and not low:
                continue
            if scope == "Expiry alerts" and not alert:
                continue
            searchable = " ".join((sku, name, brand, category, variant, barcode)).casefold()
            if not all(term in searchable for term in terms):
                continue
            shown += 1
            self.items.insert("", "end", iid=sku, values=(
                name, brand, category, variant, f"{price:,}", number(stock),
                f"{tr(alert)} · {expiry}" if alert else expiry,
            ), tags=("alert",) if low or alert else ())
        if selected and self.items.exists(selected[0]):
            self.items.selection_set(selected[0])
        count = f"{len(rows)} products" if shown == len(rows) else f"{shown} of {len(rows)} products"
        if is_burmese():
            count = (tr("{count} product(s)", count=number(len(rows))) if shown == len(rows)
                     else tr("{shown} of {total} products", shown=number(shown), total=number(len(rows))))
        self.stats.set("   ·   ".join((count, tr("{count} low stock", count=number(low_count)),
                                     tr("{count} expiry alerts", count=number(expiry_count)))))

    def refresh(self):
        self.catalog_rows = product_rows(self.db)
        self.render_catalog()
        self.changes.delete(*self.changes.get_children())
        for time, sku, delta, reason in self.db.execute("""
            SELECT datetime(created_at, '+6 hours', '+30 minutes'), sku, delta, reason
            FROM stock_adjustments ORDER BY id DESC LIMIT 100
        """):
            self.changes.insert("", "end", values=(time, sku, number(f"{delta:+}"), stock_reason(reason)))

        cash, qr, pending = daily_totals(self.db)
        for amount, value in zip(self.collection_amounts, (cash, qr, pending)):
            amount.set(money(value))
        self.best.delete(*self.best.get_children())
        for name, units, value in self.db.execute("""
            WITH lines AS (
                SELECT sku, quantity, price_mmk AS price, created_at
                FROM order_items JOIN orders USING(order_id)
                UNION ALL SELECT sku, quantity, unit_price_mmk, created_at FROM sales
            )
            SELECT products.name, SUM(quantity), SUM(quantity * price)
            FROM lines JOIN products USING(sku)
            WHERE created_at >= datetime('now', '-30 days')
            GROUP BY sku ORDER BY SUM(quantity) DESC, products.name LIMIT 20
        """):
            self.best.insert("", "end", values=(name, number(units), f"{value:,}"))

    def selected(self):
        selection = self.items.selection()
        if not selection:
            messagebox.showinfo("Catalog", "Select a product first.", parent=self.catalog_page)
            return None
        return selection[0]

    def new_product(self):
        self.product_form()

    def edit_product(self):
        sku = self.selected()
        if sku:
            current = next((row[:10] for row in product_rows(self.db) if row[0] == sku), None)
            if current is None:
                self.refresh()
                return
            manual_expiry = self.db.execute("SELECT expiry FROM product_details WHERE sku=?", (sku,)).fetchone()
            self.product_form((*current[:9], manual_expiry[0] if manual_expiry else ""))

    def product_form(self, current=None):
        window = Toplevel(self.catalog_page)
        set_title(window, "Edit product" if current else "New product")
        window.transient(self.catalog_page.winfo_toplevel())
        form = ttk.Frame(window, padding=20)
        form.pack(fill="both", expand=True)
        data = current or ("", "", "", "Makeup", "", "", "0", "0", "0", "")
        fields = [StringVar(value=str(value)) for value in data]
        for index, ((key, label), variable) in enumerate(zip(FIELDS, fields)):
            ui_label(form, text=label).grid(row=index, column=0, sticky="w", pady=5, padx=(0, 16))
            if key == "category":
                field = ttk.Combobox(form, textvariable=variable, values=CATEGORIES, width=27)
            else:
                field = ttk.Entry(form, textvariable=variable, width=30)
            if current and key == "sku":
                field.state(["readonly"])
            field.grid(row=index, column=1, sticky="ew")

        def save():
            try:
                save_product(self.db, [field.get() for field in fields], editing=current is not None)
            except (ValueError, sqlite3.Error) as error:
                messagebox.showerror("Product could not be saved", error_text(error), parent=window)
                return
            window.destroy()
            self.cashier.refresh()

        ui_button(form, text="Save product", style="Cash.TButton", command=save).grid(
            row=len(fields), columnspan=2, sticky="ew", pady=(14, 0)
        )
        window.grab_set()

    def adjust(self):
        sku = self.selected()
        if not sku:
            return
        delta = simpledialog.askinteger("Adjust stock", tr("{sku} · Enter units to add or subtract.", sku=sku),
                                        parent=self.catalog_page)
        if delta is None:
            return
        reason = simpledialog.askstring("Adjustment reason", "Delivery, damaged, expired, or count correction",
                                        parent=self.catalog_page)
        if reason is None:
            return
        try:
            adjust_stock(self.db, sku, delta, reason)
        except (ValueError, sqlite3.Error) as error:
            messagebox.showerror("Stock could not be adjusted", error_text(error), parent=self.catalog_page)
            return
        self.cashier.refresh()

    def add_samples(self):
        if not messagebox.askyesno("Demo products", "Add sample cosmetics and demo stock?",
                                   parent=self.catalog_page):
            return
        existing = {row[0] for row in self.db.execute("SELECT sku FROM products")}
        for row in SAMPLES:
            if row[0] not in existing:
                try:
                    save_product(self.db, [str(value) for value in row])
                    adjust_stock(self.db, row[0], 10, "Demo stock")
                except (ValueError, sqlite3.Error) as error:
                    messagebox.showerror("Demo products", error_text(error), parent=self.catalog_page)
                    break
        self.cashier.refresh()

    def export_catalog(self):
        self.export_csv("catalog.csv", [label for _, label in FIELDS] + ["Stock"],
                        product_rows(self.db))

    def export_sales(self):
        rows = self.db.execute("""
            SELECT h.*, COALESCE(d.discount, 0), d.tendered, d.customer, d.reference, 'Sale'
            FROM register_history h LEFT JOIN sale_details d USING(order_id)
            UNION ALL
            SELECT id, method, created, created, -amount, 0, NULL, '', reason, 'Refund'
            FROM returns_log
            ORDER BY created_at DESC
        """)
        self.export_csv("sales.csv", ("Order ID", "Method", "Created UTC", "Verified UTC",
                                      "Total MMK", "Discount MMK", "Cash received MMK",
                                      "Customer", "Reference or reason", "Type"), rows)

    def export_csv(self, name, headings, rows):
        destination = pick_file(save=True, title="Save sales CSV" if name == "sales.csv" else "Save catalog CSV",
                                parent=self.catalog_page, initialfile=name,
                                                   defaultextension=".csv")
        if not destination:
            return
        try:
            with open(destination, "w", encoding="utf-8-sig", newline="") as result:
                writer = csv.writer(result)
                writer.writerow(headings)
                writer.writerows(rows)
        except (OSError, sqlite3.Error) as error:
            messagebox.showerror("Export failed", error_text(error), parent=self.catalog_page)

    def backup(self):
        destination = pick_file(save=True, title="Save database backup", parent=self.report_page,
                                                   initialfile="beauty-backup.sqlite3",
                                                   defaultextension=".sqlite3")
        if not destination:
            return
        if Path(destination).exists():
            messagebox.showerror("Use a new filename", "Choose a new file for the backup.",
                                 parent=self.report_page)
            return
        try:
            target = sqlite3.connect(destination)
            try:
                self.db.backup(target)
            finally:
                target.close()
        except sqlite3.Error as error:
            messagebox.showerror("Backup failed", error_text(error), parent=self.report_page)
            return
        self.cashier.status.set(tr("Database backup saved"))

