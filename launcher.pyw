"""GV Optimizer — Launcher con ventana.
Elige cualquier proceso en ejecución o cualquier .exe para lanzarlo, y monitoréalo."""
import ctypes
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

import psutil

FROZEN = getattr(sys, "frozen", False)  # empaquetado como .exe con PyInstaller
ROOT = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from gvopt import advisor, i18n  # noqa: E402
from gvopt.i18n import t  # noqa: E402
from gvopt.hardware import primary_refresh  # noqa: E402
from gvopt.live import live_payload  # noqa: E402
from gvopt.presentmon import find_presentmon  # noqa: E402
from gvopt.runner import Monitor  # noqa: E402

try:
    from gvopt.pdh import GpuCounters
except Exception:
    GpuCounters = None

SESSIONS = os.path.join(ROOT, "sessions")
# Tema "terminal hacker": negro + verde neón + azul/cian eléctrico
BG, PANEL, FG, MUT, ACC = "#0a0e14", "#0f1620", "#c8ffe9", "#4fa3c7", "#00e5ff"
GREEN, CYAN, BLUE, LINE, BTN = "#00ff9c", "#00e5ff", "#00b4ff", "#13324a", "#0d1b26"
MONO = "Consolas"  # se cambia a Cascadia Mono si está instalada (ver App._style)


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self._set_title()
        self.geometry("1240x760")
        self.minsize(1040, 640)
        self.configure(bg=BG)
        self.monitor = None
        self.last_report = None
        self.last_res = None
        self.generating = False
        self.procs = []
        self.gpu = None
        self._style()
        self._build()
        threading.Thread(target=self._init_gpu, daemon=True).start()
        self.refresh_procs()
        self.after(1000, self._tick)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- interfaz ----------
    def _set_title(self):
        self.title(t("app.title") + ("  " + t("app.admin_tag") if is_admin() else ""))

    def _style(self):
        global MONO
        if "Cascadia Mono" in tkfont.families(self):
            MONO = "Cascadia Mono"
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            tkfont.nametofont(name).configure(family=MONO, size=10)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground=PANEL, bordercolor=LINE,
                     lightcolor=LINE, darkcolor=LINE, troughcolor=BG, focuscolor=CYAN, font=(MONO, 10))
        st.configure("TFrame", background=BG)
        st.configure("P.TFrame", background=PANEL)
        st.configure("TLabel", background=BG, foreground=FG)
        st.configure("M.TLabel", background=BG, foreground=MUT)
        st.configure("Title.TLabel", background=BG, foreground=GREEN, font=(MONO, 16, "bold"))
        st.configure("Big.TLabel", background=PANEL, foreground=GREEN, font=(MONO, 20, "bold"))
        st.configure("Small.TLabel", background=PANEL, foreground=CYAN, font=(MONO, 9, "bold"))
        # botones: borde cian, al pasar el ratón se encienden en verde
        st.configure("TButton", background=BTN, foreground=CYAN, bordercolor=BLUE, padding=(10, 5),
                     font=(MONO, 10, "bold"))
        st.map("TButton", background=[("disabled", BG), ("active", "#0f2a24")],
               foreground=[("disabled", "#2b4a5c"), ("active", GREEN)],
               bordercolor=[("disabled", LINE), ("active", GREEN)])
        st.configure("A.TButton", background="#003d2a", foreground=GREEN, bordercolor=GREEN)
        st.map("A.TButton", background=[("disabled", BG), ("active", "#003a52")],
               foreground=[("disabled", "#2b4a5c"), ("active", CYAN)],
               bordercolor=[("disabled", LINE), ("active", CYAN)])
        st.configure("R.TButton", background="#2a0a14", foreground="#ff3d71", bordercolor="#ff3d71")
        st.map("R.TButton", background=[("disabled", BG), ("active", "#4a0f22")],
               foreground=[("disabled", "#2b4a5c"), ("active", "#ff7a9c")],
               bordercolor=[("disabled", LINE), ("active", "#ff7a9c")])
        st.configure("Treeview", background=PANEL, foreground=FG, fieldbackground=PANEL, rowheight=24,
                     bordercolor=LINE, font=(MONO, 10))
        st.configure("Treeview.Heading", background=BTN, foreground=GREEN, bordercolor=LINE,
                     font=(MONO, 10, "bold"))
        st.map("Treeview.Heading", background=[("active", "#0f2a24")], foreground=[("active", CYAN)])
        st.map("Treeview", background=[("selected", "#003a52")], foreground=[("selected", GREEN)])
        st.configure("TNotebook", background=BG, bordercolor=LINE)
        st.configure("TNotebook.Tab", background=BTN, foreground=MUT, bordercolor=LINE, padding=(14, 6),
                     font=(MONO, 10, "bold"))
        st.map("TNotebook.Tab", background=[("selected", PANEL), ("active", "#0f2a24")],
               foreground=[("selected", GREEN), ("active", CYAN)])
        st.configure("TCheckbutton", background=BG, foreground=FG, indicatorbackground=PANEL,
                     indicatorforeground=GREEN)
        st.map("TCheckbutton", foreground=[("active", GREEN)], background=[("active", BG)],
               indicatorbackground=[("selected", PANEL)])
        st.configure("TEntry", foreground=GREEN, insertcolor=GREEN, bordercolor=LINE)
        st.map("TEntry", bordercolor=[("focus", CYAN)], lightcolor=[("focus", CYAN)])
        st.configure("TSpinbox", foreground=GREEN, insertcolor=GREEN, arrowcolor=CYAN, background=BTN)
        st.configure("TCombobox", foreground=GREEN, fieldbackground=PANEL, background=BTN, arrowcolor=CYAN,
                     bordercolor=LINE, selectbackground=PANEL, selectforeground=GREEN)
        st.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", GREEN)],
               bordercolor=[("focus", CYAN)])
        self.option_add("*TCombobox*Listbox.background", PANEL)
        self.option_add("*TCombobox*Listbox.foreground", GREEN)
        self.option_add("*TCombobox*Listbox.selectBackground", "#003a52")
        self.option_add("*TCombobox*Listbox.font", (MONO, 10))
        st.configure("Vertical.TScrollbar", background=BTN, arrowcolor=CYAN, bordercolor=LINE)
        st.map("Vertical.TScrollbar", background=[("active", "#0f2a24")])

    def _build(self):
        top = ttk.Frame(self, padding=(12, 10, 12, 0))
        top.pack(fill="x")
        ttk.Label(top, text="> GV_OPTIMIZER", style="Title.TLabel").pack(side="left")
        if not is_admin():
            ttk.Button(top, text=t("top.relaunch_admin"), command=self.relaunch_admin).pack(side="right")
        # selector de idioma (nombres nativos); al cambiar se reconstruye la ventana
        self._lang_by_name = {name: code for code, name in i18n.LANGS.items()}
        self.lang_var = tk.StringVar(value=i18n.LANGS[i18n.get_lang()])
        lcb = ttk.Combobox(top, textvariable=self.lang_var, values=list(i18n.LANGS.values()), width=11,
                           state="readonly")
        lcb.pack(side="right", padx=(0, 10))
        lcb.bind("<<ComboboxSelected>>", self._change_lang)
        ttk.Label(top, text="🌐 " + t("top.language"), style="M.TLabel").pack(side="right", padx=(0, 4))
        # la pista va la última: si el idioma la alarga, se recorta ella y no el selector
        ttk.Label(top, text="  " + t("top.hint"), style="M.TLabel").pack(side="left")

        body = ttk.Frame(self, padding=12)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(body, width=430)
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)

        self.nb = ttk.Notebook(left)
        self.nb.pack(fill="both", expand=True)

        # pestaña 1: procesos en ejecución
        t1 = ttk.Frame(self.nb, padding=8)
        self.nb.add(t1, text=t("tab.running"))
        bar = ttk.Frame(t1)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, text=t("common.search")).pack(side="left")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self._fill_tree())
        ttk.Entry(bar, textvariable=self.q, width=30).pack(side="left", padx=6)
        ttk.Button(bar, text=t("procs.refresh"), command=self.refresh_procs).pack(side="left")
        self.count_lbl = ttk.Label(bar, text="", style="M.TLabel")
        self.count_lbl.pack(side="right")
        cols = ("name", "pid", "gpu", "cpu", "ram", "path")
        self.tree = ttk.Treeview(t1, columns=cols, show="headings", selectmode="browse")
        for c, key, w, anc in (("name", "col.process", 190, "w"), ("pid", "col.pid", 70, "e"),
                               ("gpu", "col.gpu", 70, "e"), ("cpu", "col.cpu", 70, "e"), ("ram", "col.ram", 85, "e"),
                               ("path", "col.path", 400, "w")):
            self.tree.heading(c, text=t(key), command=lambda c=c: self._sort(c))
            self.tree.column(c, width=w, anchor=anc, stretch=(c == "path"))
        sb = ttk.Scrollbar(t1, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda e: self.start())
        self.sort_key, self.sort_rev = "gpu", True

        # pestaña 2: lanzar ejecutable
        t2 = ttk.Frame(self.nb, padding=14)
        self.nb.add(t2, text=t("tab.launch"))
        ttk.Label(t2, text=t("launch.exe")).grid(row=0, column=0, sticky="w")
        self.exe = tk.StringVar()
        ttk.Entry(t2, textvariable=self.exe, width=70).grid(row=1, column=0, sticky="we", pady=4)
        ttk.Button(t2, text=t("launch.browse"), command=self._pick_exe).grid(row=1, column=1, padx=6)
        ttk.Label(t2, text=t("launch.args")).grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.exe_args = tk.StringVar()
        ttk.Entry(t2, textvariable=self.exe_args, width=70).grid(row=3, column=0, sticky="we", pady=4)
        ttk.Label(t2, text=t("launch.watch"), style="M.TLabel", wraplength=600).grid(row=4, column=0, sticky="w", pady=(10, 0))
        self.exe_watch = tk.StringVar()
        ttk.Entry(t2, textvariable=self.exe_watch, width=40).grid(row=5, column=0, sticky="w", pady=4)
        t2.columnconfigure(0, weight=1)

        # pestaña 3: por nombre (espera a que arranque)
        t3 = ttk.Frame(self.nb, padding=14)
        self.nb.add(t3, text=t("tab.wait"))
        ttk.Label(t3, text=t("wait.name")).pack(anchor="w")
        self.wait_name = tk.StringVar()
        ttk.Entry(t3, textvariable=self.wait_name, width=40).pack(anchor="w", pady=6)
        ttk.Label(t3, text=t("wait.hint"), style="M.TLabel").pack(anchor="w")

        # pestaña 4: casos reales y arreglos sugeridos
        t4 = ttk.Frame(self.nb, padding=8)
        self.nb.add(t4, text=t("tab.cases"))
        self._build_kb(t4)

        # ---------- panel derecho ----------
        box = ttk.Frame(right, style="P.TFrame", padding=10)
        box.pack(fill="x")
        self.stat = {}
        grid = ttk.Frame(box, style="P.TFrame")
        grid.pack(fill="x")
        for i, k in enumerate(("fps", "low", "cpu", "gpu", "ram", "err")):
            lbl = t("stat." + k)
            f = ttk.Frame(grid, style="P.TFrame", padding=(0, 2))
            f.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 18))
            ttk.Label(f, text=lbl, style="Small.TLabel").pack(anchor="w")
            self.stat[k] = ttk.Label(f, text="—", style="Big.TLabel")
            self.stat[k].pack(anchor="w")
        self.state_lbl = ttk.Label(box, text=t("state.idle"), style="Small.TLabel")
        self.state_lbl.pack(anchor="w", pady=(6, 0))

        opts = ttk.Frame(right, padding=(0, 10))
        opts.pack(fill="x")
        row = ttk.Frame(opts)
        row.pack(fill="x")
        ttk.Label(row, text=t("opt.target")).pack(side="left")
        self.target = tk.IntVar(value=primary_refresh())
        ttk.Spinbox(row, from_=20, to=500, textvariable=self.target, width=6).pack(side="left", padx=6)
        self.open_live = tk.BooleanVar(value=True)
        self.auto_stop = tk.BooleanVar(value=True)
        self.use_pm = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text=t("opt.live"), variable=self.open_live).pack(anchor="w", pady=2)
        ttk.Checkbutton(opts, text=t("opt.autostop"), variable=self.auto_stop).pack(anchor="w", pady=2)
        ttk.Checkbutton(opts, text=t("opt.presentmon"), variable=self.use_pm).pack(anchor="w", pady=2)
        row2 = ttk.Frame(opts)
        row2.pack(fill="x", pady=(2, 0))
        self.pm_path = tk.StringVar(value=find_presentmon() or "")
        ttk.Entry(row2, textvariable=self.pm_path, width=28).pack(side="left", fill="x", expand=True)
        ttk.Button(row2, text="...", width=3, command=self._pick_pm).pack(side="left", padx=(4, 0))
        if not self.pm_path.get():
            lnk = ttk.Label(opts, text=t("opt.get_pm"), foreground=ACC, cursor="hand2")
            lnk.pack(anchor="w")
            lnk.bind("<Button-1>", lambda e: webbrowser.open("https://github.com/GameTechDev/PresentMon/releases"))

        btns = ttk.Frame(right)
        btns.pack(fill="x", pady=6)
        self.b_start = ttk.Button(btns, text=t("btn.start"), style="A.TButton", command=self.start)
        self.b_start.pack(fill="x", pady=2)
        self.b_stop = ttk.Button(btns, text=t("btn.stop"), style="R.TButton",
                                 command=self.stop, state="disabled")
        self.b_stop.pack(fill="x", pady=2)
        self.b_live = ttk.Button(btns, text=t("btn.live"), command=self._open_live, state="disabled")
        self.b_live.pack(fill="x", pady=2)
        self.b_rep = ttk.Button(btns, text=t("btn.report"), command=self._open_report, state="disabled")
        self.b_rep.pack(fill="x", pady=2)
        ttk.Button(btns, text=t("btn.sessions"), command=self._open_sessions).pack(fill="x", pady=2)
        ttk.Button(btns, text=t("btn.demo"), command=self.start_demo).pack(fill="x", pady=2)

        self.logbox = tk.Text(right, height=8, bg="#05080c", fg=GREEN, relief="flat", wrap="word",
                              font=(MONO, 9), insertbackground=GREEN, highlightthickness=1,
                              highlightbackground=LINE, highlightcolor=CYAN, selectbackground="#003a52")
        self.logbox.pack(fill="both", expand=True, pady=(6, 0))

    # ---------- casos reales / asesor ----------
    KB_CATS = ("all", "shaders", "traversal", "vram", "cpu", "gpu", "carga", "directstorage", "limitador",
               "animacion", "gc", "sistema")

    def _build_kb(self, t4):
        bar = ttk.Frame(t4)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text=t("kb.live"), style="A.TButton", command=self._diag_live).pack(side="left")
        ttk.Button(bar, text=t("kb.last"), command=self._diag_last).pack(side="left", padx=6)
        ttk.Button(bar, text=t("kb.open"), command=self._diag_pick).pack(side="left")
        ttk.Button(bar, text=t("kb.all"), command=self._kb_reset).pack(side="right")
        bar2 = ttk.Frame(t4)
        bar2.pack(fill="x", pady=(0, 6))
        ttk.Label(bar2, text=t("common.search")).pack(side="left")
        self.kb_q = tk.StringVar()
        self.kb_q.trace_add("write", lambda *_: self._kb_fill())
        ttk.Entry(bar2, textvariable=self.kb_q, width=24).pack(side="left", padx=6)
        ttk.Label(bar2, text=t("kb.type")).pack(side="left")
        self._cat_by_label = {t("cat." + c): (None if c == "all" else c) for c in self.KB_CATS}
        self.kb_cat = tk.StringVar(value=t("cat.all"))
        cb = ttk.Combobox(bar2, textvariable=self.kb_cat, values=list(self._cat_by_label), width=22, state="readonly")
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self._kb_fill())
        self.kb_count = ttk.Label(bar2, text="", style="M.TLabel")
        self.kb_count.pack(side="right")

        pane = ttk.PanedWindow(t4, orient="vertical")
        pane.pack(fill="both", expand=True)
        top = ttk.Frame(pane)
        cols = ("juego", "año", "tipo", "dif", "datos")
        self.kb_tree = ttk.Treeview(top, columns=cols, show="headings", selectmode="browse", height=8)
        for c, key, w, anc in (("juego", "kb.col.game", 330, "w"), ("año", "kb.col.year", 55, "center"),
                               ("tipo", "kb.col.type", 125, "w"), ("dif", "kb.col.diff", 105, "w"),
                               ("datos", "kb.col.data", 100, "w")):
            self.kb_tree.heading(c, text=t(key))
            self.kb_tree.column(c, width=w, anchor=anc, stretch=(c == "juego"))
        sb = ttk.Scrollbar(top, orient="vertical", command=self.kb_tree.yview)
        self.kb_tree.configure(yscrollcommand=sb.set)
        self.kb_tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.kb_tree.bind("<<TreeviewSelect>>", lambda e: self._kb_show())
        pane.add(top, weight=1)

        bot = ttk.Frame(pane)
        self.kb_txt = tk.Text(bot, bg="#05080c", fg=FG, relief="flat", wrap="word", font=(MONO, 10),
                              insertbackground=GREEN, highlightthickness=1, highlightbackground=LINE,
                              highlightcolor=CYAN, selectbackground="#003a52", padx=10, pady=8, cursor="arrow")
        sb2 = ttk.Scrollbar(bot, orient="vertical", command=self.kb_txt.yview)
        self.kb_txt.configure(yscrollcommand=sb2.set)
        self.kb_txt.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")
        pane.add(bot, weight=2)
        T = self.kb_txt
        T.tag_configure("h1", foreground=GREEN, font=(MONO, 13, "bold"), spacing3=4)
        T.tag_configure("h2", foreground=CYAN, font=(MONO, 10, "bold"), spacing1=8)
        T.tag_configure("mut", foreground=MUT)
        T.tag_configure("ok", foreground=GREEN)
        T.tag_configure("warn", foreground="#ffcc00")
        T.tag_configure("bad", foreground="#ff3d71")
        T.tag_configure("num", foreground=GREEN, font=(MONO, 10, "bold"))
        T.tag_configure("link", foreground=BLUE, underline=True)
        T.tag_bind("link", "<Enter>", lambda e: T.config(cursor="hand2"))
        T.tag_bind("link", "<Leave>", lambda e: T.config(cursor="arrow"))
        self.kb_only = None  # ids de casos a mostrar tras un diagnóstico (None = todos)
        self._kb_links = 0
        try:
            self.kb = advisor.load_kb()
        except Exception as e:
            self.kb = {"casos": [], "senales": {}}
            self._txt([(t("kb.load_error", e=e), "bad")])
            return
        self._kb_fill()
        self._kb_intro()

    def _txt(self, parts, clear=True):
        T = self.kb_txt
        T.config(state="normal")
        if clear:
            T.delete("1.0", "end")
        for p in parts:
            if isinstance(p, tuple) and len(p) == 3 and p[1] == "link":
                self._kb_links += 1
                tag = f"lnk{self._kb_links}"
                T.insert("end", p[0], ("link", tag))
                T.tag_bind(tag, "<Button-1>", lambda e, u=p[2]: webbrowser.open(u))
            elif isinstance(p, tuple):
                T.insert("end", p[0], p[1])
            else:
                T.insert("end", p)
        T.config(state="disabled")
        T.yview_moveto(0)

    def _kb_intro(self):
        n = len(self.kb["casos"])
        nf = sum(len(c["fuentes"]) for c in self.kb["casos"])
        P = [(t("kb.intro.title") + "\n", "h1"), (t("kb.intro.sub", n=n, nf=nf) + "\n\n", "mut"),
             (t("kb.intro.how") + "\n", "h2"),
             "  " + t("kb.intro.1") + "\n",
             "  " + t("kb.intro.2", btn=t("kb.live")) + "\n",
             "  " + t("kb.intro.3", last=t("kb.last"), open=t("kb.open")) + "\n",
             "  " + t("kb.intro.4") + "\n\n",
             (t("kb.intro.data") + "\n", "h2")]
        for code, tag in (("medido", "ok"), ("declarado", "warn"), ("anecdotico", "bad"), ("sin_datos", "mut")):
            P += [("  " + t("data." + code), tag), ": " + t("kb.data_desc." + code) + "\n"]
        if t("kb.body_lang_note"):
            P.append(("\n" + t("kb.body_lang_note") + "\n", "mut"))
        self._txt(P)

    def _kb_rows(self):
        cat = self._cat_by_label.get(self.kb_cat.get())
        rows = advisor.search(self.kb_q.get(), cat)
        if self.kb_only is not None:
            order = {cid: i for i, cid in enumerate(self.kb_only)}
            rows = sorted((c for c in rows if c["id"] in order), key=lambda c: order[c["id"]])
        return rows

    def _kb_fill(self):
        if not hasattr(self, "kb"):
            return
        self.kb_tree.delete(*self.kb_tree.get_children())
        for c in self._kb_rows():
            self.kb_tree.insert("", "end", iid=c["id"], values=(
                c["juego"], c["año"], advisor.label("cat", c["categoria"]), advisor.label("diff", c["dificultad"]),
                advisor.label("data", c["datos"])))
        extra = t("kb.filtered") if self.kb_only is not None else ""
        self.kb_count.config(text=t("kb.count", n=len(self.kb_tree.get_children())) + extra)

    def _kb_reset(self):
        self.kb_only = None
        self.kb_q.set("")
        self.kb_cat.set(t("cat.all"))
        self._kb_fill()
        self._kb_intro()

    def _kb_show(self):
        s = self.kb_tree.selection()
        c = next((c for c in self.kb["casos"] if s and c["id"] == s[0]), None)
        if not c:
            return
        dq = {"medido": "ok", "declarado": "warn", "anecdotico": "bad"}.get(c["datos"], "mut")
        P = [(f"> {c['juego']}\n", "h1"),
             (f"{c['año']} · {c['motor']} · {c['api']} · " + t("kb.meta", type=advisor.label("cat", c["categoria"]),
                                                                  diff=advisor.label("diff", c["dificultad"])), "mut"),
             (advisor.label("data", c["datos"]) + "\n", dq)]
        if t("kb.body_lang_note"):
            P.append((t("kb.body_lang_note") + "\n", "mut"))
        P += [(t("kb.h.symptom") + "\n", "h2"), c["sintoma"] + "\n",
              (t("kb.h.cause") + "\n", "h2"), c["causa"] + "\n",
              (t("kb.h.fix") + "\n", "h2"), c["solucion"] + "\n",
              (t("kb.h.before_after") + "\n", "h2"), (c["antes_despues"] + "\n", "num"),
              (t("kb.h.lessons") + "\n", "h2"), (c["lecciones"] + "\n", "ok"),
              (t("kb.h.signals") + "\n", "h2")]
        for k in c["senales"]:
            P.append(f"  · {advisor.signal_text(k)['nombre']}\n")
        P.append((t("kb.h.sources") + "\n", "h2"))
        for f in c["fuentes"]:
            P += ["  ", (f["titulo"], "link", f["url"]), "\n"]
        self._txt(P)

    def _show_diag(self, d, origen):
        P = [(t("diag.title") + "\n", "h1"),
             (origen + (t("diag.engine", engine=d["engine"]) if d.get("engine") else "") + "\n", "mut")]
        if not d["signals"]:
            P.append(("\n" + t("diag.none") + "\n", "ok"))
            self.kb_only = None
        else:
            for s in d["signals"]:
                P += [(f"\n■ {s['nombre']}\n", "h2"), ("  " + t("diag.measured"), "mut"), (s["why"] + "\n", "num"),
                      ("  " + s["explica"] + "\n", "mut")]
                for tip in s["tu_puedes"]:
                    P.append(f"  → {tip}\n")
            P.append(("\n" + t("diag.similar") + "\n", "h2"))
            for c in d["cases"]:
                P += [("  · ", "mut"), (c["juego"], "ok"), (t("diag.matches", year=c["año"]), "mut"),
                      ", ".join(advisor.signal_text(k)["nombre"] for k in c["_match"]) + "\n"]
            self.kb_only = [c["id"] for c in d["cases"]]
        self.kb_q.set("")
        self.kb_cat.set(t("cat.all"))
        self._kb_fill()
        self._txt(P)

    def _diag_live(self):
        m = self.monitor
        if not (m and m.session):
            messagebox.showinfo("GV Optimizer", t("msg.no_live"))
            return
        try:
            d = advisor.diagnose_live(live_payload(m.session), int(self.target.get() or 60))
        except Exception as e:
            messagebox.showerror("GV Optimizer", t("msg.diag_failed", e=e))
            return
        self._show_diag(d, t("diag.src_live", proc=m.process or t("diag.session")))

    def _diag_last(self):
        if self.last_res:
            self._show_diag(advisor.diagnose_result(self.last_res), t("diag.src_last"))
            return
        files = sorted((os.path.join(SESSIONS, f) for f in os.listdir(SESSIONS) if f.endswith(".jsonl"))
                       if os.path.isdir(SESSIONS) else [], key=os.path.getmtime)
        if not files:
            messagebox.showinfo("GV Optimizer", t("msg.no_sessions"))
            return
        self._diag_file(files[-1])

    def _diag_pick(self):
        p = filedialog.askopenfilename(title=t("dlg.pick_session"), initialdir=SESSIONS,
                                       filetypes=[(t("dlg.session_files"), "*.jsonl")])
        if p:
            self._diag_file(p)

    def _diag_file(self, path):
        self._txt([(t("kb.analyzing", name=os.path.basename(path)) + "\n", "mut")])
        target = int(self.target.get() or 60)

        def work():
            try:
                from gvopt.analyzer import analyze
                from gvopt.session import load_records
                recs = load_records(path)
                meta = next((r for r in recs if r["type"] == "meta"), {})
                res = analyze(recs, meta.get("target_fps") or target)
                d = advisor.diagnose_result(res)
                self.after(0, lambda: self._show_diag(d, t("diag.src_file", name=os.path.basename(path))))
            except Exception as e:
                msg = str(e)
                self.after(0, lambda: self._txt([(t("kb.analyze_error", e=msg), "bad")]))
        threading.Thread(target=work, daemon=True).start()

    # ---------- idioma ----------
    def _change_lang(self, event=None):
        code = self._lang_by_name.get(self.lang_var.get())
        if not code or code == i18n.get_lang():
            return
        i18n.set_lang(code)
        self._rebuild()
        self.log(t("log.lang_changed", name=i18n.LANGS[code]))

    def _rebuild(self):
        """Vuelve a crear la ventana en el idioma nuevo conservando lo escrito y la sesión en curso."""
        keep = {}
        for k in ("q", "exe", "exe_args", "exe_watch", "wait_name", "target", "open_live", "auto_stop", "use_pm",
                  "pm_path"):
            try:
                keep[k] = getattr(self, k).get()
            except (AttributeError, tk.TclError):
                pass
        tab = self.nb.index(self.nb.select())
        log = self.logbox.get("1.0", "end-1c")
        sel = self._selected()
        for w in self.winfo_children():
            w.destroy()
        self._set_title()
        self._build()
        for k, v in keep.items():
            getattr(self, k).set(v)
        self.nb.select(tab)
        if log:
            self.logbox.insert("end", log + "\n")
            self.logbox.see("end")
        self._fill_tree()
        if sel and self.tree.exists(str(sel["pid"])):
            self.tree.selection_set(str(sel["pid"]))
        m = self.monitor
        self.b_start.config(state="disabled" if (m or self.generating) else "normal")
        self.b_stop.config(state="normal" if m else "disabled")
        self.b_live.config(state="normal" if m and m.web else "disabled")
        self.b_rep.config(state="normal" if self.last_report else "disabled")
        if self.generating:
            self.state_lbl.config(text=t("state.generating"))
        if self.last_res:
            try:
                self._show_diag(advisor.diagnose_result(self.last_res), t("diag.src_last"))
            except Exception:
                pass

    # ---------- lista de procesos ----------
    def _init_gpu(self):
        if GpuCounters:
            try:
                self.gpu = GpuCounters()
            except Exception:
                self.gpu = None

    def refresh_procs(self):
        self.count_lbl.config(text=t("procs.loading"))
        threading.Thread(target=self._load_procs, daemon=True).start()

    def _load_procs(self):
        plist = list(psutil.process_iter(["pid", "name", "exe", "memory_info"]))
        for p in plist:
            try:
                p.cpu_percent(None)
            except psutil.Error:
                pass
        if self.gpu:
            try:
                self.gpu.per_process()
            except Exception:
                pass
        time.sleep(1.0)
        gpu = {}
        if self.gpu:
            try:
                gpu = self.gpu.per_process()
            except Exception:
                gpu = {}
        ncpu = psutil.cpu_count() or 1
        rows = []
        for p in plist:
            try:
                cpu = p.cpu_percent(None) / ncpu
            except psutil.Error:
                cpu = 0.0
            mi = p.info.get("memory_info")
            rows.append({"name": p.info.get("name") or "?", "pid": p.info["pid"],
                         "gpu": round(gpu.get(p.info["pid"], 0.0), 1), "cpu": round(cpu, 1),
                         "ram": round(mi.rss / 1048576) if mi else 0, "path": p.info.get("exe") or ""})
        self.procs = rows
        self.after(0, self._fill_tree)

    def _sort(self, key):
        self.sort_rev = not self.sort_rev if self.sort_key == key else key in ("gpu", "cpu", "ram", "pid")
        self.sort_key = key
        self._fill_tree()

    def _fill_tree(self):
        sel = self._selected()
        q = self.q.get().lower().strip()
        rows = [r for r in self.procs if not q or q in r["name"].lower() or q in r["path"].lower() or q == str(r["pid"])]
        k = self.sort_key
        rows.sort(key=lambda r: (r[k].lower() if isinstance(r[k], str) else r[k]), reverse=self.sort_rev)
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            iid = str(r["pid"])
            self.tree.insert("", "end", iid=iid, values=(r["name"], r["pid"], r["gpu"], r["cpu"], r["ram"], r["path"]))
        if sel and self.tree.exists(str(sel["pid"])):
            self.tree.selection_set(str(sel["pid"]))
        self.count_lbl.config(text=t("procs.count", n=len(rows)))

    def _selected(self):
        s = self.tree.selection()
        if not s:
            return None
        return next((r for r in self.procs if str(r["pid"]) == s[0]), None)

    # ---------- acciones ----------
    def _pick_exe(self):
        p = filedialog.askopenfilename(title=t("dlg.pick_exe"),
                                       filetypes=[(t("dlg.exe_files"), "*.exe"), (t("dlg.all_files"), "*.*")])
        if p:
            self.exe.set(os.path.normpath(p))

    def _pick_pm(self):
        p = filedialog.askopenfilename(title="PresentMon.exe", filetypes=[(t("dlg.exe_files"), "*.exe")])
        if p:
            self.pm_path.set(os.path.normpath(p))

    def log(self, msg):
        def w():
            self.logbox.insert("end", time.strftime("%H:%M:%S ") + msg + "\n")
            self.logbox.see("end")
        self.after(0, w)

    def _common(self):
        return dict(out_dir=SESSIONS, target=int(self.target.get() or 60),
                    presentmon=self.pm_path.get() or None, use_presentmon=self.use_pm.get(), log=self.log)

    def start(self):
        if self.monitor:
            return
        tab = self.nb.index(self.nb.select())
        if tab == 3:
            messagebox.showinfo("GV Optimizer", t("msg.pick_tab"))
            return
        kw = self._common()
        if tab == 0:
            r = self._selected()
            if not r:
                messagebox.showinfo("GV Optimizer", t("msg.select_proc"))
                return
            # vigilamos por nombre para que PresentMon y la reconexión funcionen si el juego reinicia
            kw.update(process=r["name"], pid=None)
            self.log(t("log.monitoring", name=r["name"], pid=r["pid"]))
        elif tab == 1:
            exe = self.exe.get().strip().strip('"')
            if not os.path.isfile(exe):
                messagebox.showerror("GV Optimizer", t("msg.bad_exe"))
                return
            kw.update(launch_exe=exe, launch_args=self.exe_args.get().split(),
                      process=self.exe_watch.get().strip() or None)
        else:
            name = self.wait_name.get().strip()
            if not name:
                messagebox.showinfo("GV Optimizer", t("msg.type_name"))
                return
            kw.update(process=name)
            self.log(t("log.waiting", name=name))
        self._launch(kw)

    def start_demo(self):
        if not self.monitor:
            self._launch(dict(self._common(), demo_duration=40, use_presentmon=False))

    def _launch(self, kw):
        try:
            self.monitor = Monitor(**kw).start()
        except OSError as e:
            self.monitor = None
            messagebox.showerror("GV Optimizer", t("msg.start_failed", e=e))
            return
        self.b_start.config(state="disabled")
        self.b_stop.config(state="normal")
        self.b_live.config(state="normal" if self.monitor.web else "disabled")
        if self.open_live.get() and self.monitor.web:
            webbrowser.open(self.monitor.web.url)

    def stop(self):
        if not self.monitor:
            return
        mon, self.monitor = self.monitor, None
        self.generating = True
        self.b_stop.config(state="disabled")
        self.b_live.config(state="disabled")
        self.state_lbl.config(text=t("state.generating"))

        def work():
            try:
                out, res = mon.stop()
            except Exception as e:
                self.log(t("log.report_error", e=e))
                self.generating = False
                self.after(0, lambda: self.b_start.config(state="normal"))
                return
            self.last_report = out
            self.last_res = res
            self.log(t("log.report_ready", path=out))
            for f in res["findings"][:8]:
                self.log(f"  [{t('sev.' + f['sev'])}] {f['title']}")
            try:
                d = advisor.diagnose_result(res)
                self.log(t("log.fixes"))
                for line in advisor.text_report(d, max_cases=2):
                    self.log("  " + line)
                self.log("  " + t("log.fixes_more"))
                self.after(0, lambda: self._show_diag(d, t("diag.src_new")))
            except Exception as e:
                self.log(t("log.advisor_error", e=e))

            def done():
                self.generating = False
                self.b_start.config(state="normal")
                self.b_rep.config(state="normal")
                self.state_lbl.config(text=t("state.idle"))
                self._open_report()
            self.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def _tick(self):
        m = self.monitor
        if m and m.session:
            try:
                p = live_payload(m.session)
                s = p["sys"][-1] if p["sys"] else {}

                def n(v, d=0):
                    return "—" if v is None else f"{v:.{d}f}"
                self.stat["fps"].config(text=n(p["fps"], 1))
                self.stat["low"].config(text=n(p["low1"], 1))
                self.stat["cpu"].config(text=f"{n(s.get('cpu_proc', s.get('cpu')))}/{n(s.get('hot_thread'))}%")
                self.stat["gpu"].config(text=n(s.get("gpu_proc", s.get("gpu"))) + "%")
                self.stat["ram"].config(text=n(s.get("private_mb")))
                self.stat["err"].config(text=str(p["counts"].get("log_error", 0) + p["counts"].get("log_exception", 0)))
                secs = int(p["now"])
                found = t("state.proc_found") if m.collector and m.collector.proc else t("state.waiting_proc")
                if m.demo_duration:
                    found = t("state.demo")
                what = m.process or (t("state.sim_game") if m.demo_duration else t("state.sdk_only"))
                self.state_lbl.config(text=t("state.recording", t=f"{secs // 60:02d}:{secs % 60:02d}", what=what,
                                             found=found))
                if (self.auto_stop.get() or m.demo_duration) and m.game_finished():
                    self.log(t("log.game_ended"))
                    self.stop()
            except Exception as e:
                self.log(t("log.panel_error", e=e))
        self.after(1000, self._tick)

    def _open_live(self):
        if self.monitor and self.monitor.web:
            webbrowser.open(self.monitor.web.url)

    def _open_report(self):
        if self.last_report and os.path.isfile(self.last_report):
            os.startfile(self.last_report)

    def _open_sessions(self):
        os.makedirs(SESSIONS, exist_ok=True)
        os.startfile(SESSIONS)

    def relaunch_admin(self):
        if self.monitor and not messagebox.askyesno("GV Optimizer", t("msg.recording_restart")):
            return
        if self.monitor:
            self.monitor.stop()
            self.monitor = None
        if FROZEN:
            exe, params = sys.executable, ""
        else:
            exe, params = sys.executable.replace("python.exe", "pythonw.exe"), f'"{os.path.abspath(__file__)}"'
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, ROOT, 1)
        if r > 32:
            self.destroy()

    def _on_close(self):
        if self.monitor:
            if not messagebox.askyesno("GV Optimizer", t("msg.recording_quit")):
                return
            try:
                out, _ = self.monitor.stop()
                os.startfile(out)
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
