"""Dark tkinter/ttk GUI. Standard library only; no network, no telemetry.

tkinter is imported lazily and optionally: importing this module never
requires it (the CLI can import it freely). `main()` explains what to do
when tkinter is missing.
"""

import argparse
import datetime
import queue
import shutil
import subprocess
import sys
import threading
from typing import Callable, List, Optional

from . import backend as be
from . import deps, doctor, i18n, limits, viewmodel as vm
from .runner import RecordingRunner, Result, Runner

try:  # depends on the interpreter build / distro packaging
    import tkinter as tk
    from tkinter import filedialog, ttk
    TK_ERROR: Optional[str] = None
except ImportError as _e:  # tkinter is an optional distro package
    tk = ttk = filedialog = None  # type: ignore[assignment]
    TK_ERROR = str(_e)

BG = "#0d1117"
PANEL = "#161b22"
BORDER = "#30363d"
ACCENT = "#22d3ee"
VIOLET = "#8b5cf6"
GREEN = "#3fb950"
RED = "#f85149"
AMBER = "#d29922"
TEXT = "#e6edf3"
MUTED = "#8b949e"
RAISED = "#21262d"

PILL_COLORS = {  # role -> (background, foreground)
    vm.PILL_GREEN: ("#12301c", GREEN),
    vm.PILL_MUTED: (RAISED, MUTED),
    vm.PILL_AMBER: ("#3a2c06", AMBER),
}
LEVEL_COLORS = {vm.LEVEL_GREEN: GREEN, vm.LEVEL_AMBER: AMBER, vm.LEVEL_RED: RED}
BAR_COLORS = {vm.LEVEL_OK: ACCENT, vm.LEVEL_WARN: AMBER, vm.LEVEL_OVER: RED}
FONT = ("TkDefaultFont", 10)
FONT_B = ("TkDefaultFont", 10, "bold")
FONT_H = ("TkDefaultFont", 16, "bold")
FONT_M = ("TkFixedFont", 10)

NO_TK_MESSAGE = (
    "VM Studio GUI needs tkinter, which is not available in this Python "
    "(%s).\n"
    "Install it (for example the 'python3-tk' package on Debian/Ubuntu, "
    "'tk' on Fedora/Arch) or use the command line instead:\n"
    "    python -m vmstudio --help        (or: vm-studio-cli --help)\n")


def tk_available() -> bool:
    return tk is not None


def demo_doctor_env() -> doctor.DoctorEnv:
    """Canned host for --demo: some green, some amber/red; reads nothing."""
    have = {"virsh": "/usr/bin/virsh", "qemu-img": "/usr/bin/qemu-img"}
    runner = RecordingRunner(default=Result(("x",), 0, "active\n", ""))
    return doctor.DoctorEnv(
        cpuinfo="flags\t\t: fpu vme vmx sse2\n", os_release="ID=debian\n",
        which=lambda n: have.get(n), dev_kvm_exists=True, dev_kvm_access=True,
        groups=[], runner=runner, path_exists=lambda p: False)


# ----------------------------------------------------------------- widgets

class Bar(tk.Canvas if tk else object):  # type: ignore[misc]
    """Flat progress bar drawn on a canvas (colour set per level)."""

    def __init__(self, master, height=10):
        super().__init__(master, height=height, bg=RAISED, highlightthickness=1,
                         highlightbackground=BORDER, bd=0)
        self._frac, self._color = 0.0, ACCENT
        self.bind("<Configure>", lambda _e: self._draw())

    def set(self, fraction: float, color: str) -> None:
        self._frac, self._color = fraction, color
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if self._frac > 0:
            self.create_rectangle(0, 0, max(2, int(w * self._frac)), h,
                                  fill=self._color, outline="")


class ScrollFrame(tk.Frame if tk else object):  # type: ignore[misc]
    def __init__(self, master, bg=PANEL):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            self._win, width=e.width))


def draw_logo(canvas, size=44) -> None:
    """Simple isometric cube above a two-layer stack, drawn with polygons."""
    canvas.delete("all")
    cx, s = size / 2, size * 0.30
    k = 0.866 * s
    for i in range(2):  # two chevrons suggest a stack below the cube
        y = size * (0.80 + 0.12 * i)
        canvas.create_line(cx - k, y - s / 2, cx, y, cx + k, y - s / 2,
                           fill=VIOLET if i == 0 else BORDER, width=2)
    y = size * 0.30 + s
    canvas.create_polygon(cx, y - s, cx + k, y - s / 2, cx, y, cx - k, y - s / 2,
                          fill=ACCENT, outline=BG)
    canvas.create_polygon(cx - k, y - s / 2, cx, y, cx, y + s, cx - k, y + s / 2,
                          fill=VIOLET, outline=BG)
    canvas.create_polygon(cx + k, y - s / 2, cx, y, cx, y + s, cx + k, y + s / 2,
                          fill="#5b3fb0", outline=BG)


# ----------------------------------------------------------------- dialogs

class Modal(tk.Toplevel if tk else object):  # type: ignore[misc]
    def __init__(self, app, title: str):
        super().__init__(app)
        self.app = app
        self.title(title)
        self.configure(bg=PANEL, padx=18, pady=14)
        self.transient(app)
        self.result = None

    def tr(self, key, **kw):
        return self.app.tr(key, **kw)

    def show(self):
        self.update_idletasks()
        x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - self.winfo_reqwidth()) // 2)
        y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - self.winfo_reqheight()) // 3)
        self.geometry("+%d+%d" % (x, y))
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.wait_window(self)
        return self.result

    def label(self, text, **kw):
        opts = dict(bg=PANEL, fg=TEXT, font=FONT, justify="left", anchor="w",
                    wraplength=460)
        opts.update(kw)
        return tk.Label(self, text=text, **opts)

    def readonly_text(self, text, height=3, width=64):
        box = tk.Text(self, height=height, width=width, wrap="word", bg=BG, fg=ACCENT,
                      font=FONT_M, relief="flat", highlightthickness=1,
                      highlightbackground=BORDER, insertbackground=TEXT)
        box.insert("1.0", text)
        box.configure(state="disabled")
        return box

    def buttons(self, ok_text, ok_cmd, ok_style="Accent.TButton"):
        row = tk.Frame(self, bg=PANEL)
        row.pack(fill="x")
        ok = ttk.Button(row, text=ok_text, style=ok_style, command=ok_cmd)
        ok.pack(side="right")
        cancel = ttk.Button(row, text=self.tr("gui.btn.cancel"), command=self.destroy)
        cancel.pack(side="right", padx=8)
        return ok, cancel


