"""Dark theme and small reusable widgets."""
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageOps, ImageTk

BG = "#0b0f18"
SIDEBAR = "#0f172a"
CARD = "#141d30"
FIELD = "#0b1222"
BORDER = "#26324a"
HOVER = "#1e293b"
TEXT = "#f8fafc"
MUTED = "#94a3b8"
BLUE = "#0ea5e9"
GREEN = "#22c55e"
YELLOW = "#f59e0b"
RED = "#ef4444"

STATUS_COLORS = {"Present": GREEN, "Late": YELLOW, "Absent": RED}
FONT = "Segoe UI"

_scale = 1.0


def px(n):
    """Pixels at 100% display scaling -> pixels on this screen."""
    return int(round(n * _scale))


def setup_theme(root):
    global _scale
    _scale = max(1.0, root.winfo_fpixels("1i") / 96)
    root.configure(bg=BG)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=FONT, size=10)

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD, borderwidth=0,
                rowheight=px(32), font=(FONT, 10))
    s.map("Treeview", background=[("selected", "#1d4ed8")], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=HOVER, foreground=MUTED, relief="flat",
                font=(FONT, 9, "bold"), padding=px(6))
    s.map("Treeview.Heading", background=[("active", HOVER)])
    s.configure("Vertical.TScrollbar", background="#334155", troughcolor=BG, bordercolor=BG,
                lightcolor="#334155", darkcolor="#334155", arrowcolor=MUTED)
    s.map("Vertical.TScrollbar", background=[("active", "#475569"), ("disabled", BG)])
    s.configure("TCombobox", fieldbackground=FIELD, background=HOVER, foreground=TEXT,
                arrowcolor=MUTED, bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                padding=px(5))
    s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
          selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", BLUE)


def label(parent, text="", size=10, bold=False, color=TEXT, **kw):
    kw.setdefault("bg", parent["bg"])
    kw.setdefault("anchor", "w")
    return tk.Label(parent, text=text, fg=color,
                    font=(FONT, size, "bold" if bold else "normal"), **kw)


def card(parent, title=None, pad=18):
    """Bordered panel. Put content in it with pack()."""
    f = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1,
                 padx=px(pad), pady=px(pad))
    if title:
        label(f, title, 13, bold=True).pack(fill="x", pady=(0, px(12)))
    return f


_BUTTONS = {  # kind: (background, text, hover)
    "primary": (BLUE, "#04121c", "#38bdf8"),
    "danger": ("#dc2626", "#ffffff", RED),
    "plain": (HOVER, TEXT, "#334155"),
}


def button(parent, text, command, kind="plain", big=False):
    bg, fg, hover = _BUTTONS[kind]
    b = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=hover,
                  activeforeground=fg, disabledforeground="#64748b", relief="flat", bd=0,
                  cursor="hand2", font=(FONT, 11 if big else 10, "bold"),
                  padx=px(20 if big else 13), pady=px(9 if big else 5))
    b.bind("<Enter>", lambda e: b["state"] == "normal" and b.configure(bg=hover))
    b.bind("<Leave>", lambda e: b.configure(bg=bg))
    return b


def entry(parent, value="", show="", width=20):
    e = tk.Entry(parent, bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat", show=show,
                 width=width, font=(FONT, 11), highlightthickness=1,
                 highlightbackground=BORDER, highlightcolor=BLUE)
    e.insert(0, value)
    return e


class Field:
    """Label + entry + error line."""

    def __init__(self, parent, text, value="", show=""):
        label(parent, text, 10, color=MUTED).pack(fill="x")
        self.entry = entry(parent, value, show)
        self.entry.pack(fill="x", ipady=px(6), pady=(px(4), 0))
        self._error = label(parent, "", 9, color=RED, justify="left", wraplength=px(380))
        self._error.pack(fill="x", pady=(0, px(6)))

    def get(self):
        return self.entry.get()

    def error(self, text=""):
        self._error.configure(text=text)


def table(parent, columns, height=10, on_open=None):
    """columns: [(title, width)]. Returns a Treeview; rows are added with add_row()."""
    box = tk.Frame(parent, bg=CARD)
    box.pack(fill="both", expand=True)
    ids = [c[0] for c in columns]
    tree = ttk.Treeview(box, columns=ids, show="headings", height=height, selectmode="browse")
    for title, width in columns:
        tree.heading(title, text=title, anchor="w")
        tree.column(title, width=px(width), anchor="w")
    for status, color in STATUS_COLORS.items():
        tree.tag_configure(status, foreground=color)
    bar = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    tree.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    if on_open:
        def opened(_):
            sel = tree.selection()
            if sel and "pk:" in "".join(tree.item(sel[0], "tags")):
                tag = next(t for t in tree.item(sel[0], "tags") if t.startswith("pk:"))
                on_open(int(tag[3:]))
        tree.bind("<Double-1>", opened)
        tree.bind("<Return>", opened)
    return tree


def add_row(tree, values, status, pk):
    tree.insert("", "end", values=values, tags=(status, f"pk:{pk}"))


class ScrollFrame(tk.Frame):
    """Vertically scrolling area; put content in .body. The app routes the mouse wheel here."""

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=(0, 0, e.width, e.height)))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))

    def wheel(self, units):
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(units, "units")


def photo(path, size, circle=False):
    """Cropped-to-fill PhotoImage, or a grey placeholder if the file is missing."""
    try:
        with Image.open(path) as im:
            im.draft("RGB", (size[0] * 2, size[1] * 2))  # fast decode of large JPEGs
            im = ImageOps.exif_transpose(im).convert("RGB")
            im = ImageOps.fit(im, size, Image.LANCZOS)
    except (OSError, ValueError):
        im = Image.new("RGB", size, HOVER)
    if circle:
        big = Image.new("L", (size[0] * 3, size[1] * 3), 0)
        ImageDraw.Draw(big).ellipse((0, 0, big.width - 1, big.height - 1), fill=255)
        out = Image.new("RGB", size, CARD)
        out.paste(im, mask=big.resize(size, Image.LANCZOS))
        im = out
    return ImageTk.PhotoImage(im)
