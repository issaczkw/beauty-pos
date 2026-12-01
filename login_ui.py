"""Desktop POS sign-in and session switching."""

import sqlite3
from tkinter import StringVar, Toplevel, ttk
from i18n import (
    error_text, messagebox, read_language, set_language, set_title, simpledialog, tr, translate_tree,
    ui_button, ui_label, write_language,
)

from accounts import authenticate, change_password, initialize_accounts
from beauty import SHOP_NAME
from theme import apply_theme


class AccessDesk:
    def __init__(self, root, database, open_register):
        self.root = root
        self.database = database
        self.open_register = open_register
        self.issued = initialize_accounts(database)
        self.frame = None
        self.show_login()

    def show_login(self):
        if self.frame is not None:
            self.frame.destroy()
        self.root.unbind("<Command-f>")
        self.root.unbind("<Control-f>")
        apply_theme(self.root)
        set_language(read_language(self.database))

        def title():
            self.root.title(f"{SHOP_NAME} · {tr('Beauty POS')} — {tr('Sign in')}")

        title()
        self.root.minsize(435, 440)
        width, height = 500, 470
        x = max(0, (self.root.winfo_screenwidth() - width) // 2)
        y = max(30, (self.root.winfo_screenheight() - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

        self.frame = ttk.Frame(self.root, style="Desk.TFrame")
        self.frame.pack(fill="both", expand=True)
        mast = ttk.Frame(self.frame, padding=(23, 12), style="Mast.TFrame")
        mast.pack(fill="x")
        ui_label(mast, text=SHOP_NAME, style="Brand.TLabel").pack(side="left")
        ui_label(mast, text="Beauty POS", style="Mast.TLabel").pack(side="left", padx=(12, 0))

        def change_language():
            enabled = not read_language(self.database)
            write_language(self.database, enabled)
            switch.english_label = "English" if enabled else "မြန်မာ"
            translate_tree(self.root)
            title()
            status.set("")

        switch = ui_button(mast, text="English" if read_language(self.database) else "မြန်မာ",
                           style="Mast.TButton", command=change_language)
        switch.pack(side="right")
        card = ttk.Frame(self.frame, padding=20, style="Card.TFrame")
        card.pack(fill="x", padx=28, pady=(22, 12))
        ui_label(card, text="Sign in", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 12))
        login_id = StringVar()
        password = StringVar()
        status = StringVar()
        ui_label(card, text="User ID", style="Card.TLabel").pack(anchor="w")
        id_entry = ttk.Entry(card, textvariable=login_id)
        id_entry.pack(fill="x", pady=(4, 10))
        ui_label(card, text="Password", style="Card.TLabel").pack(anchor="w")
        password_entry = ttk.Entry(card, textvariable=password, show="•")
        password_entry.pack(fill="x", pady=(4, 10))

        def sign_in(_event=None):
            candidate = password.get()
            if not login_id.get().strip() or not candidate or len(candidate) > 256:
                status.set(tr("Enter your user ID and password."))
                return
            try:
                account = authenticate(self.database, login_id.get(), candidate)
            except (ValueError, sqlite3.Error) as error:
                status.set(f"{tr('Sign-in unavailable')} · {error_text(error)}")
                return
            password.set("")
            if account is None:
                status.set(tr("User ID or password is incorrect."))
                password_entry.focus_set()
                return
            self.issued.clear()
            self.frame.destroy()
            self.frame = ttk.Frame(self.root, style="Desk.TFrame")
            self.frame.pack(fill="both", expand=True)
            self.open_register(self.root, self.database, account,
                               sign_out=self.show_login, host=self.frame)

        ui_button(card, text="Sign in", style="Cash.TButton", command=sign_in).pack(fill="x")
        ui_label(card, textvariable=status, style="Muted.Card.TLabel", wraplength=375).pack(
            anchor="w", pady=(8, 0)
        )
        for entry in (id_entry, password_entry):
            entry.bind("<Return>", sign_in)
        if self.issued:
            ui_button(self.frame, text="Show first-run credentials", command=self.show_credentials).pack()
            self.frame.after_idle(self.show_credentials)
        id_entry.focus_set()

    def show_credentials(self):
        window = Toplevel(self.frame)
        set_title(window, "First-run accounts")
        window.transient(self.root)
        card = ttk.Frame(window, padding=20, style="Desk.TFrame")
        card.pack(fill="both", expand=True)
        ui_label(card, text="First-run accounts", style="Section.Desk.TLabel").pack(anchor="w")
        ui_label(card, text="Save these passwords before signing in.",
                  style="Muted.Desk.TLabel").pack(anchor="w", pady=(5, 10))
        credentials = []
        for user_id, password in self.issued.items():
            ui_label(card, text=f"{tr(user_id.title())} · {tr('User ID')} {user_id}", style="Desk.TLabel").pack(anchor="w")
            field = ttk.Entry(card, width=34)
            field.insert(0, password)
            field.state(["readonly"])
            field.pack(fill="x", pady=(4, 10))
            credentials.append(f"{user_id}: {password}")

        def copy():
            window.clipboard_clear()
            window.clipboard_append("\n".join(credentials))

        actions = ttk.Frame(card, style="Desk.TFrame")
        actions.pack(fill="x", pady=(4, 0))
        ui_button(actions, text="Copy credentials", command=copy).pack(side="left")
        ui_button(actions, text="Done", style="Cash.TButton", command=window.destroy).pack(side="right")
        window.grab_set()


def prompt_password_change(parent, database, account):
    current = simpledialog.askstring("Change password", "Current password", show="•", parent=parent)
    if current is None:
        return
    new = simpledialog.askstring("Change password", "New password (at least 12 characters)",
                                 show="•", parent=parent)
    if new is None:
        return
    repeat = simpledialog.askstring("Change password", "Repeat the new password", show="•", parent=parent)
    if repeat is None:
        return
    if new != repeat:
        messagebox.showerror("Password unchanged", "The new passwords do not match.", parent=parent)
        return
    try:
        change_password(database, account, current, new)
    except (ValueError, sqlite3.Error) as error:
        messagebox.showerror("Password unchanged", error_text(error), parent=parent)
        return
    messagebox.showinfo("Password changed", "Use the new password at your next sign-in.", parent=parent)