class Confirm(Modal):
    """Confirmation; Cancel is the default (Enter/Esc/close = cancel)."""

    def __init__(self, app, title, body, ok_text, checkbox=None):
        super().__init__(app, title)
        self.checked = False
        self.label(body).pack(fill="x", pady=(0, 10))
        self._var = tk.BooleanVar(value=False)
        if checkbox:
            ttk.Checkbutton(self, text=checkbox, variable=self._var).pack(
                anchor="w", pady=(0, 10))
        ok, cancel = self.buttons(ok_text, lambda: self._done(True), "Danger.TButton")
        cancel.configure(command=lambda: self._done(False))
        cancel.focus_set()
        for seq in ("<Return>", "<Escape>"):
            self.bind(seq, lambda _e: self._done(False))
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(False))

    def _done(self, ok):
        self.result = bool(ok)
        self.checked = bool(self._var.get())
        self.destroy()


class AskText(Modal):
    def __init__(self, app, title, prompt, initial=""):
        super().__init__(app, title)
        self.label(prompt).pack(fill="x", pady=(0, 6))
        self.var = tk.StringVar(value=initial)
        entry = ttk.Entry(self, textvariable=self.var, width=42)
        entry.pack(fill="x", pady=(0, 10))
        entry.focus_set()
        entry.selection_range(0, "end")
        self.buttons(self.tr("gui.btn.ok"), self._ok)
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())

    def _ok(self):
        self.result = self.var.get().strip() or None
        self.destroy()


class Choose(Modal):
    def __init__(self, app, title, prompt, options: List[str]):
        super().__init__(app, title)
        self.label(prompt).pack(fill="x", pady=(0, 6))
        self.lb = tk.Listbox(self, height=min(8, max(3, len(options))), bg=BG, fg=TEXT,
                             selectbackground=VIOLET, selectforeground=TEXT,
                             highlightbackground=BORDER, relief="flat", exportselection=False)
        for o in options:
            self.lb.insert("end", o)
        self.lb.selection_set(0)
        self.lb.pack(fill="x", pady=(0, 10))
        self.options = options
        self.buttons(self.tr("gui.btn.ok"), self._ok)
        self.bind("<Escape>", lambda _e: self.destroy())

    def _ok(self):
        sel = self.lb.curselection()
        self.result = self.options[sel[0]] if sel else None
        self.destroy()


class Info(Modal):
    def __init__(self, app, title, body, command=None, copy=False):
        super().__init__(app, title)
        self.label(body).pack(fill="x", pady=(0, 8))
        if command:
            self.readonly_text(command).pack(fill="x", pady=(0, 10))
        row = tk.Frame(self, bg=PANEL)
        row.pack(fill="x")
        close = ttk.Button(row, text=self.tr("gui.btn.close"), command=self.destroy)
        close.pack(side="right")
        if command and copy:
            ttk.Button(row, text=self.tr("gui.btn.copy"),
                       command=lambda: self._copy(command)).pack(side="right", padx=8)
        close.focus_set()
        self.bind("<Escape>", lambda _e: self.destroy())

    def _copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)


class ConsentWindow(Modal):
    """Shows the exact install command. Cancel is the default; Install stays
    disabled until the user types the confirmation word."""

    def __init__(self, app, model: vm.ConsentDialog):
        super().__init__(app, app.tr("gui.consent.title"))
        self.model = model
        self.label(self.tr("gui.consent.intro")).pack(fill="x", pady=(0, 8))
        self.label(self.tr("gui.consent.command"), font=FONT_B).pack(fill="x")
        self.cmd_box = self.readonly_text(model.command)
        self.cmd_box.pack(fill="x", pady=(2, 8))
        row = tk.Frame(self, bg=PANEL)
        row.pack(fill="x", pady=(0, 8))
        tk.Label(row, text=self.tr("gui.consent.elevator"), bg=PANEL, fg=MUTED,
                 font=FONT).pack(side="left")
        self.elev = tk.StringVar(value=model.elevator)
        cb = ttk.Combobox(row, textvariable=self.elev, values=list(deps.ELEVATORS),
                          state="readonly", width=8)
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", lambda _e: self._elevator())
        self.label(self.tr("gui.consent.type", word=model.confirm_word)).pack(fill="x")
        self.typed = tk.StringVar()
        self.typed.trace_add("write", lambda *_: self._typed())
        ttk.Entry(self, textvariable=self.typed, width=20).pack(anchor="w", pady=(2, 12))
        self.install_btn, cancel = self.buttons(
            self.tr("gui.consent.install"), lambda: self._finish(vm.ACTION_INSTALL),
            "Danger.TButton")
        self.install_btn.configure(state="disabled")
        cancel.configure(command=lambda: self._finish(vm.ACTION_CANCEL))
        cancel.focus_set()  # default action: Cancel
        self.bind("<Return>", lambda _e: self._finish(vm.ACTION_CANCEL))
        self.bind("<Escape>", lambda _e: self._finish(vm.ACTION_CANCEL))
        self.protocol("WM_DELETE_WINDOW", lambda: self._finish(vm.ACTION_CANCEL))

    def _elevator(self):
        self.model.set_elevator(self.elev.get())  # also clears the typed word
        self.typed.set("")
        self.cmd_box.configure(state="normal")
        self.cmd_box.delete("1.0", "end")
        self.cmd_box.insert("1.0", self.model.command)
        self.cmd_box.configure(state="disabled")
        self._typed()

    def _typed(self):
        self.model.set_typed(self.typed.get())
        self.install_btn.configure(
            state="normal" if self.model.install_enabled else "disabled")

    def _finish(self, action):
        self.result = self.model.resolve(action)
        self.destroy()


# ------------------------------------------------------------------ wizard

