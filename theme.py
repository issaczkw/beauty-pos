"""Shared desktop colors and type styles."""

from tkinter import ttk

PAPER = "#f5f3ee"
SURFACE = "#fffefa"
INK = "#292323"
MUTED = "#6e6662"
LINE = "#ded8d0"
PLUM = "#472e38"
TINT = "#eee4e7"


def apply_theme(root):
    root.configure(background=PAPER)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=("Helvetica", 12), background=PAPER, foreground=INK)
    style.configure("Desk.TFrame", background=PAPER)
    style.configure("Desk.TLabel", background=PAPER, foreground=INK)
    style.configure("Muted.Desk.TLabel", foreground=MUTED)
    style.configure("Title.Desk.TLabel", font=("Georgia", 30))
    style.configure("Section.Desk.TLabel", font=("Helvetica", 14, "bold"))
    style.configure("Mast.TFrame", background=PLUM)
    style.configure("Brand.TLabel", background=PLUM, foreground=SURFACE, font=("Georgia", 26))
    style.configure("Mast.TLabel", background=PLUM, foreground="#e9dce1", font=("Helvetica", 12))
    style.configure("Mast.TButton", background=PLUM, foreground=SURFACE, bordercolor="#a08791",
                    lightcolor=PLUM, darkcolor=PLUM, padding=(14, 7))
    style.map("Mast.TButton", background=[("active", "#5b3c48")])
    style.configure("Card.TFrame", background=SURFACE, bordercolor=LINE, borderwidth=1, relief="solid")
    style.configure("Card.TLabel", background=SURFACE, foreground=INK)
    style.configure("Muted.Card.TLabel", foreground=MUTED)
    style.configure("CardTitle.TLabel", background=SURFACE, foreground=INK, font=("Georgia", 23))
    style.configure("CardTotal.TLabel", background=SURFACE, foreground=PLUM, font=("Georgia", 27))
    style.configure("TButton", background=SURFACE, bordercolor=LINE, lightcolor=SURFACE,
                    darkcolor=SURFACE, padding=(11, 6), relief="flat")
    style.map("TButton", background=[("disabled", PAPER), ("active", TINT)],
              foreground=[("disabled", MUTED)], bordercolor=[("focus", PLUM)])
    style.configure("Cash.TButton", background=PLUM, foreground=SURFACE, bordercolor=PLUM,
                    lightcolor=PLUM, darkcolor=PLUM, padding=(16, 11), font=("Helvetica", 13, "bold"))
    style.map("Cash.TButton", background=[("disabled", TINT), ("active", "#5b3c48")],
              foreground=[("disabled", MUTED)])
    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(widget, padding=(8, 6), fieldbackground=SURFACE, bordercolor=LINE,
                        lightcolor=SURFACE, darkcolor=SURFACE, selectbackground=PLUM,
                        selectforeground=SURFACE)
        style.map(widget, fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", PLUM)])
    style.configure("TNotebook", background=PAPER, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", padding=(17, 8), background=PAPER, foreground=MUTED,
                    bordercolor=PAPER, lightcolor=PAPER, darkcolor=PAPER)
    style.map("TNotebook.Tab", background=[("selected", SURFACE), ("active", TINT)],
              foreground=[("selected", PLUM)], bordercolor=[("selected", LINE)])
    style.configure("Treeview", rowheight=33, background=SURFACE, fieldbackground=SURFACE,
                    foreground=INK, bordercolor=LINE, lightcolor=SURFACE, darkcolor=SURFACE)
    style.map("Treeview", background=[("selected", TINT)], foreground=[("selected", PLUM)])
    style.configure("Treeview.Heading", background="#eeeae4", foreground=MUTED, relief="flat",
                    font=("Helvetica", 11, "bold"), padding=(7, 8))
    style.map("Treeview.Heading", background=[("active", "#eeeae4")])
    style.configure("Vertical.TScrollbar", background="#ded6d0", troughcolor=PAPER,
                    bordercolor=PAPER, arrowcolor=MUTED, lightcolor=PAPER, darkcolor=PAPER)
    style.configure("TSeparator", background=LINE)
