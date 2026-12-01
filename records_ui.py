"""Myanmar-day sales history and a calendar picker."""

import calendar
from datetime import date, datetime, timedelta
import sqlite3
from tkinter import StringVar, Toplevel, ttk
from i18n import number as day_number
from i18n import tr, ui_button, ui_label, date_words, error_text, money, number, set_title

from orders import SHOP_TIME, UTC, sales_on_day


class RecordsDesk:
    def __init__(self, cashier, page):
        self.cashier = cashier
        self.page = page
        self.day = datetime.now(SHOP_TIME).date()
        self.input = StringVar(value=self.day.isoformat())
        self.state = StringVar()
        self.count = StringVar()
        self.gross = StringVar()
        self.pending = StringVar()

        page.columnconfigure(0, weight=1)
        page.rowconfigure(4, weight=1)
        ui_label(page, text="Sales records", style="Title.Desk.TLabel").grid(
            row=0, sticky="w", pady=(0, 10)
        )
        bar = ttk.Frame(page, style="Desk.TFrame")
        bar.grid(row=1, sticky="ew", pady=(0, 12))
        ui_label(bar, text="Sale date", style="Desk.TLabel").pack(side="left", padx=(0, 8))
        entry = ttk.Entry(bar, textvariable=self.input, width=13)
        entry.pack(side="left")
        entry.bind("<Return>", lambda _: self.apply_date())
        for caption, command in (
            ("View date", self.apply_date),
            ("Calendar", self.open_calendar),
            ("Previous day", lambda: self.move_day(-1)),
            ("Next day", lambda: self.move_day(1)),
            ("Today", lambda: self.set_day(datetime.now(SHOP_TIME).date())),
        ):
            ui_button(bar, text=caption, command=command).pack(side="left", padx=(6, 0))

        cards = ttk.Frame(page, style="Desk.TFrame")
        cards.grid(row=2, sticky="ew", pady=(0, 12))
        for column, (caption, value) in enumerate((
            ("Entries", self.count), ("Net sales", self.gross), ("Pending QR", self.pending)
        )):
            cards.columnconfigure(column, weight=1, uniform="daily_sales")
            card = ttk.Frame(cards, padding=(13, 8), style="Card.TFrame")
            card.grid(row=0, column=column, sticky="ew", padx=(0, 9 if column < 2 else 0))
            ui_label(card, text=caption, style="Muted.Card.TLabel").pack(anchor="w")
            ui_label(card, textvariable=value, style="CardTotal.TLabel").pack(anchor="w")

        details = ttk.Frame(page, style="Desk.TFrame")
        details.grid(row=3, sticky="ew", pady=(0, 6))
        ui_label(details, textvariable=self.state, style="Muted.Desk.TLabel").pack(side="left")
        self.receipt_button = ui_button(details, text="View receipt", command=self.view_receipt)
        self.receipt_button.pack(side="right")
        self.receipt_button.state(["disabled"])
        self.table = cashier.table(page, 4, (
            ("time", "Time", 84, "w"), ("id", "Sale ID", 136, "w"),
            ("customer", "Customer", 140, "w"), ("method", "Payment", 100, "w"),
            ("status", "Status", 95, "w"), ("reference", "Reference / reason", 140, "w"),
            ("total", "Total (MMK)", 115, "e"),
        ), height=7)
        self.table.tag_configure("pending", foreground="#875322")
        self.table.bind("<<TreeviewSelect>>", lambda _: self.update_receipt_button())
        self.table.bind("<Return>", lambda _: self.view_receipt())
        self.table.bind("<Double-1>", self.open_row)

    def apply_date(self):
        value = self.input.get().strip()
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError
        except ValueError:
            self.state.set(tr("Enter a date in YYYY-MM-DD format."))
            return
        self.set_day(parsed)

    def move_day(self, offset):
        try:
            self.set_day(self.day + timedelta(days=offset))
        except OverflowError:
            self.state.set(tr("That date is outside the supported range."))

    def set_day(self, day):
        if self.refresh(day):
            self.day = day
            self.input.set(day.isoformat())

    def refresh(self, day=None):
        requested = day or self.day
        try:
            rows = sales_on_day(self.cashier.database, requested)
        except (sqlite3.Error, OverflowError) as error:
            self.state.set(f"{tr('Could not load sales')} · {requested.isoformat()} · {error_text(error)}")
            return False
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        total, pending = 0, 0
        for index, (order_id, created, method, verified, amount, customer, reference) in enumerate(rows):
            local_time = datetime.fromisoformat(created).replace(tzinfo=UTC).astimezone(SHOP_TIME)
            tags = tuple(tag for tag, active in (("stripe", index % 2), ("pending", not verified)) if active)
            self.table.insert("", "end", iid=order_id, tags=tags, values=(
                local_time.strftime("%H:%M:%S"), order_id[:12], customer or "—",
                tr(method), tr("Refund" if order_id.startswith("RETURN-") else ("Confirmed" if verified else "Pending")),
                reference or "—", f"{amount:,}",
            ))
            total += amount
            if not verified:
                pending += amount
        if selected and self.table.exists(selected[0]):
            self.table.selection_set(selected[0])
        self.count.set(number(len(rows)))
        self.gross.set(money(total))
        self.pending.set(money(pending))
        label = f"{date_words(requested)} · {tr('Myanmar time')}"
        self.state.set(label if rows else f"{label} · {tr('No sales')}")
        self.update_receipt_button()
        return True

    def update_receipt_button(self):
        self.receipt_button.state(["!disabled"] if self.table.selection() else ["disabled"])

    def view_receipt(self):
        selected = self.table.selection()
        if selected:
            self.cashier.show_receipt(selected[0])

    def open_row(self, event):
        order_id = self.table.identify_row(event.y)
        if order_id:
            self.cashier.show_receipt(order_id)

    def open_calendar(self):
        window = Toplevel(self.page)
        set_title(window, "Choose sale date")
        window.transient(self.page.winfo_toplevel())
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=14, style="Desk.TFrame")
        frame.pack(fill="both", expand=True)
        grid = ttk.Frame(frame, style="Desk.TFrame")
        grid.grid(row=1, column=0, columnspan=3, pady=(8, 0))
        month = self.day.replace(day=1)
        label = StringVar()
        ui_label(frame, textvariable=label, style="Section.Desk.TLabel").grid(row=0, column=1)

        def choose(day):
            window.destroy()
            self.set_day(day)

        def draw():
            for child in grid.winfo_children():
                child.destroy()
            label.set(date_words(month, include_day=False))
            for column, weekday in enumerate(calendar.day_abbr):
                ui_label(grid, text=weekday, style="Muted.Desk.TLabel", anchor="center").grid(
                    row=0, column=column, sticky="ew", pady=(0, 4)
                )
            for row, week in enumerate(calendar.monthcalendar(month.year, month.month), start=1):
                for column, number in enumerate(week):
                    if not number:
                        continue
                    chosen = month.replace(day=number)
                    style = "Cash.TButton" if chosen == self.day else "TButton"
                    ui_button(grid, text=day_number(number), width=3, style=style,
                               command=lambda value=chosen: choose(value)).grid(
                        row=row, column=column, padx=2, pady=2, sticky="ew"
                    )

        def move(offset):
            nonlocal month
            year, index = divmod(month.year * 12 + month.month - 1 + offset, 12)
            if 1 <= year <= 9999:
                month = date(year, index + 1, 1)
                draw()

        ui_button(frame, text="‹", width=3, command=lambda: move(-1)).grid(row=0, column=0, sticky="w")
        ui_button(frame, text="›", width=3, command=lambda: move(1)).grid(row=0, column=2, sticky="e")
        window.bind("<Escape>", lambda _: window.destroy())
        draw()
        window.grab_set()