class WizardWindow(Modal):
    def __init__(self, app, wiz: vm.Wizard):
        super().__init__(app, app.tr("gui.wiz.title"))
        self.wiz = wiz
        self.created: Optional[str] = None
        self.touched = False
        self.v_kind = tk.StringVar(value=wiz.source_kind)
        self.v_name = tk.StringVar(value=wiz.name)
        self.v_path = tk.StringVar(value=wiz.path)
        self.v_sha = tk.StringVar(value=wiz.sha256)
        self.v_uefi = tk.BooleanVar(value=wiz.uefi)
        self.v_cpu = tk.StringVar(value=str(wiz.vcpus))
        self.v_ram = tk.StringVar(value=str(wiz.ram_mib))
        self.v_disk = tk.StringVar(value=str(wiz.disk_gib))
        self.steps = tk.Frame(self, bg=PANEL)
        self.steps.pack(fill="x", pady=(0, 10))
        self.body = tk.Frame(self, bg=PANEL, width=540, height=340)
        self.body.pack(fill="both", expand=True)
        self.body.pack_propagate(False)
        foot = tk.Frame(self, bg=PANEL)
        foot.pack(fill="x", pady=(10, 0))
        self.b_next = ttk.Button(foot, style="Accent.TButton", command=self._next)
        self.b_next.pack(side="right")
        self.b_back = ttk.Button(foot, text=self.tr("gui.btn.back"), command=self._back)
        self.b_back.pack(side="right", padx=8)
        self.b_cancel = ttk.Button(foot, text=self.tr("gui.btn.cancel"), command=self._close)
        self.b_cancel.pack(side="left")
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _e: self._close())
        self._render()

    # -- plumbing ---------------------------------------------------
    def _close(self):
        if self.wiz.step == vm.STEP_CREATE and not self.wiz.done:
            return  # busy creating: do not abandon the operation
        self.result = self.created
        self.destroy()

    def _sync(self):
        if self.wiz.step == vm.STEP_CREATE:
            return
        self.wiz.set_source(self.v_kind.get(), self.v_name.get(), self.v_path.get(),
                            self.v_sha.get(), self.v_uefi.get())
        self.wiz.set_resources(self.v_cpu.get(), self.v_ram.get(), self.v_disk.get())

    def _traced(self, var):
        """Mirror a variable into the wizard model; only while its widget lives."""
        def cb(*_):
            if not self.winfo_exists():
                return
            self.touched = True
            self._sync()
            self._update_state()
        tid = var.trace_add("write", cb)
        self._traces.append((var, tid))

    def _render(self):
        for var, tid in getattr(self, "_traces", []):
            var.trace_remove("write", tid)
        self._traces = []
        for c in self.body.winfo_children() + self.steps.winfo_children():
            c.destroy()
        step = self.wiz.step
        for i, s in enumerate(vm.STEPS):
            cur = s == step
            tk.Label(self.steps, text="%d. %s" % (i + 1, self.tr("gui.wiz.step." + s)),
                     bg=PANEL, fg=ACCENT if cur else MUTED,
                     font=FONT_B if cur else FONT).pack(side="left", padx=(0, 16))
        getattr(self, "_step_" + step)()
        self._update_state()

    def _update_state(self):
        w, step = self.wiz, self.wiz.step
        self.b_back.configure(state="normal" if step in (vm.STEP_RESOURCES,
                                                         vm.STEP_REVIEW) else "disabled")
        text = {vm.STEP_REVIEW: "gui.btn.create", vm.STEP_CREATE: "gui.btn.close"}.get(
            step, "gui.btn.next")
        self.b_next.configure(text=self.tr(text))
        if step == vm.STEP_CREATE:
            self.b_next.configure(state="normal" if w.done else "disabled")
            self.b_cancel.configure(state="disabled")
            return
        self.b_next.configure(state="normal" if w.can_next() else "disabled")
        self.b_cancel.configure(state="normal")
        if step == vm.STEP_SOURCE:
            issues = w.source_issues() if self.touched else []
            self.err.configure(text="\n".join(i.message(self.app.lang) for i in issues))
        elif step == vm.STEP_RESOURCES:
            self._show_feedback()

    # -- steps ------------------------------------------------------
    def _step_source(self):
        b = self.body
        tk.Label(b, text=self.tr("gui.wiz.source_help"), bg=PANEL, fg=MUTED, font=FONT,
                 wraplength=500, justify="left").pack(anchor="w", pady=(0, 8))
        kinds = tk.Frame(b, bg=PANEL)
        kinds.pack(anchor="w")
        for val, key in ((vm.SRC_ISO, "gui.wiz.iso"), (vm.SRC_IMPORT, "gui.wiz.import")):
            ttk.Radiobutton(kinds, text=self.tr(key), value=val, variable=self.v_kind,
                            command=self._kind_changed).pack(side="left", padx=(0, 16))
        grid = tk.Frame(b, bg=PANEL)
        grid.pack(fill="x", pady=8)
        grid.columnconfigure(1, weight=1)
        iso = self.v_kind.get() == vm.SRC_ISO

        def row(r, key, var, browse=False):
            tk.Label(grid, text=self.tr(key), bg=PANEL, fg=TEXT, font=FONT).grid(
                row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            e = ttk.Entry(grid, textvariable=var)
            e.grid(row=r, column=1, sticky="ew", pady=3)
            if browse:
                ttk.Button(grid, text=self.tr("gui.btn.browse"),
                           command=self._browse).grid(row=r, column=2, padx=(6, 0))
            self._traced(var)
            return e

        first = row(0, "gui.wiz.name", self.v_name)
        row(1, "gui.wiz.path_iso" if iso else "gui.wiz.path_img", self.v_path, browse=True)
        r = 2
        if iso:
            row(2, "gui.wiz.sha256", self.v_sha)
            r = 3
        ttk.Checkbutton(grid, text=self.tr("gui.wiz.uefi"), variable=self.v_uefi).grid(
            row=r, column=1, sticky="w", pady=3)
        self._traced(self.v_uefi)
        self.err = tk.Label(b, text="", bg=PANEL, fg=RED, font=FONT, wraplength=500,
                            justify="left", anchor="w")
        self.err.pack(fill="x", pady=4)
        first.focus_set()

    def _kind_changed(self):
        self._sync()
        self._render()

    def _browse(self):
        iso = self.v_kind.get() == vm.SRC_ISO
        types = [("ISO", "*.iso")] if iso else [
            ("Disk images", "*.qcow2 *.raw *.img *.vmdk *.vdi")]
        p = filedialog.askopenfilename(parent=self, filetypes=types + [("*", "*")])
        if p:
            self.v_path.set(p)

    def _step_resources(self):
        b, w = self.body, self.wiz
        prof = tk.Frame(b, bg=PANEL)
        prof.pack(anchor="w", pady=(0, 8))
        tk.Label(prof, text=self.tr("gui.wiz.profile"), bg=PANEL, fg=MUTED,
                 font=FONT).pack(side="left", padx=(0, 8))
        for p in limits.PROFILES:
            ttk.Button(prof, text=self.tr("gui.wiz.profile." + p),
                       command=lambda p=p: self._profile(p)).pack(side="left", padx=2)
        self.bars, self.caps = {}, {}
        specs = (("cpu", "gui.wiz.vcpus", self.v_cpu), ("ram", "gui.wiz.ram", self.v_ram),
                 ("disk", "gui.wiz.disk", self.v_disk))
        for kind, key, var in specs:
            fixed = kind == "disk" and w.fixed_disk
            fr = tk.Frame(b, bg=PANEL)
            fr.pack(fill="x", pady=4)
            fr.columnconfigure(1, weight=1)
            tk.Label(fr, text=self.tr(key), bg=PANEL, fg=TEXT, font=FONT, width=14,
                     anchor="w").grid(row=0, column=0, sticky="w")
            ttk.Entry(fr, textvariable=var, width=10,
                      state="disabled" if fixed else "normal").grid(row=0, column=1, sticky="w")
            if fixed:
                tk.Label(fr, text=self.tr("gui.wiz.disk_fixed"), bg=PANEL, fg=MUTED,
                         font=FONT).grid(row=1, column=0, columnspan=2, sticky="w")
                continue
            self._traced(var)
            bar = Bar(fr)
            bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3, 0))
            cap = tk.Label(fr, text="", bg=PANEL, fg=MUTED, font=FONT, anchor="w")
            cap.grid(row=2, column=0, columnspan=2, sticky="w")
            self.bars[kind], self.caps[kind] = bar, cap
        self.err = tk.Label(b, text="", bg=PANEL, fg=RED, font=FONT, wraplength=500,
                            justify="left", anchor="w")
        self.err.pack(fill="x", pady=6)

    def _profile(self, name):
        self.wiz.apply_profile(name)
        self.v_cpu.set(str(self.wiz.vcpus))
        self.v_ram.set(str(self.wiz.ram_mib))
        self.v_disk.set(str(self.wiz.disk_gib))

    def _show_feedback(self):
        fb = self.wiz.feedback()
        for bar in fb.bars:
            if bar.kind in self.bars:
                self.bars[bar.kind].set(bar.fraction, BAR_COLORS[bar.level])
                self.caps[bar.kind].configure(text=vm.bar_caption(bar, self.app.lang))
        if fb.ok:
            self.err.configure(text=self.tr("limits.ok"), fg=GREEN)
        else:
            self.err.configure(fg=RED, text="\n".join(
                i.message(self.app.lang) for i in fb.issues))

    def _step_review(self):
        b, w = self.body, self.wiz
        grid = tk.Frame(b, bg=PANEL)
        grid.pack(fill="x")
        iso = w.source_kind == vm.SRC_ISO
        rows = [("gui.wiz.name", w.name),
                ("gui.wiz.iso" if iso else "gui.wiz.import", w.path),
                ("gui.wiz.vcpus", str(vm.parse_int(w.vcpus))),
                ("gui.wiz.ram", vm.format_ram(vm.parse_int(w.ram_mib) or 0)),
                ("gui.wiz.disk", self.tr("gui.wiz.disk_fixed") if w.fixed_disk
                 else "%s GiB" % vm.parse_int(w.disk_gib)),
                ("gui.wiz.uefi", self.tr("gui.yes" if w.uefi else "gui.no")),
                ("gui.conn", self.app.conn_text)]
        if iso and w.sha256:
            rows.insert(2, ("gui.wiz.sha256", w.sha256))
        for r, (k, v) in enumerate(rows):
            tk.Label(grid, text=self.tr(k), bg=PANEL, fg=MUTED, font=FONT).grid(
                row=r, column=0, sticky="nw", padx=(0, 12), pady=2)
            tk.Label(grid, text=v, bg=PANEL, fg=TEXT, font=FONT, wraplength=380,
                     justify="left").grid(row=r, column=1, sticky="w", pady=2)
        self.err = tk.Label(b, text=w.error or "", bg=PANEL, fg=RED, font=FONT,
                            wraplength=500, justify="left", anchor="w")
        self.err.pack(fill="x", pady=8)

    def _step_create(self):
        self.msg = tk.Label(self.body, text=self.tr("gui.wiz.creating"), bg=PANEL, fg=TEXT,
                            font=FONT)
        self.msg.pack(pady=(40, 10))
        self.prog = ttk.Progressbar(self.body, mode="indeterminate", length=320)
        self.prog.pack()
        self.prog.start(12)

    # -- navigation -------------------------------------------------
    def _back(self):
        self._sync()
        if self.wiz.back():
            self._render()

    def _next(self):
        w = self.wiz
        if w.step == vm.STEP_CREATE:
            return self._close()
        self._sync()
        if w.step == vm.STEP_REVIEW:
            try:
                req = w.request()
            except ValueError as e:
                w.error = vm.describe_error(e, self.app.lang)
                return self._render()
            w.next()
            self._render()
            self.app.submit(lambda: req.apply(self.app.backend),
                            lambda _r: self._created(req), self._failed)
        elif w.next():
            self.touched = False
            self._render()

    def _created(self, req):
        if not self.winfo_exists():
            return
        self.wiz.mark_done()
        self.created = req.name
        self.prog.stop()
        self.prog.pack_forget()
        self.msg.configure(text=self.tr("ok.created", name=req.name), fg=GREEN)
        self._update_state()

    def _failed(self, exc):
        if not self.winfo_exists():
            return
        self.wiz.mark_failed(vm.describe_error(exc, self.app.lang))
        self._render()


