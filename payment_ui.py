"""Review a sale and capture payment details."""

from tkinter import StringVar, Toplevel, ttk

from orders import SaleDetails
from i18n import tr


def review_payment(parent, method, subtotal, *, burmese=None):
    def text(value):
        return tr(value, burmese=burmese)

    window = Toplevel(parent)
    window.title(text("Review sale"))
    window.transient(parent)
    window.resizable(False, False)
    frame = ttk.Frame(window, padding=26, style="Desk.TFrame")
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    ttk.Label(frame, text=text("Review sale"), style="Title.Desk.TLabel").grid(
        row=0, columnspan=2, sticky="w"
    )
    ttk.Label(frame, text=f"{text(method)}  ·  {text('Subtotal')} {subtotal:,} {text('MMK')}",
              style="Desk.TLabel").grid(row=1, columnspan=2, sticky="w", pady=(3, 17))
    discount, tendered, customer, reference, feedback = (
        StringVar(value=value) for value in ("", "", "", "", "")
    )
    fields = [("Discount (MMK)", discount), ("Customer name (optional)", customer)]
    if method == "Cash":
        fields.append(("Cash received (MMK)", tendered))
    else:
        fields.append(("Payment reference (optional)", reference))
    entries = []
    for row, (caption, value) in enumerate(fields, start=2):
        ttk.Label(frame, text=text(caption), style="Desk.TLabel").grid(row=row, column=0, sticky="w", pady=6)
        entry = ttk.Entry(frame, textvariable=value, width=23)
        entry.grid(row=row, column=1, sticky="ew", padx=(16, 0))
        entries.append(entry)

    summary = ttk.Frame(frame, padding=(12, 9), style="Card.TFrame")
    summary.grid(row=5, columnspan=2, sticky="ew", pady=(16, 13))
    ttk.Label(summary, textvariable=feedback, style="Card.TLabel", wraplength=410).pack(anchor="w")
    result = None

    def values():
        try:
            reduction = int(discount.get() or "0")
            cash = int(tendered.get()) if tendered.get() else None
        except ValueError as error:
            raise ValueError("Enter whole MMK amounts.") from error
        due = subtotal - reduction
        if reduction < 0 or (reduction and due <= 0):
            raise ValueError("Enter a discount smaller than the subtotal.")
        if cash is not None and cash < due:
            raise ValueError("Cash received is below the amount due.")
        return SaleDetails(reduction, cash, customer.get().strip(), reference.get().strip()), due

    def preview(*_):
        try:
            details, due = values()
        except ValueError as error:
            feedback.set(text(str(error)))
            save_button.state(["disabled"])
            return
        if method != "Cash":
            suffix = "  ·  " + text("Verification pending")
        elif details.tendered is not None:
            suffix = f"  ·  {text('Change')} {details.tendered - due:,} {text('MMK')}"
        else:
            suffix = "  ·  " + text("Exact cash assumed")
        feedback.set(f"{text('Due')} {due:,} {text('MMK')}{suffix}")
        save_button.state(["!disabled"])

    def save(_event=None):
        nonlocal result
        try:
            result, due = values()
        except ValueError:
            return
        if method == "Cash" and result.tendered is None:
            result = SaleDetails(result.discount, due, result.customer, result.reference)
        window.destroy()

    ttk.Button(frame, text=text("Cancel"), command=window.destroy).grid(row=6, column=0, sticky="w")
    save_button = ttk.Button(frame, text=text("Save sale"), style="Cash.TButton", command=save)
    save_button.grid(row=6, column=1, sticky="e")
    for field in (discount, tendered):
        field.trace_add("write", preview)
    preview()
    window.bind("<Return>", save)
    window.bind("<Escape>", lambda _: window.destroy())
    entries[0].focus_set()
    window.grab_set()
    window.wait_window()
    return result
