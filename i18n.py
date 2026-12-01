"""Desktop localization. Database values and choice keys stay canonical."""

from datetime import date
import re
import tkinter as tk
from tkinter import filedialog as native_files, messagebox as native_messages, simpledialog as native_prompts, ttk

from myanmar_text import MY

_current = False
_digits = str.maketrans("0123456789", "၀၁၂၃၄၅၆၇၈၉")
_weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_months = ("January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December")


def set_language(enabled):
    global _current
    _current = enabled


def is_burmese():
    return _current


def read_language(db):
    row = db.execute("SELECT value FROM store_settings WHERE key='checkout_language'").fetchone()
    return bool(row and row[0] == "my")


def write_language(db, enabled):
    with db:
        db.execute("""
            INSERT INTO store_settings VALUES ('checkout_language',?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, ("my" if enabled else "en",))
    set_language(enabled)


def tr(text, *, burmese=None, **values):
    enabled = _current if burmese is None else burmese
    result = MY.get(text, text) if enabled else text
    return result.format(**values) if values else result


def number(value):
    text = str(value)
    return text.translate(_digits) if _current else text


def money(amount):
    return f"{amount:,} {tr('MMK')}"


def date_words(day: date, *, include_day=True):
    if not _current:
        return day.strftime("%a, %d %b %Y" if include_day else "%B %Y")
    month = tr(_months[day.month - 1])
    year = number(day.year)
    if not include_day:
        return f"{month} {year}"
    return f"{tr(_weekdays[day.weekday()])}၊ {number(day.day)} {month} {year}"


def stock_reason(reason):
    direct = tr(reason)
    if not _current or direct != reason:
        return direct
    for prefix, translation in (("Delivery ·", "ပစ္စည်းဝင် ·"), ("Sealed return ·", "အထုပ်မဖွင့်ရသေးသည့် ပြန်လက်ခံမှု ·")):
        if reason.startswith(prefix):
            suffix = reason[len(prefix):].replace(" · batch ", " · " + tr("batch") + " ")
            return translation + suffix
    if reason.startswith("Batch ") and " write-off ·" in reason:
        return "အသုတ် " + reason[len("Batch "):].replace(" write-off ·", " စာရင်းမှပယ်မှု ·", 1)
    return reason


def error_text(error):
    message = str(error)
    if not _current:
        return message
    if message in MY:
        return tr(message)
    if message.startswith("invalid literal for int()"):
        return tr("Enter a whole number.")
    if message.startswith("Invalid isoformat string"):
        return tr("Enter a date in YYYY-MM-DD format.")
    if "UNIQUE constraint failed" in message:
        return tr("This code or record already exists.")
    if "locked" in message:
        return tr("The database is busy. Try again.")
    for pattern, template in (
        (r"(.+) has insufficient unexpired stock\.", "{sku} has insufficient unexpired stock."),
        (r"(.+) has batch-tracked units\. Use Write off batch for those units\.",
         "{sku} has batch-tracked units. Use Write off batch for those units."),
        (r"Insufficient stock for (.+)\. Update the cart and try again\.",
         "Insufficient stock for {sku}. Update the cart and try again."),
        (r"Stock changed for (.+) after export\. Export a fresh catalog and recount it\.",
         "Stock changed for {sku} after export. Export a fresh catalog and recount it."),
    ):
        match = re.fullmatch(pattern, message)
        if match:
            return tr(template, sku=match.group(1))
    return tr("The operation could not be completed. Check the input and try again.")


def ui_label(parent, *, text=None, **options):
    widget = ttk.Label(parent, **options) if text is None else ttk.Label(parent, text=tr(text), **options)
    if text is not None:
        widget.english_label = text
    return widget


def ui_button(parent, *, text, label_values=None, **options):
    values = label_values or {}
    widget = ttk.Button(parent, text=tr(text, **values), **options)
    widget.english_label = text
    widget.locale_values = values
    return widget


def set_title(window, text):
    window.english_title = text
    window.title(tr(text))


def add_tab(notebook, page, *, text):
    if not hasattr(notebook, "english_tabs"):
        notebook.english_tabs = {}
    notebook.english_tabs[str(page)] = text
    notebook.add(page, text=tr(text))


def table_heading(table, key, *, text, **options):
    if not hasattr(table, "english_headings"):
        table.english_headings = {}
    table.english_headings[key] = text
    table.heading(key, text=tr(text), **options)


class Choice(ttk.Combobox):
    """Display translated choices while handlers receive the original values."""

    def __init__(self, parent, *, textvariable=None, values=(), translate_value=tr, **options):
        self.key = textvariable if textvariable is not None else tk.StringVar(master=parent)
        self.display = tk.StringVar(master=parent)
        self._updating = False
        self.source_values = tuple(values)
        self.translate_value = translate_value
        self._keys = {}
        self.model_trace = self.key.trace_add("write", self._from_key)
        self.display_trace = self.display.trace_add("write", self._from_display)
        super().__init__(parent, textvariable=self.display, **options)
        self.translate()
        self.bind("<Destroy>", self._detach, add=True)

    def translate(self):
        pairs = [(self.translate_value(value), value) for value in self.source_values]
        self._keys = dict(pairs)
        self.configure(values=[display for display, _ in pairs])
        self._from_key()

    def set_choices(self, values):
        self.source_values = tuple(values)
        self.translate()

    def _from_key(self, *_):
        if not self._updating:
            self._updating = True
            try:
                self.display.set(self.translate_value(self.key.get()))
            finally:
                self._updating = False

    def _from_display(self, *_):
        if not self._updating:
            self._updating = True
            try:
                value = self.display.get()
                self.key.set(self._keys.get(value, value))
            finally:
                self._updating = False

    def _detach(self, event):
        if event.widget is self:
            self.key.trace_remove("write", self.model_trace)
            self.display.trace_remove("write", self.display_trace)

    def get(self):
        return self.key.get()


def translate_tree(widget):
    if hasattr(widget, "english_label"):
        widget.configure(text=tr(widget.english_label, **getattr(widget, "locale_values", {})))
    if hasattr(widget, "english_title"):
        widget.title(tr(widget.english_title))
    if hasattr(widget, "english_tabs"):
        for page, text in widget.english_tabs.items():
            widget.tab(page, text=tr(text))
    if hasattr(widget, "english_headings"):
        for key, text in widget.english_headings.items():
            widget.heading(key, text=tr(text))
    if isinstance(widget, Choice):
        widget.translate()
    if hasattr(widget, "refresh_locale"):
        widget.refresh_locale()
    for child in widget.winfo_children():
        translate_tree(child)


def _dialog(title, message, parent, actions, *, field=None, default=None):
    parent = parent or tk._default_root
    old_grab = parent.grab_current()
    window = tk.Toplevel(parent)
    window.title(tr(title))
    window.transient(parent.winfo_toplevel())
    frame = ttk.Frame(window, padding=18, style="Desk.TFrame")
    frame.pack(fill="both", expand=True)
    ui_label(frame, text=tr(message), style="Desk.TLabel", wraplength=415).pack(anchor="w")
    entry = None
    if field is not None:
        entry = ttk.Entry(frame, width=39, show=field.get("show") or "")
        entry.pack(fill="x", pady=(10, 0))
    problem = tk.StringVar(master=window)
    ui_label(frame, textvariable=problem, style="Muted.Desk.TLabel").pack(anchor="w")
    row = ttk.Frame(frame, style="Desk.TFrame")
    row.pack(fill="x", pady=(8, 0))
    result = None

    def finish(value):
        nonlocal result
        if value is True and entry is not None:
            value = entry.get()
            if field.get("integer"):
                try:
                    value = int(value)
                except ValueError:
                    problem.set(tr("Enter a whole number."))
                    return
        result = value
        window.destroy()

    focus = entry
    for caption, value in actions:
        control = ui_button(row, text=caption, command=lambda answer=value: finish(answer))
        control.pack(side="right", padx=(6, 0))
        if focus is None and (default is None or caption == default):
            focus = control
    window.bind("<Escape>", lambda _: finish(None))
    if entry is not None:
        window.bind("<Return>", lambda _: finish(True))
    window.protocol("WM_DELETE_WINDOW", lambda: finish(None))
    window.wait_visibility()
    window.grab_set()
    if focus is not None:
        focus.focus_set()
    window.wait_window()
    if old_grab is not None and old_grab.winfo_exists():
        old_grab.grab_set()
    return result


class MessageBox:
    NO = native_messages.NO

    def askyesno(self, title, message, *, parent=None, default=None):
        if not _current:
            return native_messages.askyesno(title, message, parent=parent, default=default)
        return bool(_dialog(title, message, parent, (("Yes", True), ("No", False)),
                            default="No" if default == self.NO else None))

    def showerror(self, title, message, *, parent=None):
        if not _current:
            return native_messages.showerror(title, message, parent=parent)
        return _dialog(title, message, parent, (("OK", True),))

    def showinfo(self, title, message, *, parent=None):
        if not _current:
            return native_messages.showinfo(title, message, parent=parent)
        return _dialog(title, message, parent, (("OK", True),))


class SimpleDialog:
    def askstring(self, title, prompt, *, parent=None, show=None):
        if not _current:
            options = {"show": show} if show else {}
            return native_prompts.askstring(title, prompt, parent=parent, **options)
        return _dialog(title, prompt, parent, (("OK", True), ("Cancel", None)), field={"show": show})

    def askinteger(self, title, prompt, *, parent=None):
        if not _current:
            return native_prompts.askinteger(title, prompt, parent=parent)
        return _dialog(title, prompt, parent, (("OK", True), ("Cancel", None)), field={"integer": True})


def pick_file(*, save=False, title, **options):
    if "filetypes" in options:
        options["filetypes"] = [(tr(name), ext) for name, ext in options["filetypes"]]
    chooser = native_files.asksaveasfilename if save else native_files.askopenfilename
    return chooser(title=tr(title), **options)


messagebox = MessageBox()
simpledialog = SimpleDialog()