# --------------------------------------------------------------------- app

class App(tk.Tk if tk else object):  # type: ignore[misc]
    def __init__(self, backend: be.Backend, conn_uri: str, demo: bool = False,
                 lang: Optional[str] = None, host: Optional[limits.HostInfo] = None,
                 env_factory: Optional[Callable[[], doctor.DoctorEnv]] = None,
                 which: Callable[[str], Optional[str]] = shutil.which,
                 popen=subprocess.Popen):
        super().__init__()
        self.backend, self.conn_uri, self.demo = backend, conn_uri, demo
        self.lang = lang if lang in i18n.LANGS else vm.default_lang()
        self._host = host
        self.which = (lambda _n: None) if demo else which
        self.popen = popen
        self.env_factory = env_factory or (demo_doctor_env if demo else doctor.real_env)
        # In demo mode the "installer" is a recorder: nothing is ever executed.
        self.install_runner = RecordingRunner(default=Result(("x",), 0)) if demo else Runner()
        self.vms: List[be.VMInfo] = []
        self.selected: Optional[str] = None
        self.detail: Optional[dict] = None
        self.list_error: Optional[str] = None
        self.report = None
        self.view = "vms"
        self.status_text = ""
        self.action_btns: dict = {}
        self._q: "queue.Queue" = queue.Queue()
        self._lock = threading.Lock()
        self._pending = 0
        self._closed = False
        self._after_id = None
        self.title("Linux VM Studio")
        self.geometry("1100x700")
        self.minsize(900, 600)
        self.configure(bg=BG)
        self._style()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        self._pump()
        self.refresh()

    # -- i18n / theme -----------------------------------------------
    def tr(self, key, **kw):
        return i18n.t(key, self.lang, **kw)

    @property
    def conn_text(self) -> str:
        return self.tr("gui.conn.demo") if self.demo else self.conn_uri

    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        self.option_add("*TCombobox*Listbox.background", BG)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", VIOLET)
        st.configure(".", background=PANEL, foreground=TEXT, bordercolor=BORDER,
                     lightcolor=PANEL, darkcolor=PANEL, troughcolor=BG, font=FONT,
                     focuscolor=ACCENT)
        st.configure("TButton", background=RAISED, foreground=TEXT, bordercolor=BORDER,
                     padding=(12, 5), relief="flat")
        st.map("TButton", background=[("disabled", PANEL), ("active", BORDER)],
               foreground=[("disabled", "#484f58")])
        st.configure("Accent.TButton", background=ACCENT, foreground="#04111a",
                     bordercolor=ACCENT)
        st.map("Accent.TButton", background=[("disabled", RAISED), ("active", "#67e8f9")],
               foreground=[("disabled", "#484f58")])
        st.configure("Danger.TButton", background=PANEL, foreground=RED, bordercolor=RED)
        st.map("Danger.TButton", background=[("active", "#3d1418")],
               foreground=[("disabled", "#484f58")], bordercolor=[("disabled", BORDER)])
        st.configure("Nav.TButton", background=PANEL, foreground=MUTED, anchor="w",
                     padding=(14, 8), borderwidth=0)
        st.map("Nav.TButton", background=[("active", RAISED)])
        st.configure("NavActive.TButton", background=RAISED, foreground=ACCENT, anchor="w",
                     padding=(14, 8), borderwidth=0)
        st.configure("TEntry", fieldbackground=BG, foreground=TEXT, insertcolor=TEXT,
                     bordercolor=BORDER, padding=4)
        st.configure("TCombobox", fieldbackground=BG, background=RAISED, foreground=TEXT,
                     arrowcolor=TEXT, bordercolor=BORDER, selectbackground=BG,
                     selectforeground=TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", BG)])
        for w in ("TCheckbutton", "TRadiobutton"):
            st.configure(w, background=PANEL, foreground=TEXT, indicatorcolor=BG)
            st.map(w, background=[("active", PANEL)], indicatorcolor=[("selected", ACCENT)])
        st.configure("Vertical.TScrollbar", background=RAISED, troughcolor=PANEL,
                     bordercolor=PANEL, arrowcolor=MUTED)
        st.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=RAISED,
                     bordercolor=BORDER)

    # -- layout -----------------------------------------------------
    def _build(self):
        for c in self.winfo_children():
            c.destroy()
        side = tk.Frame(self, bg=PANEL, width=230, highlightthickness=1,
                        highlightbackground=BORDER)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        head = tk.Frame(side, bg=PANEL)
        head.pack(fill="x", padx=14, pady=(16, 14))
        logo = tk.Canvas(head, width=44, height=44, bg=PANEL, highlightthickness=0)
        logo.pack(side="left")
        draw_logo(logo)
        tk.Label(head, text="VM Studio", bg=PANEL, fg=TEXT,
                 font=("TkDefaultFont", 14, "bold")).pack(side="left", padx=10)
        self.nav = {}
        for key, label in (("vms", "gui.nav.vms"), ("doctor", "gui.nav.doctor")):
            b = ttk.Button(side, text=self.tr(label), command=lambda k=key: self._show(k))
            b.pack(fill="x", padx=8, pady=1)
            self.nav[key] = b
        bottom = tk.Frame(side, bg=PANEL)
        bottom.pack(side="bottom", fill="x", padx=14, pady=14)
        tk.Label(bottom, text=self.tr("gui.conn"), bg=PANEL, fg=MUTED, font=FONT).pack(anchor="w")
        tk.Label(bottom, text=self.conn_text, bg=PANEL, fg=ACCENT, font=FONT_M,
                 wraplength=190, justify="left").pack(anchor="w", pady=(0, 12))
        tk.Label(bottom, text=self.tr("gui.language"), bg=PANEL, fg=MUTED,
                 font=FONT).pack(anchor="w")
        lr = tk.Frame(bottom, bg=PANEL)
        lr.pack(anchor="w", pady=4)
        for code in i18n.LANGS:
            ttk.Button(lr, text=code.upper(), width=4,
                       style="Accent.TButton" if code == self.lang else "TButton",
                       command=lambda c=code: self.set_lang(c)).pack(side="left", padx=(0, 4))
        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        status = tk.Frame(main, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        status.pack(side="bottom", fill="x")
        self.status = tk.Label(status, text=self.status_text, bg=PANEL, fg=MUTED, font=FONT,
                               anchor="w")
        self.status.pack(side="left", padx=10, pady=4)
        self.busy_bar = ttk.Progressbar(status, mode="indeterminate", length=100)
        self.pages = {"vms": self._build_vms(main), "doctor": self._build_doctor(main)}
        self._show(self.view)
        self._render_list()
        self._render_detail()
        self._render_doctor()

    def _show(self, view):
        self.view = view
        for k, f in self.pages.items():
            f.pack_forget()
            self.nav[k].configure(style="NavActive.TButton" if k == view else "Nav.TButton")
        self.pages[view].pack(fill="both", expand=True, padx=16, pady=16)
        if view == "doctor" and self.report is None and self.idle():
            self.run_doctor()

    def _build_vms(self, parent):
        page = tk.Frame(parent, bg=BG)
        left = tk.Frame(page, bg=PANEL, width=330, highlightthickness=1,
                        highlightbackground=BORDER)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        top = tk.Frame(left, bg=PANEL)
        top.pack(fill="x", padx=12, pady=12)
        tk.Label(top, text=self.tr("gui.nav.vms"), bg=PANEL, fg=TEXT, font=FONT_B).pack(side="left")
        self.b_new = ttk.Button(top, text=self.tr("gui.btn.new_vm"), style="Accent.TButton",
                                command=self.new_vm)
        self.b_new.pack(side="right")
        self.b_refresh = ttk.Button(top, text="\u21bb", width=3, command=self.refresh)
        self.b_refresh.pack(side="right", padx=6)
        self.list = ScrollFrame(left)
        self.list.pack(fill="both", expand=True)
        self.detail_frame = tk.Frame(page, bg=PANEL, highlightthickness=1,
                                     highlightbackground=BORDER)
        self.detail_frame.pack(side="left", fill="both", expand=True, padx=(16, 0))
        return page

    def _build_doctor(self, parent):
        page = tk.Frame(parent, bg=BG)
        box = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True)
        top = tk.Frame(box, bg=PANEL)
        top.pack(fill="x", padx=16, pady=14)
        tk.Label(top, text=self.tr("gui.nav.doctor"), bg=PANEL, fg=TEXT,
                 font=FONT_H).pack(side="left")
        if self.demo:
            tk.Label(top, text=self.tr("gui.doctor.demo"), bg=PANEL, fg=AMBER,
                     font=FONT).pack(side="left", padx=12)
        self.b_install = ttk.Button(top, text=self.tr("gui.doctor.install"),
                                    style="Danger.TButton", command=self.install_consent,
                                    state="disabled")
        self.b_install.pack(side="right")
        self.b_run = ttk.Button(top, text=self.tr("gui.doctor.run"), command=self.run_doctor)
        self.b_run.pack(side="right", padx=8)
        self.doc_summary = tk.Label(box, text="", bg=PANEL, fg=MUTED, font=FONT_B, anchor="w")
        self.doc_summary.pack(fill="x", padx=16)
        self.doc_list = ScrollFrame(box)
        self.doc_list.pack(fill="both", expand=True, padx=8, pady=8)
        return page

    # -- background work --------------------------------------------
    def submit(self, fn, ok=None, err=None):
        """Run fn in a worker thread; ok(result)/err(exc) run on the UI thread."""
        self._pending += 1
        self._busy_changed()

        def work():
            try:
                with self._lock:
                    res = fn()
            except Exception as e:  # reported to the user, never swallowed
                self._q.put((err or self._error, e))
            else:
                self._q.put((ok, res))

        threading.Thread(target=work, daemon=True).start()

    def _pump(self):
        if self._closed:
            return
        try:
            while True:
                cb, val = self._q.get_nowait()
                self._pending -= 1
                try:
                    if cb:
                        cb(val)
                except Exception as e:  # a UI bug must not kill the pump
                    print("gui error: %r" % (e,), file=sys.stderr)
        except queue.Empty:
            pass
        self._busy_changed()
        self._after_id = self.after(40, self._pump)

    def _busy_changed(self):
        busy = self._pending > 0
        if busy and not self.busy_bar.winfo_ismapped():
            self.busy_bar.pack(side="right", padx=10)
            self.busy_bar.start(12)
        elif not busy and self.busy_bar.winfo_ismapped():
            self.busy_bar.stop()
            self.busy_bar.pack_forget()
        self._buttons()

    def idle(self) -> bool:
        return self._pending == 0

    def _error(self, exc):
        msg = vm.describe_error(exc, self.lang)
        self.set_status(msg, RED)
        Info(self, self.tr("gui.error"), msg).show()

    def set_status(self, text, color=MUTED):
        self.status_text = text
        self.status.configure(text=text, fg=color)

    def _quit(self):
        self._closed = True
        if self._after_id:
            self.after_cancel(self._after_id)
        self.destroy()

    # -- language -----------------------------------------------------
    def set_lang(self, lang):
        if lang == self.lang or lang not in i18n.LANGS:
            return
        self.lang = lang
        self.status_text = ""
        self._build()
        if self.report is not None:
            self.run_doctor()  # messages are translated when produced

    # -- VM list ------------------------------------------------------
    def refresh(self):
        self.submit(self.backend.list_vms, self._on_vms, self._on_list_error)

    def _on_list_error(self, exc):
        self.vms, self.list_error = [], vm.describe_error(exc, self.lang)
        self.selected, self.detail = None, None
        self._render_list()
        self._render_detail()
        self.set_status(self.list_error, RED)

    def _on_vms(self, vms):
        self.vms, self.list_error = list(vms), None
        if self.selected not in [v.name for v in self.vms]:
            self.selected = self.vms[0].name if self.vms else None
        self._render_list()
        self._load_detail()

    def _render_list(self):
        for c in self.list.inner.winfo_children():
            c.destroy()
        if not self.vms:
            tk.Label(self.list.inner, text=self.list_error or self.tr("gui.vm.none"),
                     bg=PANEL, fg=RED if self.list_error else MUTED, font=FONT,
                     wraplength=280, justify="left").pack(padx=14, pady=20, anchor="w")
            return
        for v in self.vms:
            row = vm.format_vm_row(v, self.lang)
            sel = v.name == self.selected
            bg = RAISED if sel else PANEL
            card = tk.Frame(self.list.inner, bg=bg, highlightthickness=1,
                            highlightbackground=ACCENT if sel else BORDER, cursor="hand2")
            card.pack(fill="x", padx=10, pady=4)
            top = tk.Frame(card, bg=bg)
            top.pack(fill="x", padx=10, pady=(8, 2))
            tk.Label(top, text=row.name, bg=bg, fg=TEXT, font=FONT_B).pack(side="left")
            pbg, pfg = PILL_COLORS[row.pill_role]
            tk.Label(top, text=row.pill_label, bg=pbg, fg=pfg,
                     font=("TkDefaultFont", 9, "bold"), padx=8, pady=1).pack(side="right")
            tk.Label(card, text=row.summary, bg=bg, fg=MUTED, font=FONT, anchor="w").pack(
                fill="x", padx=10, pady=(0, 8))
            self._bind_click(card, v.name)

    def _bind_click(self, widget, name):
        widget.bind("<Button-1>", lambda _e: self.select(name))
        for c in widget.winfo_children():
            self._bind_click(c, name)

    def select(self, name):
        self.selected = name
        self._render_list()
        self._load_detail()

    # -- detail ---------------------------------------------------------
    def _current(self) -> Optional[be.VMInfo]:
        return next((v for v in self.vms if v.name == self.selected), None)

    def _load_detail(self):
        self.detail = None
        self._render_detail()
        name = self.selected
        if not name:
            return

        def work():
            out = {"name": name, "disk_gib": None, "snapshots": []}
            try:
                out["disk_gib"] = int(self.backend.disk_info(name).virtual_gib)
            except be.BackendError:
                pass  # e.g. a VM without a file-backed disk
            try:
                out["snapshots"] = self.backend.snapshot_list(name)
            except be.BackendError:
                pass
            return out

        def done(res):
            if res["name"] == self.selected:
                self.detail = res
                self._render_detail()

        self.submit(work, done, lambda _e: None)

    def _host_info(self) -> Optional[limits.HostInfo]:
        if self._host is None:
            try:
                self._host = self.backend.host_info()
            except be.BackendError as e:
                self.set_status(e.message(self.lang), RED)
        return self._host

    def _render_detail(self):
        f = self.detail_frame
        for c in f.winfo_children():
            c.destroy()
        self.action_btns = {}
        v = self._current()
        if v is None:
            tk.Label(f, text=self.tr("gui.vm.select"), bg=PANEL, fg=MUTED, font=FONT).pack(
                expand=True)
            return
        row = vm.format_vm_row(v, self.lang)
        head = tk.Frame(f, bg=PANEL)
        head.pack(fill="x", padx=20, pady=(18, 4))
        tk.Label(head, text=v.name, bg=PANEL, fg=TEXT, font=FONT_H).pack(side="left")
        pbg, pfg = PILL_COLORS[row.pill_role]
        tk.Label(head, text=row.pill_label, bg=pbg, fg=pfg, font=FONT_B, padx=10,
                 pady=2).pack(side="left", padx=12)
        host = self._host_info()
        disk = self.detail["disk_gib"] if self.detail else None
        grid = tk.Frame(f, bg=PANEL)
        grid.pack(fill="x", padx=20, pady=14)
        grid.columnconfigure(1, weight=1)
        if host:
            for r, bar in enumerate(vm.resource_bars(v.vcpus, v.ram_mib, disk, host)):
                tk.Label(grid, text=self.tr("gui.bar." + bar.kind), bg=PANEL, fg=TEXT,
                         font=FONT_B, width=7, anchor="w").grid(row=r, column=0, pady=6)
                b = Bar(grid, height=12)
                b.grid(row=r, column=1, sticky="ew", padx=10)
                b.set(bar.fraction, BAR_COLORS[bar.level])
                cap = vm.bar_caption(bar, self.lang)
                if bar.kind == "disk" and disk is None:
                    cap = self.tr("gui.bar.disk_unknown")
                tk.Label(grid, text=cap, bg=PANEL, fg=MUTED, font=FONT, width=30,
                         anchor="w").grid(row=r, column=2)
        snaps = self.detail["snapshots"] if self.detail else []
        tk.Label(f, text=self.tr("gui.vm.snapshots", n=len(snaps),
                                 names=", ".join(snaps) if snaps else "-"),
                 bg=PANEL, fg=MUTED, font=FONT, anchor="w", wraplength=520,
                 justify="left").pack(fill="x", padx=20)
        btns = tk.Frame(f, bg=PANEL)
        btns.pack(fill="x", padx=20, pady=20)
        specs = (("start", self.start, "Accent.TButton"), ("stop", self.stop, "TButton"),
                 ("force_stop", self.force_stop, "Danger.TButton"),
                 ("snapshot", self.snapshot, "TButton"), ("restore", self.restore, "TButton"),
                 ("console", self.console, "TButton"),
                 ("delete", self.delete, "Danger.TButton"))
        for i, (key, cmd, style) in enumerate(specs):
            b = ttk.Button(btns, text=self.tr("gui.btn." + key), style=style, command=cmd)
            b.grid(row=i // 3, column=i % 3, padx=(0, 8), pady=4, sticky="w")
            self.action_btns[key] = b
        self._buttons()

    def _buttons(self):
        idle = self.idle()
        for n in ("b_new", "b_refresh", "b_run"):
            b = getattr(self, n, None)
            if b is not None and b.winfo_exists():
                b.configure(state="normal" if idle else "disabled")
        v = self._current()
        allowed = vm.vm_actions(v.state) if v else {}
        for key, b in self.action_btns.items():
            if b.winfo_exists():
                b.configure(state="normal" if idle and allowed.get(key) else "disabled")

    # -- VM actions -------------------------------------------------------
    def _op(self, fn, ok_key, **params):
        def done(_r):
            self.set_status(self.tr(ok_key, **params), GREEN)
            self.refresh()
        self.submit(fn, done, self._after_error)

    def _after_error(self, exc):
        self.refresh()
        self._error(exc)

    def start(self):
        n = self.selected
        self._op(lambda: self.backend.start(n), "ok.started", name=n)

    def stop(self):
        n = self.selected
        self._op(lambda: self.backend.stop(n), "ok.stopped", name=n)

    def force_stop(self):
        n = self.selected
        c = Confirm(self, self.tr("gui.confirm.force_stop.title"),
                    self.tr("gui.confirm.force_stop.body", name=n),
                    self.tr("gui.btn.force_stop"))
        if c.show():
            self._op(lambda: self.backend.force_stop(n, confirm=True),
                     "ok.force_stopped", name=n)

    def snapshot(self):
        n = self.selected
        default = "snap-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        name = AskText(self, self.tr("gui.btn.snapshot"), self.tr("gui.snap.prompt"),
                       default).show()
        if name:
            self._op(lambda: self.backend.snapshot_create(n, name), "ok.snap_created",
                     name=n, snapshot=name)

    def restore(self):
        n = self.selected
        snaps = self.detail["snapshots"] if self.detail else []
        if not snaps:
            Info(self, self.tr("gui.btn.restore"), self.tr("snap.none")).show()
            return
        snap = Choose(self, self.tr("gui.btn.restore"), self.tr("gui.snap.choose"),
                      snaps).show()
        if not snap:
            return
        c = Confirm(self, self.tr("gui.confirm.restore.title"),
                    self.tr("gui.confirm.restore.body", name=n, snapshot=snap),
                    self.tr("gui.btn.restore"))
        if c.show():
            self._op(lambda: self.backend.snapshot_restore(n, snap, confirm=True),
                     "ok.snap_restored", name=n, snapshot=snap)

    def delete(self):
        n = self.selected
        c = Confirm(self, self.tr("gui.confirm.delete.title"),
                    self.tr("gui.confirm.delete.body", name=n), self.tr("gui.btn.delete"),
                    checkbox=self.tr("gui.confirm.delete.disk"))
        if c.show():
            rm = c.checked
            self._op(lambda: self.backend.delete_vm(n, remove_disk=rm, confirm=True),
                     "ok.deleted", name=n)

    def console(self):
        n = self.selected

        def done(uri):
            plan = vm.console_plan(n, self.conn_uri, uri, self.which)
            if plan.argv:
                try:
                    self.popen(list(plan.argv), stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
                except OSError as e:
                    Info(self, self.tr("gui.error"), str(e)).show()
                    return
                self.set_status(self.tr("gui.console.opened", viewer=plan.argv[0]), GREEN)
            elif plan.display_uri:
                Info(self, self.tr("gui.btn.console"), self.tr("gui.console.no_viewer"),
                     plan.display_uri, copy=True).show()
            else:
                Info(self, self.tr("gui.btn.console"), self.tr("gui.console.no_uri")).show()

        self.submit(lambda: self.backend.display_uri(n), done)

    # -- wizard -------------------------------------------------------------
    def new_vm(self):
        host = self._host_info()
        if host is None:
            return
        wiz = vm.Wizard(host, existing_names=tuple(v.name for v in self.vms))
        created = WizardWindow(self, wiz).show()
        if created:
            self.selected = created
            self.set_status(self.tr("ok.created", name=created), GREEN)
            self.refresh()

    # -- doctor ---------------------------------------------------------------
    def run_doctor(self):
        lang = self.lang
        self.submit(lambda: doctor.run_doctor(self.env_factory(), lang),
                    self._on_report, self._error)

    def _on_report(self, report):
        self.report = report
        self._render_doctor()

    def _render_doctor(self):
        for c in self.doc_list.inner.winfo_children():
            c.destroy()
        rep = self.report
        if rep is None:
            self.doc_summary.configure(text=self.tr("gui.doctor.not_run"), fg=MUTED)
            self.b_install.configure(state="disabled")
            return
        lvl = vm.doctor_summary_level(rep)
        self.doc_summary.configure(text=self.tr("gui.doctor.summary." + lvl),
                                   fg=LEVEL_COLORS[lvl])
        for item in vm.doctor_items(rep):
            row = tk.Frame(self.doc_list.inner, bg=PANEL)
            row.pack(fill="x", padx=8, pady=3)
            dot = tk.Canvas(row, width=16, height=16, bg=PANEL, highlightthickness=0)
            dot.create_oval(3, 3, 13, 13, fill=LEVEL_COLORS[item.level], outline="")
            dot.pack(side="left", padx=(4, 10))
            tk.Label(row, text=item.message, bg=PANEL, fg=TEXT, font=FONT, wraplength=520,
                     justify="left", anchor="w").pack(side="left", fill="x", expand=True)
            if item.fix:
                ttk.Button(row, text=self.tr("gui.doctor.show_fix"),
                           command=lambda i=item: self.show_fix(i)).pack(side="right", padx=6)
        model = vm.ConsentDialog.from_report(rep, self.which)
        self.b_install.configure(state="normal" if model else "disabled")

    def show_fix(self, item):
        Info(self, self.tr("gui.doctor.fix_title"), self.tr("gui.doctor.fix_note"),
             item.fix, copy=True).show()

    def install_consent(self):
        model = vm.ConsentDialog.from_report(self.report, self.which)
        if model is None:
            return
        if ConsentWindow(self, model).show() != vm.ACTION_INSTALL:
            return
        self.set_status(self.tr("gui.consent.running"), AMBER)

        def done(out):
            if out.status == "done":
                msg = self.tr("deps.done")
                if self.demo:
                    msg += " " + self.tr("gui.consent.demo")
                self.set_status(msg, GREEN)
                self.run_doctor()
            else:
                code = out.result.returncode if out.result else 1
                self.set_status(self.tr("deps.failed", code=code), RED)

        self.submit(lambda: model.run(self.install_runner), done, self._error)


# ------------------------------------------------------------------- entry

def run(demo: bool = False, uri: str = be.DEFAULT_URI, lang: Optional[str] = None) -> int:
    if not tk_available():
        print(NO_TK_MESSAGE % TK_ERROR, file=sys.stderr)
        return 2
    try:
        backend = be.FakeBackend.demo() if demo else be.LibvirtBackend(uri=uri)
    except be.BackendError as e:
        print(e.message(lang or vm.default_lang()), file=sys.stderr)
        return 2
    try:
        app = App(backend, uri, demo=demo, lang=lang)
    except tk.TclError as e:  # for example: no display
        print("Cannot open a window: %s\nUse the CLI instead: python -m vmstudio --help"
              % e, file=sys.stderr)
        return 2
    app.mainloop()
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="vm-studio", description="Linux VM Studio (GUI)")
    p.add_argument("--demo", action="store_true",
                   help="use an in-memory backend with fake VMs (touches nothing)")
    p.add_argument("--uri", default=be.DEFAULT_URI, help="libvirt URI (default: %(default)s)")
    p.add_argument("--lang", choices=i18n.LANGS, default=None,
                   help="interface language (default: from LANG)")
    args = p.parse_args(argv)
    return run(args.demo, args.uri, args.lang)


if __name__ == "__main__":
    sys.exit(main())
