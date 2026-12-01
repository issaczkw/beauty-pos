"""Desktop cashier window for the local Myanmar POS prototype."""

import argparse
from contextlib import closing
import sqlite3
from tkinter import StringVar, Text, Tk, Toplevel, ttk
from pathlib import Path
from uuid import uuid4
from i18n import (
    Choice, add_tab, error_text, messagebox, money, number, read_language, set_language, set_title,
    simpledialog, table_heading, tr, translate_tree, ui_button, ui_label, write_language,
)

from admin import clear_sales, delete_stock, factory_reset, zero_stock
from beauty import SHOP_NAME, initialize_beauty, product_rows, receipt
from beauty_ui import BeautyDesk
from login_ui import AccessDesk, prompt_password_change
from operations import today
from operations_ui import OperationsDesk
from orders import PAYMENT_METHODS, daily_totals, initialize_orders, record_order, verify_payment
from payment_ui import review_payment
from pos import DB_PATH, initialize
from receipt_print import localize_receipt, open_thermal_print
from records_ui import RecordsDesk
from theme import apply_theme


class Cashier:
    def __init__(self, root, database, account, *, sign_out, host):
        self.database = database
        self.account = account
        self.burmese = read_language(database)
        set_language(self.burmese)
        self.root = root
        self.catalog = {}
        self.cart = {}
        self.order_id = uuid4().hex
        self.payment = StringVar(value="Cash")
        self.summary = StringVar()
        self.filter = StringVar()
        self.category = StringVar(value="All categories")
        self.quantity = StringVar(value="1")
        self.cart_count = StringVar(value="0 items")
        self.result_count = StringVar()
        self.total = StringVar(value="0 MMK")
        self.status = StringVar(value=tr("Ready for checkout"))

        self.refresh_title()
        screen_width, screen_height = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(1320, screen_width - 36), min(820, screen_height - 95)
        root.geometry(f"{width}x{height}+18+36")
        root.minsize(min(930, width), min(620, height))
        apply_theme(root)
        mast = ttk.Frame(host, padding=(25, 10), style="Mast.TFrame")
        mast.pack(fill="x")
        ui_label(mast, text=SHOP_NAME, style="Brand.TLabel").pack(side="left")
        ui_label(mast, text="Beauty POS", style="Mast.TLabel").pack(side="left", padx=(13, 0))
        ui_button(mast, text="Sign out", style="Mast.TButton", command=sign_out).pack(side="right")
        ui_button(mast, text="Change password", style="Mast.TButton",
                   command=lambda: prompt_password_change(root, database, account)).pack(
            side="right", padx=(0, 7)
        )
        self.language_button = ui_button(mast, text="English" if self.burmese else "မြန်မာ", style="Mast.TButton",
                                          command=self.toggle_language)
        self.language_button.pack(side="right", padx=(0, 7))
        if self.is_owner:
            ui_button(mast, text="Admin", style="Mast.TButton", command=self.open_admin).pack(
                side="right", padx=(0, 7)
            )
        ui_label(mast, text=account.role.title(), style="Mast.TLabel").pack(side="right", padx=13)

        shell = ttk.Frame(host, padding=(22, 13, 22, 9), style="Desk.TFrame")
        shell.pack(fill="both", expand=True)
        footer = ttk.Frame(shell, padding=(0, 7, 0, 0), style="Desk.TFrame")
        footer.pack(side="bottom", fill="x")
        ui_label(footer, textvariable=self.status, style="Desk.TLabel").pack(side="left")
        if self.is_owner:
            ui_label(footer, textvariable=self.summary, style="Muted.Desk.TLabel").pack(side="right")
        tabs = ttk.Notebook(shell)
        tabs.pack(fill="both", expand=True)
        desk = ttk.Frame(tabs, padding=(14, 12), style="Desk.TFrame")
        add_tab(tabs, desk, text="Checkout")
        self.build_register(desk)
        self.checkout_tabs, self.checkout_page = tabs, desk
        operations_page = ttk.Frame(tabs, padding=(14, 12), style="Desk.TFrame")
        self.operations = OperationsDesk(self, operations_page)
        root.bind("<Command-f>", lambda _: self.find_product(tabs, desk))
        root.bind("<Control-f>", lambda _: self.find_product(tabs, desk))
        if self.is_owner:
            catalog_page = ttk.Frame(tabs, padding=(14, 12), style="Desk.TFrame")
            report_page = ttk.Frame(tabs, padding=(14, 12), style="Desk.TFrame")
            records_page = ttk.Frame(tabs, padding=(14, 12), style="Desk.TFrame")
            add_tab(tabs, catalog_page, text="Catalog")
            add_tab(tabs, report_page, text="Reports")
            add_tab(tabs, records_page, text="Records")
            self.beauty = BeautyDesk(self, catalog_page, report_page)
            self.records = RecordsDesk(self, records_page)
            tabs.bind("<<NotebookTabChanged>>", lambda _: self.records.refresh()
                      if tabs.select() == str(records_page) else None)
        add_tab(tabs, operations_page, text="Operations" if self.is_owner else "Shift")
        self.refresh()
        first = self.products.get_children()
        if first:
            self.products.selection_set(first[0])
        self.update_checkout()

    @property
    def is_owner(self):
        return self.account.role == "owner"

    def build_register(self, desk):
        desk.columnconfigure(0, weight=1)
        desk.rowconfigure(2, weight=3)
        desk.rowconfigure(4, weight=2)
        heading = ttk.Frame(desk, style="Desk.TFrame")
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ui_label(heading, text="Checkout", style="Title.Desk.TLabel").pack(side="left")
        ui_label(heading, textvariable=self.result_count, style="Muted.Desk.TLabel").pack(
            side="right", anchor="s", pady=(0, 4)
        )

        tools = ttk.Frame(desk, style="Desk.TFrame")
        tools.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        ui_label(tools, text="Search or scan", style="Desk.TLabel").pack(side="left", padx=(0, 8))
        self.search = ttk.Entry(tools, textvariable=self.filter, width=20)
        self.search.pack(side="left", fill="x", expand=True)
        self.search.bind("<Return>", self.scan)
        self.search.focus_set()
        self.categories = Choice(
            tools, textvariable=self.category, state="readonly", width=15,
            translate_value=lambda value: tr(value) if value == "All categories" else value,
        )
        self.categories.pack(side="left", padx=(8, 0))
        self.categories.bind("<<ComboboxSelected>>", lambda _: self.render_catalog())
        self.products = self.table(desk, 2, (
            ("product", "Product", 175, "w"), ("variant", "Shade / size", 110, "w"),
            ("price", "Unit price", 95, "e"), ("stock", "Sellable stock", 89, "e"),
        ), height=5)
        self.products.bind("<<TreeviewSelect>>", self.update_checkout)
        self.products.bind("<Double-1>", self.add_product_row)
        self.products.bind("<Return>", lambda _: self.add_to_cart())
        self.filter.trace_add("write", lambda *_: self.render_catalog())

        history = ttk.Frame(desk, style="Desk.TFrame")
        history.grid(row=3, column=0, sticky="ew", pady=(13, 6))
        ui_label(history, text="Recent sales", style="Section.Desk.TLabel").pack(side="left")
        ui_button(history, text="Confirm QR", command=self.confirm_payment).pack(side="right")
        ui_button(history, text="View receipt", command=self.show_receipt).pack(
            side="right", padx=(0, 6)
        )
        self.sales = self.table(desk, 4, (
            ("time", "Myanmar time", 124, "w"), ("order", "Sale ID", 93, "w"),
            ("method", "Payment", 80, "w"), ("status", "Status", 83, "w"),
            ("total", "Total (MMK)", 92, "e"),
        ), height=3)
        self.sales.tag_configure("pending", foreground="#875322")
        self.sales.bind("<Return>", lambda _: self.show_receipt())

        panel = ttk.Frame(desk, style="Card.TFrame", padding=(15, 12))
        panel.grid(row=0, column=1, rowspan=5, sticky="nsew", padx=(16, 0))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(2, weight=1)
        cart_header = ttk.Frame(panel, style="Card.TFrame", borderwidth=0)
        cart_header.grid(row=0, sticky="ew")
        ui_label(cart_header, text="Current sale", style="CardTitle.TLabel").pack(side="left")
        ui_label(cart_header, textvariable=self.cart_count, style="Muted.Card.TLabel").pack(side="right")

        add_tools = ttk.Frame(panel, style="Card.TFrame", borderwidth=0)
        add_tools.grid(row=1, sticky="ew", pady=(10, 8))
        ui_label(add_tools, text="Quantity", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.quantity_input = ttk.Spinbox(add_tools, from_=1, to=1, textvariable=self.quantity, width=4)
        self.quantity_input.pack(side="left")
        self.add_button = ui_button(add_tools, text="Add selected", command=self.add_to_cart)
        self.add_button.pack(side="right")
        self.quantity.trace_add("write", self.update_checkout)

        self.cart_table = self.table(panel, 2, (
            ("item", "Item", 142, "w"), ("qty", "Qty", 35, "e"), ("line_total", "Amount", 80, "e"),
        ), height=6)
        ui_button(panel, text="Remove selected", command=self.remove_from_cart).grid(
            row=3, sticky="w", pady=(6, 12)
        )
        ttk.Separator(panel).grid(row=4, sticky="ew")
        payment_row = ttk.Frame(panel, style="Card.TFrame", borderwidth=0)
        payment_row.grid(row=5, sticky="ew", pady=(12, 6))
        ui_label(payment_row, text="Payment", style="Card.TLabel").pack(side="left")
        Choice(payment_row, textvariable=self.payment, values=PAYMENT_METHODS,
                     state="readonly", width=12).pack(side="right")
        total_row = ttk.Frame(panel, style="Card.TFrame", borderwidth=0)
        total_row.grid(row=6, sticky="ew", pady=(1, 9))
        ui_label(total_row, text="Subtotal", style="Muted.Card.TLabel").pack(side="left")
        ui_label(total_row, textvariable=self.total, style="CardTotal.TLabel").pack(side="right")
        self.cash_button = ui_button(panel, text="Review & pay", style="Cash.TButton",
                                      command=self.checkout)
        self.cash_button.grid(row=7, sticky="ew")

    def refresh_title(self):
        self.root.title(f"{SHOP_NAME} · {tr('Beauty POS')} — {tr(self.account.role.title())}")

    def toggle_language(self):
        self.burmese = not self.burmese
        write_language(self.database, self.burmese)
        self.language_button.english_label = "English" if self.burmese else "မြန်မာ"
        translate_tree(self.root)
        self.refresh_title()
        self.status.set(tr("Ready for checkout"))
        self.refresh()

    def find_product(self, tabs, desk):
        if self.search.grab_current() is None:
            tabs.select(desk)
            self.search.focus_set()
            self.search.selection_range(0, "end")
        return "break"

    def add_product_row(self, event):
        sku = self.products.identify_row(event.y)
        if sku:
            self.products.selection_set(sku)
            self.add_to_cart()

    def show_receipt(self, order_id=None):
        if order_id is None:
            selected = self.sales.selection()
            if not selected:
                self.status.set(tr("Select an order to view its receipt."))
                return
            order_id = selected[0]
        try:
            original = receipt(self.database, order_id)
        except (ValueError, sqlite3.Error) as error:
            messagebox.showerror("Receipt unavailable", error_text(error), parent=self.cash_button)
            return
        window = Toplevel(self.cash_button)
        set_title(window, "Sale receipt")
        window.transient(self.cash_button.winfo_toplevel())
        preview = Text(window, width=55, height=14, padx=18, pady=16, wrap="word")
        preview.pack(fill="both", expand=True)
        def receipt_body():
            return localize_receipt(original) if self.burmese else original

        def update_receipt():
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            preview.insert("1.0", receipt_body())
            preview.configure(state="disabled")

        window.refresh_locale = update_receipt
        update_receipt()

        def copy():
            window.clipboard_clear()
            window.clipboard_append(receipt_body())

        tools = ttk.Frame(window, padding=10, style="Desk.TFrame")
        tools.pack(fill="x")
        ui_button(tools, text="Copy receipt", command=copy).pack(side="left")

        def print_receipt(width):
            try:
                open_thermal_print(receipt_body(), width, self.burmese)
            except (OSError, ValueError) as error:
                messagebox.showerror("Print preview unavailable", error_text(error), parent=window)

        for width in (58, 80):
            ui_button(tools, text="Print {width} mm", label_values={"width": width},
                      command=lambda size=width: print_receipt(size)).pack(
                side="left", padx=(6, 0))
        if self.is_owner and not order_id.startswith("RETURN-"):
            ui_button(tools, text="Return / exchange",
                       command=lambda: self.operations.return_sale(window, order_id)).pack(side="right")

    def open_admin(self):
        if not self.is_owner:
            return
        window = Toplevel(self.cash_button.winfo_toplevel())
        set_title(window, "Test shop admin")
        window.transient(self.cash_button.winfo_toplevel())
        panel = ttk.Frame(window, padding=22, style="Desk.TFrame")
        panel.pack(fill="both", expand=True)
        ui_label(panel, text="Test shop admin", style="Section.Desk.TLabel").pack(anchor="w")

        ui_label(panel, text="Set every product quantity to zero. Keep the catalog and sales.",
                  style="Desk.TLabel", wraplength=370).pack(anchor="w", pady=(14, 4))
        ui_button(panel, text="Zero all stock",
                   command=lambda: self.admin_reset(window, reset_stock=True)).pack(anchor="w")
        ui_label(panel, text="Delete sales, returns, shift history, receipts and QR records. Sales reports reset. "
                  "Stock quantities stay as they are.",
                  style="Desk.TLabel", wraplength=370).pack(anchor="w", pady=(14, 4))
        ui_button(panel, text="Clear sales and reports",
                   command=lambda: self.admin_reset(window, reset_stock=False)).pack(anchor="w")
        ui_label(panel, text="Remove products and their remaining quantities from active stock.",
                  style="Desk.TLabel", wraplength=370).pack(anchor="w", pady=(14, 4))
        items = {f"{name}  ·  {sku}  ({tr('{stock} in stock', stock=number(stock))})": sku
                 for sku, name, *_, stock in product_rows(self.database)}
        picker = Choice(panel, state="readonly", values=tuple(items), width=42)
        picker.pack(anchor="w", pady=(0, 5))
        selected = self.products.selection()
        if selected:
            choices = list(items.values())
            if selected[0] in choices:
                picker.current(choices.index(selected[0]))
        stock_actions = ttk.Frame(panel, style="Desk.TFrame")
        stock_actions.pack(anchor="w")
        button = ui_button(stock_actions, text="Delete selected stock item",
                            command=lambda: self.admin_delete_item(window, items[picker.get()]))
        button.pack(side="left")
        delete_all = ui_button(stock_actions, text="Delete all stock",
                                command=lambda: self.admin_delete_item(window))
        delete_all.pack(side="left", padx=(8, 0))
        if not items:
            delete_all.state(["disabled"])
        if not picker.get():
            button.state(["disabled"])
        picker.bind("<<ComboboxSelected>>", lambda _: button.state(["!disabled"]))
        ttk.Separator(panel).pack(fill="x", pady=(16, 10))
        ui_label(panel, text="Erase the catalog, stock history, sales, receipts, and payment records.",
                  style="Desk.TLabel", wraplength=370).pack(anchor="w", pady=(0, 5))
        ui_button(panel, text="Factory reset", command=lambda: self.reset_shop(window)).pack(
            anchor="w"
        )
        ui_button(panel, text="Close", command=window.destroy).pack(anchor="e", pady=(16, 0))
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()

    def reset_shop(self, window):
        if not self.is_owner:
            return
        confirmation = simpledialog.askstring(
            "Factory reset",
            "This permanently erases shop data in this database. Type RESET to continue.",
            parent=window,
        )
        if confirmation is None:
            return
        if confirmation.strip() != "RESET":
            messagebox.showinfo("Factory reset cancelled", "Type RESET to confirm.", parent=window)
            return
        try:
            factory_reset(self.database)
        except sqlite3.Error as error:
            messagebox.showerror("Factory reset failed", error_text(error), parent=window)
            return
        self.cart.clear()
        self.order_id = uuid4().hex
        self.payment.set("Cash")
        self.quantity.set("1")
        self.category.set("All categories")
        self.filter.set("")
        self.render_cart()
        self.refresh()
        self.status.set(tr("Factory reset complete · shop is empty"))
        window.destroy()

    def admin_delete_item(self, window, sku=None):
        if not self.is_owner:
            return
        if sku is None:
            title = "Delete all stock?"
            prompt = ("Remove every product and its remaining quantity from the active catalog? "
                      "Past sales and receipts will stay in place.")
        else:
            title = "Delete stock item?"
            prompt = tr("Remove {sku} and its remaining stock from the active catalog?", sku=sku)
        if not messagebox.askyesno(title, prompt, parent=window, default=messagebox.NO):
            return
        try:
            count = delete_stock(self.database, sku)
        except (ValueError, sqlite3.Error) as error:
            messagebox.showerror("Stock could not be deleted", error_text(error), parent=window)
            return
        self.refresh()
        status = (f"{tr('Stock item removed')} · {sku}" if sku else
                  f"{tr('Stock removed')} · {tr('{count} product(s)', count=number(count))}")
        self.status.set(status)
        window.destroy()

    def admin_reset(self, window, *, reset_stock):
        if not self.is_owner:
            return
        if reset_stock:
            title = "Zero all stock?"
            prompt = "Set all stock quantities to zero and empty the current cart?"
        else:
            title = "Clear sales and reports?"
            prompt = "Permanently delete all sales and receipts from this database?"
        if not messagebox.askyesno(title, prompt, parent=window, default=messagebox.NO):
            return
        try:
            if reset_stock:
                count = zero_stock(self.database)
                self.cart.clear()
                self.order_id = uuid4().hex
                self.render_cart()
                status = f"{tr('Stock reset')} · {tr('{count} product(s) updated', count=number(count))}"
            else:
                count = clear_sales(self.database)
                status = f"{tr('Sales and reports reset')} · {tr('{count} sale(s) removed', count=number(count))}"
        except sqlite3.Error as error:
            messagebox.showerror("Reset failed", error_text(error), parent=window)
            return
        self.refresh()
        self.status.set(status)
        window.destroy()

    @staticmethod
    def table(parent, row, columns, height, columnspan=1):
        frame = ttk.Frame(parent)
        frame.grid(row=row, columnspan=columnspan, sticky="nsew")
        table = ttk.Treeview(frame, columns=[column[0] for column in columns],
                             show="headings", height=height, selectmode="browse")
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scrollbar.set)
        table.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        for key, title, width, anchor in columns:
            table_heading(table, key, text=title, anchor=anchor)
            table.column(key, width=width, minwidth=min(50, width), anchor=anchor)
        table.tag_configure("stripe", background="#f8f6f2")
        return table

    def refresh(self):
        rows = product_rows(self.database)
        expired = dict(self.database.execute("""
            SELECT sku, SUM(remaining) FROM lots WHERE expiry < ? AND remaining > 0 GROUP BY sku
        """, (today(),)))
        self.catalog = {row[0]: (row[1], row[6], row[10] - expired.get(row[0], 0)) for row in rows}
        self.details = {row[0]: row[2:6] for row in rows}
        if any(sku not in self.catalog for sku in self.cart):
            self.cart = {sku: qty for sku, qty in self.cart.items() if sku in self.catalog}
            self.order_id = uuid4().hex
        self.render_cart()
        categories = ("All categories", *sorted({details[1] for details in self.details.values()
                                                  if details[1]}))
        self.categories.set_choices(categories)
        if self.category.get() not in categories:
            self.category.set(categories[0])
        self.render_catalog()
        limit = -1 if self.is_owner else 50
        recent = self.database.execute("""
            SELECT order_id, datetime(created_at, '+6 hours', '+30 minutes'),
                   method, verified_at, total
            FROM register_history
            ORDER BY verified_at IS NOT NULL, created_at DESC, order_id DESC
            LIMIT ?
        """, (limit,))
        self.sales.delete(*self.sales.get_children())
        for index, (order, time, method, verified, total) in enumerate(recent):
            self.sales.insert("", "end", iid=order, values=(
                time, order[:12], tr(method),
                tr("Confirmed" if verified else "Pending"), f"{total:,}"
            ), tags=tuple(tag for tag, active in (("stripe", index % 2), ("pending", not verified))
                          if active))
        self.operations.refresh()
        if self.is_owner:
            cash, qr, pending = daily_totals(self.database)
            self.summary.set(tr("Today (MMK)  ·  Cash {cash}  ·  QR {qr}  ·  Pending {pending}",
                                cash=f"{cash:,}", qr=f"{qr:,}", pending=f"{pending:,}"))
            self.beauty.refresh()
            self.records.refresh()

    def render_catalog(self):
        selected = self.products.selection()
        query = self.filter.get().strip().casefold()
        self.products.delete(*self.products.get_children())
        visible = 0
        for sku, (name, price, stock) in self.catalog.items():
            brand, category, variant, barcode = self.details[sku]
            if self.category.get() not in ("All categories", category):
                continue
            if all(term in " ".join((name, sku, brand, category, variant, barcode)).casefold()
                   for term in query.split()):
                self.products.insert("", "end", iid=sku,
                                     values=(name, variant, money(price), number(stock)),
                                     tags=("stripe",) if visible % 2 else ())
                visible += 1
        self.result_count.set(tr("{count} product(s)", count=number(visible)) if self.burmese
                              else f"{visible} product{'s' if visible != 1 else ''}")
        if selected and self.products.exists(selected[0]):
            self.products.selection_set(selected[0])
        self.update_checkout()

    def scan(self, _event):
        code = self.filter.get().strip().casefold()
        if not code:
            return
        matches = [sku for sku, details in self.details.items()
                   if code in (sku.casefold(), details[3].casefold())]
        if len(matches) != 1:
            self.status.set(tr("Select a product from the search results."))
            return
        sku = matches[0]
        if not self.products.exists(sku):
            self.category.set("All categories")
            self.render_catalog()
        self.products.selection_set(sku)
        self.quantity.set("1")
        if self.cart.get(sku, 0) >= self.catalog[sku][2]:
            self.status.set(tr("No more units available for this item."))
            return
        self.add_to_cart()
        self.status.set(tr("Added {name} to cart", name=self.catalog[sku][0]))
        self.filter.set("")

    def selection(self):
        selected = self.products.selection()
        if not selected:
            return None, 0
        try:
            return selected[0], int(self.quantity.get())
        except ValueError:
            return selected[0], 0

    def update_checkout(self, *_):
        sku, quantity = self.selection()
        _, _, stock = self.catalog.get(sku, ("", 0, 0))
        remaining = stock - self.cart.get(sku, 0)
        self.quantity_input.configure(to=max(1, remaining))
        self.add_button.state(["!disabled"] if 1 <= quantity <= remaining else ["disabled"])
        total = sum(self.catalog[item][1] * qty for item, qty in self.cart.items())
        self.total.set(money(total))
        units = sum(self.cart.values())
        self.cart_count.set(tr("{count} item(s)", count=number(units)) if self.burmese
                            else f"{units} item{'s' if units != 1 else ''}")
        self.cash_button.state(["!disabled"] if self.cart else ["disabled"])

    def render_cart(self):
        selected = self.cart_table.selection()
        self.cart_table.delete(*self.cart_table.get_children())
        for index, (sku, qty) in enumerate(self.cart.items()):
            name, price, _ = self.catalog[sku]
            self.cart_table.insert("", "end", iid=sku, values=(name, number(qty), f"{price * qty:,}"),
                                   tags=("stripe",) if index % 2 else ())
        if selected and self.cart_table.exists(selected[0]):
            self.cart_table.selection_set(selected[0])
        self.update_checkout()

    def add_to_cart(self):
        sku, quantity = self.selection()
        if sku and 1 <= quantity <= self.catalog[sku][2] - self.cart.get(sku, 0):
            self.cart[sku] = self.cart.get(sku, 0) + quantity
            self.quantity.set("1")
            self.render_cart()

    def remove_from_cart(self):
        selection = self.cart_table.selection()
        if selection:
            del self.cart[selection[0]]
            self.render_cart()

    def checkout(self):
        if not self.cart:
            return
        method = self.payment.get()
        subtotal = sum(self.catalog[sku][1] * qty for sku, qty in self.cart.items())
        details = review_payment(self.cash_button.winfo_toplevel(), method, subtotal, burmese=self.burmese)
        if details is None:
            return
        try:
            total = record_order(self.database, self.order_id, self.cart, method, details,
                                 expected_subtotal=subtotal, operator=self.account.user_id)
        except (sqlite3.Error, ValueError) as error:
            messagebox.showerror("Sale could not be recorded", error_text(error), parent=self.cash_button)
            self.refresh()
            return
        self.cart.clear()
        self.order_id = uuid4().hex
        self.render_cart()
        self.refresh()
        status = tr("Cash sale saved") if method == "Cash" else tr("{method} payment pending", method=tr(method))
        self.status.set(f"{status} · {money(total)}")

    def confirm_payment(self):
        selected = self.sales.selection()
        if not selected or self.sales.set(selected[0], "status") != tr("Pending"):
            self.status.set(tr("Select a pending QR sale first."))
            return
        amount = self.sales.set(selected[0], "total") + " " + tr("MMK")
        if not messagebox.askyesno("Verify QR",
                                  tr("Have you matched this {amount} payment in the merchant app?", amount=amount),
                                  parent=self.cash_button.winfo_toplevel()):
            return
        try:
            verify_payment(self.database, selected[0])
        except sqlite3.Error as error:
            messagebox.showerror("Payment could not be confirmed", error_text(error), parent=self.cash_button)
            return
        self.refresh()
        self.status.set(f"{tr('QR payment confirmed')} · {amount}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db)) as database:
        database.execute("PRAGMA foreign_keys = ON")
        initialize(database)
        initialize_orders(database)
        initialize_beauty(database)
        root = Tk()
        AccessDesk(root, database, Cashier)
        root.mainloop()


if __name__ == "__main__":
    main()
