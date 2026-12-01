"""Desktop workflows for shifts, supplier deliveries, returns, and phone counts."""

from datetime import date
import json
from pathlib import Path
import sqlite3
from tkinter import StringVar, Toplevel, ttk
from i18n import (
    Choice, error_text, messagebox, money, number, pick_file, set_title, stock_reason, tr,
    ui_button, ui_label,
)

from beauty import product_rows
from operations import (
    active_shift, cash_movement, close_shift, open_shift, process_return, receive_lot,
    refund_value, refundable_items, today, write_off_lot,
)
from stocktake import apply_stocktake, new_snapshot, preview_stocktake


class OperationsDesk:
    def __init__(self, cashier, page):
        self.cashier = cashier
        self.db = cashier.database
        self.page = page
        self.operator = cashier.account.user_id
        self.summary = StringVar()
        page.columnconfigure(0, weight=1)
        page.rowconfigure(3 if cashier.is_owner else 2, weight=1)

        heading = ttk.Frame(page, style="Desk.TFrame")
        heading.grid(row=0, sticky="ew", pady=(0, 8))
        ui_label(heading, text="Cash shift", style="Title.Desk.TLabel").pack(side="left")
        self.start = ui_button(heading, text="Open shift", command=self.start_shift)
        self.start.pack(side="right")
        self.move = ui_button(heading, text="Cash in / payout", command=self.movement)
        self.move.pack(side="right", padx=6)
        self.close = ui_button(heading, text="Close shift", command=self.close_active_shift)
        if cashier.is_owner:
            self.close.pack(side="right")
        ui_label(page, textvariable=self.summary, style="Section.Desk.TLabel").grid(
            row=1, sticky="w", pady=(0, 12)
        )
        if cashier.is_owner:
            self.build_owner_tools(page)
        else:
            self.events = cashier.table(page, 2, (
                ("kind", "Movement", 95, "w"), ("amount", "MMK", 75, "e"),
                ("staff", "Recorded by", 110, "w"), ("reason", "Reason", 260, "w"),
            ), height=5)

    def build_owner_tools(self, page):
        tools = ttk.Frame(page, style="Desk.TFrame")
        tools.grid(row=2, sticky="ew", pady=(0, 8))
        ui_label(tools, text="Supplier batches", style="Section.Desk.TLabel").pack(side="left")
        for text, function in (
            ("Receive delivery", self.delivery), ("Write off batch", self.writeoff),
            ("Export count sheet", self.export_count), ("Review phone counts", self.import_counts),
        ):
            ui_button(tools, text=text, command=function).pack(side="right", padx=(6, 0))
        self.lots = self.cashier.table(page, 3, (
            ("sku", "SKU", 105, "w"), ("batch", "Batch", 85, "w"),
            ("supplier", "Supplier", 140, "w"), ("invoice", "Invoice", 115, "w"),
            ("expiry", "Expiry", 95, "w"), ("cost", "Unit cost", 90, "e"),
            ("remaining", "Available", 80, "e"),
        ), height=6)
        self.lots.tag_configure("expired", foreground="#922d45")
        ui_label(page, text="Closed shifts", style="Section.Desk.TLabel").grid(row=4, sticky="w", pady=(10, 5))
        self.history = self.cashier.table(page, 5, (
            ("id", "Shift", 55, "w"), ("date", "Closed · Myanmar time", 165, "w"),
            ("by", "Closed by", 85, "w"), ("expected", "Expected", 90, "e"),
            ("counted", "Counted", 90, "e"), ("variance", "Variance", 90, "e"),
            ("qr", "Pending QR", 95, "e"), ("note", "Note", 120, "w"),
        ), height=3)

    def refresh(self):
        shift = active_shift(self.db)
        self.start.state(["disabled"] if shift else ["!disabled"])
        for button in (self.move, self.close):
            button.state(["!disabled"] if shift else ["disabled"])
        if shift:
            key, operator, opening, expected, pending = shift
            self.summary.set(f"{tr('Shift')} {number(key)} · {tr(operator.title())}   |   {tr('Opening')} {money(opening)}"
                             f"   |   {tr('Expected')} {money(expected)}   |   {tr('Pending QR')} {money(pending)}")
        else:
            self.summary.set(tr("No shift open"))
        if not self.cashier.is_owner:
            self.events.delete(*self.events.get_children())
            if shift:
                for kind, amount, operator, reason in self.db.execute("""
                    SELECT kind,amount,operator,reason FROM drawer_events
                    WHERE shift_id=? ORDER BY id DESC LIMIT 100
                """, (shift[0],)):
                    self.events.insert("", "end", values=(tr(kind), f"{amount:+,}", tr(operator.title()), stock_reason(reason)))
            return
        selected = self.lots.selection()
        self.lots.delete(*self.lots.get_children())
        for key, sku, batch, supplier, invoice, expiry, cost, available in self.db.execute("""
            SELECT id,sku,batch,supplier,invoice,expiry,cost,remaining FROM lots
            ORDER BY remaining=0,expiry,sku,id
        """):
            self.lots.insert("", "end", iid=str(key),
                             values=(sku, batch, supplier, invoice, expiry, f"{cost:,}", number(available)),
                             tags=("expired",) if available and expiry < today() else ())
        if selected and self.lots.exists(selected[0]):
            self.lots.selection_set(selected[0])
        self.history.delete(*self.history.get_children())
        for key, closed, operator, expected, counted, pending, note in self.db.execute("""
            SELECT id,datetime(closed,'+6 hours','+30 minutes'),closed_by,
                   expected_cash,counted_cash,pending_qr,close_note
            FROM shifts WHERE closed IS NOT NULL ORDER BY id DESC LIMIT 100
        """):
            self.history.insert("", "end", values=(number(key), closed, tr(operator.title()), f"{expected:,}",
                                f"{counted:,}", f"{counted-expected:+,}", f"{pending:,}", note))

    def form(self, title, fields, submit, parent=None):
        parent = parent or self.page
        window = Toplevel(parent)
        set_title(window, title)
        window.transient(parent.winfo_toplevel())
        panel = ttk.Frame(window, padding=20, style="Desk.TFrame")
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(1, weight=1)
        ui_label(panel, text=title, style="Section.Desk.TLabel").grid(
            row=0, columnspan=2, sticky="w", pady=(0, 10))
        values = []
        for index, (label, initial, options) in enumerate(fields, start=1):
            ui_label(panel, text=label, style="Desk.TLabel").grid(
                row=index, column=0, sticky="w", padx=(0, 12), pady=4)
            variable = StringVar(value=initial)
            values.append(variable)
            if options is None:
                field = ttk.Entry(panel, textvariable=variable, width=30)
            else:
                field = Choice(panel, textvariable=variable, values=options,
                                     state="readonly", width=29)
            field.grid(row=index, column=1, sticky="ew")

        def save():
            try:
                if submit(*(value.get().strip() for value in values)) is False:
                    return
            except (ValueError, sqlite3.Error, OSError) as error:
                messagebox.showerror(title, error_text(error), parent=window)
                return
            window.destroy()
            self.cashier.refresh()

        ui_button(panel, text="Cancel", command=window.destroy).grid(
            row=len(values)+1, column=0, sticky="w", pady=(12, 0))
        ui_button(panel, text="Review / Save", style="Cash.TButton", command=save).grid(
            row=len(values)+1, column=1, sticky="e", pady=(12, 0))
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()

    def start_shift(self):
        self.form("Open cash shift", [("Opening cash (MMK)", "0", None)],
                  lambda opening: open_shift(self.db, self.operator, int(opening)))

    def movement(self):
        self.form("Cash movement", [("Amount (+ cash in / − payout)", "", None), ("Reason", "", None)],
                  lambda amount, reason: cash_movement(self.db, self.operator, int(amount), reason))

    def close_active_shift(self):
        if not self.cashier.is_owner:
            return

        def save(counted, note):
            variance = close_shift(self.db, self.operator, int(counted), note)
            self.cashier.status.set(f"{tr('Shift closed')} · {tr('Cash variance')} {variance:+,} {tr('MMK')}")
        self.form("Close shift", [("Counted cash (MMK)", "", None),
                                  ("Explain any variance", "", None)], save)

    def delivery(self):
        items = {f"{row[0]} · {row[1]}": row[0] for row in product_rows(self.db)}
        if not items:
            messagebox.showinfo("Receive delivery", "Add a product in Catalog first.", parent=self.page)
            return
        fields = [("Product", next(iter(items)), tuple(items)), ("Supplier", "", None),
                  ("Invoice", "", None), ("Batch code", "", None), ("Units", "", None),
                  ("Unit cost (MMK)", "", None), ("Expiry (YYYY-MM-DD)", "", None)]
        self.form("Receive supplier delivery", fields, lambda item, supplier, invoice, batch, qty, cost, expiry:
                  receive_lot(self.db, items[item], supplier, invoice, batch, int(qty), int(cost), expiry))

    def writeoff(self):
        selected = self.lots.selection()
        if not selected:
            messagebox.showinfo("Write off batch", "Select a batch first.", parent=self.page)
            return
        self.form("Write off batch", [("Units", "", None), ("Reason", "", None)],
                  lambda qty, reason: write_off_lot(self.db, int(selected[0]), int(qty), reason))

    def return_sale(self, parent, sale_id):
        if not self.cashier.is_owner:
            return
        try:
            method, items = refundable_items(self.db, sale_id)
        except (ValueError, sqlite3.Error) as error:
            messagebox.showerror("Return unavailable", error_text(error), parent=parent)
            return
        if not items:
            messagebox.showinfo("Return", "All items on this sale have already been returned.", parent=parent)
            return
        labels = {f"{sku} · {name} ({tr('{count} available', count=number(sold-returned))})": sku
                  for sku, (name, sold, returned, _) in items.items()}
        replacements = {"Refund only": None}
        prices = {}
        if method == "Cash":
            for sku, name, _, _, variant, _, price, _, _, _, stock in product_rows(self.db):
                if stock:
                    replacements[f"{sku} · {name} · {variant}"] = sku
                    prices[sku] = price
        fields = [("Item", next(iter(labels)), tuple(labels)), ("Units", "1", None),
                  ("Condition", "Sealed", ("Sealed", "Opened", "Damaged")), ("Reason", "", None),
                  ("Replacement shade / SKU", "Refund only", tuple(replacements))]

        def save(item, quantity, condition, reason, choice):
            qty = int(quantity)
            sku, replacement = labels[item], replacements[choice]
            value = refund_value(items[sku], qty)
            difference = prices[replacement] * qty - value if replacement else -value
            instruction = (tr("Collect {amount}.", amount=money(difference)) if difference > 0
                           else tr("Refund {amount} via {method}.", amount=money(-difference), method=tr(method))
                           if difference < 0 else tr("No money changes hands."))
            if method != "Cash":
                instruction += "\n" + tr("Issue the refund in the merchant app first. This POS records it.")
            if not messagebox.askyesno("Confirm return", instruction, parent=parent):
                return False
            key, _ = process_return(self.db, sale_id, sku, qty, condition, reason,
                                    self.operator, replacement, expected_difference=difference)
            self.cashier.status.set(f"{tr('Return saved')} · {key[:16]}")
            return True

        self.form("Return or exchange", fields, save, parent)

    def export_count(self):
        path = pick_file(save=True, title="Export count sheet", parent=self.page, initialfile="stocktake-catalog.json",
                                            defaultextension=".json", filetypes=[("Stocktake file", "*.json")])
        if path:
            try:
                Path(path).write_text(json.dumps(new_snapshot(self.db), ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, sqlite3.Error) as error:
                messagebox.showerror("Export failed", error_text(error), parent=self.page)
            else:
                self.cashier.status.set(tr("Count sheet exported"))

    def import_counts(self):
        path = pick_file(title="Review phone counts", parent=self.page, filetypes=[("Stocktake file", "*.json")])
        if not path:
            return
        try:
            if Path(path).stat().st_size > 5_000_000:
                raise ValueError("The count file is too large.")
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            _, entries = preview_stocktake(self.db, payload)
        except (ValueError, OSError, sqlite3.Error) as error:
            messagebox.showerror("Cannot read counts", error_text(error), parent=self.page)
            return
        window = Toplevel(self.page)
        set_title(window, "Approve phone counts")
        window.transient(self.page.winfo_toplevel())
        panel = ttk.Frame(window, padding=15, style="Desk.TFrame")
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ui_label(panel, text="Review differences before adjusting stock",
                  style="Section.Desk.TLabel").grid(row=0, sticky="w", pady=(0, 8))
        tree = self.cashier.table(panel, 1, (
            ("sku", "SKU", 105, "w"), ("name", "Item", 160, "w"), ("before", "Expected", 75, "e"),
            ("count", "Counted", 75, "e"), ("delta", "Change", 70, "e"),
        ), height=7)
        for sku, (name, before, counted) in entries.items():
            tree.insert("", "end", values=(sku, name, number(before), number(counted), number(f"{counted-before:+}")))

        def approve():
            if not messagebox.askyesno("Apply counts?", "Update stock using these counted quantities?",
                                       parent=window):
                return
            try:
                quantity = apply_stocktake(self.db, payload)
            except (ValueError, sqlite3.Error) as error:
                messagebox.showerror("Counts not applied", error_text(error), parent=window)
                return
            window.destroy()
            self.cashier.status.set(tr("Applied counts for {count} SKU(s)", count=number(quantity)))
            self.cashier.refresh()

        ui_button(panel, text="Approve counts", style="Cash.TButton", command=approve).grid(
            row=2, sticky="e", pady=(8, 0))
        window.bind("<Escape>", lambda _: window.destroy())
        window.grab_set()
