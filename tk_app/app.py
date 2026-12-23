"""FaceAuth - Face Recognition Attendance System, Tkinter version."""
import calendar
import ctypes
import logging
import os
import queue
import sys
import threading
import time
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

from . import services
from .camera import Camera
from .widgets import (
    BG, BLUE, BORDER, CARD, FONT, GREEN, HOVER, MUTED, RED, SIDEBAR, TEXT,
    YELLOW, Field, ScrollFrame, add_row, button, card, entry, label, photo, px, setup_theme, table,
)

logger = logging.getLogger(__name__)

SCAN_INTERVAL_MS = 2000   # one frame every 2 seconds, like the web page
PREVIEW_INTERVAL_MS = 33


class App(tk.Tk):
    NAV = [  # text, Segoe MDL2 icon, page
        ("Dashboard", "\uE80F", "DashboardPage"),
        ("Students", "\uE716", "StudentsPage"),
        ("Register Student", "\uE8FA", "RegisterPage"),
        ("Mark Attendance", "\uE714", "AttendancePage"),
        ("Calendar", "\uE787", "CalendarPage"),
        ("History", "\uE81C", "HistoryPage"),
    ]

    def __init__(self):
        super().__init__()
        self.title("FaceAuth - Attendance System")
        setup_theme(self)
        w = min(px(1280), self.winfo_screenwidth() - 40)
        h = min(px(800), self.winfo_screenheight() - 90)
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth() - w) // 2}+10")
        self.minsize(min(px(1080), w), min(px(660), h))
        self.camera_index = 0
        self.page = None
        self.user = None
        self._results = queue.Queue()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind_all("<MouseWheel>", self._wheel)
        self.bind_all("<Button-4>", self._wheel)
        self.bind_all("<Button-5>", self._wheel)
        self._poll()
        self.show_login()

    # ── Background work ──
    def run_bg(self, work, done):
        """Run work() in a thread, then done(result, error) in the window's thread."""
        def target():
            result = error = None
            try:
                result = work()
            except Exception as e:
                logger.exception("Background task failed")
                error = e
            finally:
                services.close_thread_connection()
            self._results.put((done, result, error))
        threading.Thread(target=target).start()

    def _poll(self):
        while True:
            try:
                done, result, error = self._results.get_nowait()
            except queue.Empty:
                break
            try:
                done(result, error)
            except Exception:
                self.report_callback_exception(*sys.exc_info())
        self.after(30, self._poll)

    def report_callback_exception(self, exc, val, tb):
        logger.error("Unexpected error", exc_info=(exc, val, tb))
        messagebox.showerror("Error", f"{exc.__name__}: {val}")

    def _wheel(self, event):
        w = self.winfo_containing(event.x_root, event.y_root)
        while w is not None:
            if isinstance(w, (ttk.Treeview, tk.Listbox)):
                return
            if isinstance(w, ScrollFrame):
                up = event.num == 4 or event.delta > 0
                w.wheel(-3 if up else 3)
                return
            w = w.master

    # ── Login / layout ──
    def _clear(self):
        if self.page:
            self.page.on_leave()
            self.page = None
        for child in self.winfo_children():
            child.destroy()

    def show_login(self):
        self._clear()
        self.user = None
        LoginView(self).pack(fill="both", expand=True)

    def show_main(self, user):
        self._clear()
        self.user = user
        side = tk.Frame(self, bg=SIDEBAR, width=px(230))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "FaceAuth", 20, bold=True, color=BLUE).pack(
            fill="x", padx=px(22), pady=(px(26), px(22)))

        has_icons = "Segoe MDL2 Assets" in self.tk.call("font", "families")
        self.nav = {}
        for text, icon, page in self.NAV:
            row = tk.Frame(side, bg=SIDEBAR, cursor="hand2")
            row.pack(fill="x", padx=px(12), pady=px(2))
            parts = [row]
            if has_icons:
                ic = tk.Label(row, text=icon, bg=SIDEBAR, fg=MUTED, font=("Segoe MDL2 Assets", 12))
                ic.pack(side="left", padx=(px(12), 0), pady=px(10))
                parts.append(ic)
            lb = label(row, text, 11, color=MUTED)
            lb.pack(side="left", padx=px(12), pady=px(9))
            parts.append(lb)
            for w in parts:
                w.bind("<Button-1>", lambda e, p=page: self.show(p))
            self.nav[page] = parts

        foot = tk.Frame(side, bg=SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=px(18), pady=px(18))
        button(foot, "Logout", self.show_login).pack(side="right")
        label(foot, user.username, 11, bold=True).pack(side="left", fill="x")

        main = tk.Frame(self, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        label(main, f"{date.today():%A, %B} {date.today().day}, {date.today().year}", 10,
              color=MUTED, anchor="e").pack(fill="x", padx=px(26), pady=(px(12), 0))
        self.flash_bar = label(main, "", 10, bold=True, padx=px(14), pady=px(8))
        self._flash_job = None
        self.holder = tk.Frame(main, bg=BG)
        self.holder.pack(fill="both", expand=True, padx=px(26), pady=(px(4), px(18)))
        self.show("DashboardPage")

    def show(self, page, **kw):
        if self.page:
            self.page.on_leave()
            self.page.destroy()
        active = "StudentsPage" if page in ("ProfilePage", "EditPage") else page
        for name, parts in self.nav.items():
            on = name == active
            for w in parts:
                w.configure(bg=HOVER if on else SIDEBAR)
            for w in parts[1:]:
                w.configure(fg=BLUE if on else MUTED)
        self.page = PAGES[page](self, self.holder, **kw)
        self.page.pack(fill="both", expand=True)

    def flash(self, text, color=GREEN):
        if self._flash_job:
            self.after_cancel(self._flash_job)
        self.flash_bar.configure(text=text, bg=color, fg="#06121c")
        self.flash_bar.pack(fill="x", padx=px(26), pady=(px(6), 0), before=self.holder)
        self._flash_job = self.after(5000, self._hide_flash)

    def _hide_flash(self):
        self._flash_job = None
        if self.flash_bar.winfo_exists():
            self.flash_bar.pack_forget()

    def export(self, kind, **filters):
        path = filedialog.asksaveasfilename(
            parent=self, title=f"Save {kind.upper()} report", defaultextension=f".{kind}",
            initialfile=f"attendance_report.{kind}", filetypes=[(kind.upper(), f"*.{kind}")])
        if not path:
            return
        save = services.export_csv if kind == "csv" else services.export_pdf
        try:
            save(path, **filters)
        except OSError as e:
            messagebox.showerror("Export failed", f"The report could not be saved.\n\n{e}")
            return
        self.flash(f"Report saved: {path}")

    def close(self):
        if self.page:
            self.page.on_leave()
        self.destroy()


class LoginView(tk.Frame):
    def __init__(self, app):
        super().__init__(app, bg=BG)
        self.app = app
        box = card(self, pad=32)
        box.place(relx=0.5, rely=0.45, anchor="center", width=px(420))
        label(box, "FaceAuth", 24, bold=True, color=BLUE, anchor="center").pack(fill="x")
        label(box, "Face Recognition Attendance System", 10, color=MUTED,
              anchor="center").pack(fill="x", pady=(0, px(20)))
        self.username = Field(box, "Username")
        self.password = Field(box, "Password", show="\u2022")
        self.submit = button(box, "Sign In", self.sign_in, "primary", big=True)
        self.submit.pack(fill="x", pady=(px(6), 0))
        self.message = label(box, "", 10, color=RED, anchor="center", justify="center",
                             wraplength=px(340))
        self.message.pack(fill="x", pady=(px(12), 0))
        if not services.has_users():
            self.message.configure(text="No account exists yet. Create one with:\n"
                                        "python manage.py createsuperuser")
        self.password.entry.bind("<Return>", lambda e: self.sign_in())
        self.username.entry.bind("<Return>", lambda e: self.password.entry.focus_set())
        self.username.entry.focus_set()

    def sign_in(self):
        if self.submit["state"] == "disabled":
            return
        username, password = self.username.get(), self.password.get()
        self.submit.configure(state="disabled", text="Signing in...")
        self.app.run_bg(lambda: services.login(username, password), self.signed_in)

    def signed_in(self, user, error):
        if not self.winfo_exists():
            return
        if user:
            self.app.show_main(user)
            return
        self.submit.configure(state="normal", text="Sign In")
        self.message.configure(text=str(error) if error else "Invalid username or password.")


class Page(tk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent, bg=BG)
        self.app = app

    def header(self, title, subtitle=""):
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", pady=(px(4), px(14)))
        left = tk.Frame(bar, bg=BG)
        left.pack(side="left")
        label(left, title, 20, bold=True).pack(anchor="w")
        if subtitle:
            label(left, subtitle, 10, color=MUTED).pack(anchor="w")
        return bar

    def on_leave(self):
        """Called before the page is removed."""


# ── Dashboard ─────────────────────────────────────────────────────────────────
class DashboardPage(Page):
    def __init__(self, app, parent):
        super().__init__(app, parent)
        data = services.dashboard()
        bar = self.header("Dashboard Overview", "Welcome back! Here's what's happening today.")
        button(bar, "Mark Attendance", lambda: app.show("AttendancePage"), "primary",
               big=True).pack(side="right")

        scroll = ScrollFrame(self)
        scroll.pack(fill="both", expand=True)
        body = scroll.body

        stats = tk.Frame(body, bg=BG)
        stats.pack(fill="x")
        for i, (text, key, color) in enumerate((
                ("Total Students", "total", BLUE), ("Present Today", "present", GREEN),
                ("Late Today", "late", YELLOW), ("Absent Today", "absent", RED))):
            stats.columnconfigure(i, weight=1, uniform="s")
            c = card(stats)
            c.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(12), 0))
            label(c, text, 10, color=MUTED).pack(fill="x")
            label(c, data[key], 24, bold=True, color=color).pack(fill="x")

        mid = tk.Frame(body, bg=BG)
        mid.pack(fill="x", pady=px(14))
        mid.columnconfigure(0, weight=3)
        mid.columnconfigure(1, weight=1)
        c = card(mid, "Attendance Trend (Last 7 Days)")
        c.grid(row=0, column=0, sticky="nsew")
        chart = tk.Canvas(c, bg=CARD, highlightthickness=0, height=px(210), width=px(300))
        chart.pack(fill="both", expand=True)
        chart.bind("<Configure>", lambda e: draw_trend(chart, data["labels"], data["counts"]))

        c = card(mid, "Quick Actions")
        c.grid(row=0, column=1, sticky="nsew", padx=(px(12), 0))
        for text, action in (
                ("Add Student", lambda: app.show("RegisterPage")),
                ("View All Students", lambda: app.show("StudentsPage")),
                ("Calendar", lambda: app.show("CalendarPage")),
                ("PDF Report", lambda: app.export("pdf"))):
            button(c, text, action).pack(fill="x", pady=(0, px(8)), ipady=px(3))

        c = card(body)
        c.pack(fill="x")
        top = tk.Frame(c, bg=CARD)
        top.pack(fill="x", pady=(0, px(10)))
        label(top, "Recent Activity", 13, bold=True).pack(side="left")
        button(top, "View History", lambda: app.show("HistoryPage")).pack(side="right")
        if data["recent"]:
            tree = table(c, [("Student", 200), ("ID", 150), ("Date", 110), ("Time", 100),
                             ("Status", 100), ("Confidence", 100)], height=len(data["recent"]),
                         on_open=lambda pk: app.show("ProfilePage", pk=pk))
            for r in data["recent"]:
                add_row(tree, (r.student.name, r.student.student_id, r.date,
                               f"{r.time_in:%H:%M:%S}", r.status, f"{r.confidence_score:.2%}"),
                        r.status, r.student_id)
        else:
            label(c, "No attendance records yet.", color=MUTED, anchor="center").pack(fill="x")


def draw_trend(cv, labels, counts):
    cv.delete("all")
    w, h = cv.winfo_width(), cv.winfo_height()
    left, right, top, bottom = px(34), w - px(24), px(14), h - px(28)
    top_value = max(max(counts), 4)
    step = -(-top_value // 4)
    top_value = step * 4
    for i in range(5):
        y = bottom - (bottom - top) * i / 4
        cv.create_line(left, y, right, y, fill=BORDER)
        cv.create_text(left - px(8), y, text=step * i, fill=MUTED, anchor="e", font=(FONT, 9))
    pts = [(left + px(16) + (right - left - px(32)) * i / (len(counts) - 1),
            bottom - (bottom - top) * n / top_value) for i, n in enumerate(counts)]
    cv.create_polygon([(pts[0][0], bottom), *pts, (pts[-1][0], bottom)], fill="#12304a", outline="")
    cv.create_line(pts, fill=BLUE, width=px(3))
    for (x, y), text, n in zip(pts, labels, counts):
        r = px(4)
        cv.create_oval(x - r, y - r, x + r, y + r, fill=BLUE, outline="white")
        cv.create_text(x, bottom + px(15), text=text, fill=MUTED, font=(FONT, 9))
        if n:
            cv.create_text(x, y - px(13), text=n, fill=TEXT, font=(FONT, 9, "bold"))


# ── Camera pages ──────────────────────────────────────────────────────────────
class CameraPage(Page):
    """Shared webcam preview for registration and attendance."""

    def build_video(self, parent, height):
        self.camera = None
        self.video = tk.Canvas(parent, bg="black", highlightthickness=0, height=px(height),
                               width=px(320))
        self._image_item = self.video.create_image(0, 0)
        self._scan_line = None

    def camera_picker(self, parent):
        box = tk.Frame(parent, bg=parent["bg"])
        label(box, "Camera", color=MUTED).pack(side="left", padx=(0, px(6)))
        self.picker = ttk.Combobox(box, values=["0", "1", "2", "3"], width=3, state="readonly")
        self.picker.set(str(self.app.camera_index))
        self.picker.pack(side="left")
        return box

    def start_camera(self):
        self.app.camera_index = int(self.picker.get())
        self.picker.configure(state="disabled")
        self.camera = Camera(self.app.camera_index)
        self._preview()

    def stop_camera(self):
        if self.camera:
            self.camera.stop()
            self.camera = None
        self._photo = None
        self.video.itemconfigure(self._image_item, image="")
        self.video.delete("scan")
        self.picker.configure(state="readonly")

    def _preview(self):
        if not self.camera or not self.winfo_exists():
            return
        if self.camera.error:
            message = self.camera.error
            self.camera_failed()
            messagebox.showerror("Camera error", message)
            return
        frame = self.camera.latest()
        if frame is not None:
            w, h = self.video.winfo_width(), self.video.winfo_height()
            scale = min(w / frame.shape[1], h / frame.shape[0])
            size = max(1, int(frame.shape[1] * scale)), max(1, int(frame.shape[0] * scale))
            # Only this preview copy is resized; recognition uses the untouched frame.
            self._photo = ImageTk.PhotoImage(Image.fromarray(cv2.resize(frame, size)))
            self.video.itemconfigure(self._image_item, image=self._photo)
            self.video.coords(self._image_item, w // 2, h // 2)
            self.on_preview(w, h, size)
        self.after(PREVIEW_INTERVAL_MS, self._preview)

    def on_preview(self, w, h, size):
        pass

    def camera_failed(self):
        self.stop_camera()

    def on_leave(self):
        if self.camera:
            self.camera.stop()
            self.camera = None


class RegisterPage(CameraPage):
    def __init__(self, app, parent):
        super().__init__(app, parent)
        self.header("Student Registration")
        self.image_name = self.image_bytes = None
        cols = tk.Frame(self, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure((0, 1), weight=1, uniform="c")
        cols.rowconfigure(0, weight=1)

        form = card(cols, "Registration Form")
        form.grid(row=0, column=0, sticky="nsew")
        self.fields = {"name": Field(form, "Full Name"), "student_id": Field(form, "Student ID"),
                       "email": Field(form, "Email")}
        label(form, "Face Image", color=MUTED).pack(fill="x")
        row = tk.Frame(form, bg=CARD)
        row.pack(fill="x", pady=(px(4), 0))
        button(row, "Choose Photo...", self.choose).pack(side="left")
        self.file_label = label(row, "Upload a clear photo or use the camera.", 9, color=MUTED)
        self.file_label.pack(side="left", padx=px(10))
        self.preview = tk.Label(row, bg=CARD)
        self.preview.pack(side="right")
        self.image_error = label(form, "", 9, color=RED, justify="left", wraplength=px(400))
        self.image_error.pack(fill="x")
        self.submit = button(form, "Complete Registration", self.register, "primary", big=True)
        self.submit.pack(side="bottom", fill="x")

        cam = card(cols, "Webcam Capture")
        cam.grid(row=0, column=1, sticky="nsew", padx=(px(14), 0))
        buttons = tk.Frame(cam, bg=CARD)
        buttons.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.build_video(cam, 340)
        self.video.pack(fill="both", expand=True)
        self.start_btn = button(buttons, "Start Camera", self.toggle_camera)
        self.start_btn.pack(side="left")
        self.capture_btn = button(buttons, "Capture", self.capture, "primary")
        self.capture_btn.configure(state="disabled")
        self.capture_btn.pack(side="left", padx=px(10))
        self.camera_picker(buttons).pack(side="right")

    def toggle_camera(self):
        if self.camera:
            self.camera_failed()
        else:
            self.start_camera()
            self.start_btn.configure(text="Stop Camera")
            self.capture_btn.configure(state="normal")

    def camera_failed(self):
        self.stop_camera()
        self.start_btn.configure(text="Start Camera")
        self.capture_btn.configure(state="disabled")

    def capture(self):
        frame = self.camera.latest() if self.camera else None
        if frame is None:
            return
        ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR),
                               [cv2.IMWRITE_JPEG_QUALITY, 95])
        if ok:
            self.set_image("webcam_capture.jpg", jpg.tobytes(), Image.fromarray(frame))

    def choose(self):
        path = filedialog.askopenfilename(parent=self, title="Choose a face photo", filetypes=[
            ("Images", "*.jpg *.jpeg *.png *.bmp *.webp"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
            with Image.open(path) as im:
                im.load()
                self.set_image(os.path.basename(path), data, im)
        except (OSError, ValueError):
            self.image_error.configure(text="This file could not be read as an image.")

    def set_image(self, name, data, image):
        self.image_name, self.image_bytes = name, data
        thumb = image.convert("RGB")
        thumb.thumbnail((px(120), px(84)))
        self._thumb = ImageTk.PhotoImage(thumb)
        self.preview.configure(image=self._thumb)
        self.file_label.configure(text=name if len(name) < 28 else name[:25] + "...")
        self.image_error.configure(text="")

    def register(self):
        values = {k: f.get() for k, f in self.fields.items()}
        name, data = self.image_name, self.image_bytes
        for field in self.fields.values():
            field.error()
        self.image_error.configure(text="")
        self.submit.configure(state="disabled", text="Processing face...")
        self.app.run_bg(
            lambda: services.register_student(image_name=name, image_bytes=data, **values),
            self.registered)

    def registered(self, result, error):
        if error:
            errors = {"face_image": f"Registration failed: {error}"}
        else:
            student, errors = result
        if not errors:
            if self.app.user:
                self.app.flash(f"Student {student.name} registered successfully!")
            if self.winfo_exists():
                self.app.show("DashboardPage")
            return
        if self.winfo_exists():
            self.submit.configure(state="normal", text="Complete Registration")
            for key, field in self.fields.items():
                field.error(errors.get(key, ""))
            self.image_error.configure(text=errors.get("face_image", ""))


class AttendancePage(CameraPage):
    LOG_COLORS = {"info": BLUE, "success": GREEN, "warning": YELLOW, "danger": RED}

    def __init__(self, app, parent):
        super().__init__(app, parent)
        self.header("Live Attendance Tracking")
        self.busy = False
        self._scan_job = self._popup_job = None
        cols = tk.Frame(self, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=2, uniform="c")
        cols.columnconfigure(1, weight=1, uniform="c")
        cols.rowconfigure(0, weight=1)

        left = card(cols)
        left.grid(row=0, column=0, sticky="nsew")
        controls = tk.Frame(left, bg=CARD)
        controls.pack(side="bottom", fill="x", pady=(px(14), 0))
        self.build_video(left, 420)
        self.video.pack(fill="both", expand=True)
        self.toggle = button(controls, "Start Attendance Session", self.start, "primary", big=True)
        self.toggle.pack(side="left")
        self.camera_picker(controls).pack(side="right")
        self.badge = label(controls, "System Offline", 10, bold=True, color=MUTED)
        self.badge.pack(side="right", padx=px(18))

        self.popup = tk.Frame(self.video, bg=CARD, highlightbackground=GREEN, highlightthickness=2,
                              padx=px(34), pady=px(22))
        label(self.popup, "\u2713", 34, bold=True, color=GREEN, anchor="center").pack(fill="x")
        self.popup_name = label(self.popup, "", 18, bold=True, anchor="center")
        self.popup_name.pack(fill="x")
        label(self.popup, "Attendance marked successfully!", color=MUTED,
              anchor="center").pack(fill="x")
        self.popup_conf = label(self.popup, "", 11, bold=True, color=BLUE, anchor="center")
        self.popup_conf.pack(fill="x", pady=(px(8), 0))

        right = card(cols, "Activity Log")
        right.grid(row=0, column=1, sticky="nsew", padx=(px(14), 0))
        self.log = tk.Text(right, bg=CARD, fg=TEXT, relief="flat", wrap="word", width=10, height=5,
                           highlightthickness=0, font=(FONT, 10), state="disabled", cursor="arrow",
                           spacing3=px(8))
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("time", foreground=MUTED, font=(FONT, 9), spacing3=0)
        for kind, color in self.LOG_COLORS.items():
            self.log.tag_configure(kind, foreground=color)

    def start(self):
        self.start_camera()
        self.toggle.configure(text="Stop Session", command=self.stop)
        self.badge.configure(text="Scanning...", fg=GREEN)
        self.add_log("System started. Scanning for faces...", "info")
        self._scan_job = self.after(SCAN_INTERVAL_MS, self.scan)

    def stop(self):
        if self._scan_job:
            self.after_cancel(self._scan_job)
            self._scan_job = None
        self.stop_camera()
        self.toggle.configure(text="Start Attendance Session", command=self.start)
        self.badge.configure(text="System Offline", fg=MUTED)
        self.add_log("System stopped.", "warning")

    camera_failed = stop

    def scan(self):
        self._scan_job = self.after(SCAN_INTERVAL_MS, self.scan)
        frame = self.camera.latest() if self.camera else None
        if frame is None or self.busy:
            return
        self.busy = True
        self.app.run_bg(lambda: services.process_frame(frame), self.scanned)

    def scanned(self, result, error):
        self.busy = False
        if not self.winfo_exists():
            return
        if error:
            self.add_log(f"Error: {error}", "danger")
        elif result["status"] == "multi_result":
            for r in result["results"]:
                self.show_result(r)
        elif result["status"] == "error":
            self.add_log(result["message"], "danger")

    def show_result(self, r):
        if r["status"] == "success":
            self.add_log(f"Identified: {r['student_name']} ({r['confidence']})", "success")
            self.show_popup(r["student_name"], r["confidence"])
        elif r["status"] == "already_marked":
            self.add_log(f"{r['student_name']}: Attendance already recorded today.", "info")
        elif r["status"] == "warning":
            self.add_log(f"WARNING: {r['student_name']} is deactivated. Attendance blocked.",
                         "warning")
        elif r["status"] == "unknown":
            self.add_log("Unknown face detected.", "danger")

    def show_popup(self, name, confidence):
        if self._popup_job:
            self.after_cancel(self._popup_job)
        self.popup_name.configure(text=name)
        self.popup_conf.configure(text=f"{confidence} Confidence")
        self.popup.place(relx=0.5, rely=0.5, anchor="center")
        self._popup_job = self.after(2000, self.popup.place_forget)

    def add_log(self, message, kind):
        self.log.configure(state="normal")
        self.log.insert("1.0", f"{datetime.now():%I:%M:%S %p}\n", "time", f"{message}\n", kind)
        self.log.delete("400.0", "end")
        self.log.configure(state="disabled")

    def on_preview(self, w, h, size):
        """Moving scan line over the picture."""
        phase = (time.time() % 3) / 3
        phase = 2 * phase if phase < 0.5 else 2 - 2 * phase
        y = (h - size[1]) // 2 + phase * size[1]
        x = (w - size[0]) // 2
        self.video.delete("scan")
        self.video.create_line(x, y, x + size[0], y, fill=BLUE, width=px(2), tags="scan")


# ── Students ──────────────────────────────────────────────────────────────────
class StudentsPage(Page):
    COLUMNS = 4

    def __init__(self, app, parent):
        super().__init__(app, parent)
        bar = self.header("Registered Students", "View and manage all registered students.")
        button(bar, "Register Student", lambda: app.show("RegisterPage"), "primary",
               big=True).pack(side="right")
        students = services.students()
        if not students:
            c = card(self, pad=50)
            c.pack(fill="x")
            label(c, "No Students Registered", 16, bold=True, anchor="center").pack(fill="x")
            label(c, "Start by registering students to track their attendance.", color=MUTED,
                  anchor="center").pack(fill="x")
            return
        scroll = ScrollFrame(self)
        scroll.pack(fill="both", expand=True)
        scroll.body.columnconfigure(tuple(range(self.COLUMNS)), weight=1, uniform="c")
        self.photos = []
        for i, s in enumerate(students):
            c = tk.Frame(scroll.body, bg=CARD, highlightbackground=BORDER, highlightthickness=1,
                         cursor="hand2")
            c.grid(row=i // self.COLUMNS, column=i % self.COLUMNS, sticky="nsew",
                   padx=px(6), pady=px(6))
            img = photo(s.face_image.path, (px(230), px(170)))
            self.photos.append(img)
            tk.Label(c, image=img, bg=HOVER, bd=0).pack(fill="x")
            label(c, s.name, 12, bold=True, wraplength=px(200), justify="left").pack(
                fill="x", padx=px(12), pady=(px(10), 0))
            label(c, f"ID: {s.student_id}", 9, color=MUTED).pack(fill="x", padx=px(12))
            foot = tk.Frame(c, bg=CARD)
            foot.pack(fill="x", padx=px(12), pady=(px(6), px(12)))
            label(foot, f"{s.attendance_count} Days Present", 9, bold=True, color=BLUE).pack(
                side="left")
            if not s.is_active:
                label(foot, "Deactivated", 9, bold=True, color=RED).pack(side="right")
            for w in (c, *c.winfo_children(), *foot.winfo_children()):
                w.bind("<Button-1>", lambda e, pk=s.pk: app.show("ProfilePage", pk=pk))


class ProfilePage(Page):
    def __init__(self, app, parent, pk):
        super().__init__(app, parent)
        self.pk = pk
        data = services.student_profile(pk)
        self.student = s = data["student"]
        bar = self.header(s.name, f"Student ID: {s.student_id}")
        button(bar, "\u2190  All Students", lambda: app.show("StudentsPage")).pack(side="right")

        cols = tk.Frame(self, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1)
        cols.columnconfigure(1, weight=2)
        cols.rowconfigure(0, weight=1)

        left = card(cols)
        left.grid(row=0, column=0, sticky="nsew")
        self.img = photo(s.face_image.path, (px(160), px(160)), circle=True)
        tk.Label(left, image=self.img, bg=CARD).pack()
        label(left, "Active" if s.is_active else "Deactivated", 11, bold=True, anchor="center",
              color=GREEN if s.is_active else RED).pack(fill="x", pady=(px(8), px(12)))
        actions = tk.Frame(left, bg=CARD)
        actions.pack()
        button(actions, "Edit", lambda: app.show("EditPage", pk=pk)).pack(side="left")
        button(actions, "Deactivate" if s.is_active else "Activate", self.toggle).pack(
            side="left", padx=px(8))
        button(actions, "Delete", self.delete, "danger").pack(side="left")

        nums = tk.Frame(left, bg=CARD)
        nums.pack(fill="x", pady=px(18))
        nums.columnconfigure((0, 1), weight=1)
        for i, (value, text) in enumerate(((f"{data['percentage']:.1f}%", "Attendance"),
                                           (data["total_records"], "Total Days"))):
            label(nums, value, 16, bold=True, anchor="center").grid(row=0, column=i, sticky="ew")
            label(nums, text, 9, color=MUTED, anchor="center").grid(row=1, column=i, sticky="ew")
        label(left, "CONTACT DETAILS", 9, bold=True, color=MUTED).pack(fill="x", pady=(0, px(6)))
        label(left, s.email, wraplength=px(300), justify="left").pack(fill="x")
        label(left, f"Registered: {data['registered']:%b %d, %Y}").pack(fill="x")

        right = card(cols, "Attendance History")
        right.grid(row=0, column=1, sticky="nsew", padx=(px(14), 0))
        if data["records"]:
            tree = table(right, [("Date", 120), ("Time In", 110), ("Status", 110),
                                 ("Confidence", 110)])
            for r in data["records"]:
                add_row(tree, (r.date, f"{r.time_in:%H:%M:%S}", r.status,
                               f"{r.confidence_score:.2%}"), r.status, s.pk)
        else:
            label(right, "No records found for this student.", color=MUTED).pack(fill="x")

    def toggle(self):
        s = services.toggle_student(self.pk)
        self.app.show("ProfilePage", pk=self.pk)
        self.app.flash(f"Student {s.name} has been "
                       f"{'activated' if s.is_active else 'deactivated'}.")

    def delete(self):
        s = self.student
        if messagebox.askyesno(
                "Delete Student",
                f"You are about to permanently delete {s.name} (ID: {s.student_id}).\n\n"
                "This will also permanently delete all of their attendance records. "
                "This action cannot be undone.\n\nDelete permanently?",
                icon="warning", default="no", parent=self):
            services.delete_student(self.pk)
            self.app.show("StudentsPage")
            self.app.flash(f"Student {s.name} deleted successfully.")


class EditPage(Page):
    def __init__(self, app, parent, pk):
        super().__init__(app, parent)
        self.pk = pk
        s = services.Student.objects.get(pk=pk)
        self.header("Edit Student", f"Update details for {s.name}.")
        c = card(self, pad=26)
        c.pack(anchor="nw", ipadx=px(40))
        self.fields = {"name": Field(c, "Name", s.name),
                       "student_id": Field(c, "Student ID", s.student_id),
                       "email": Field(c, "Email", s.email)}
        for f in self.fields.values():
            f.entry.configure(width=44)
        row = tk.Frame(c, bg=CARD)
        row.pack(fill="x", pady=(px(8), 0))
        button(row, "Save Changes", self.save, "primary").pack(side="left")
        button(row, "Cancel", lambda: app.show("ProfilePage", pk=pk)).pack(side="left", padx=px(10))

    def save(self):
        values = {k: f.get() for k, f in self.fields.items()}
        errors = services.edit_student(self.pk, **values)
        if errors:
            for key, field in self.fields.items():
                field.error(errors.get(key, ""))
            return
        self.app.show("ProfilePage", pk=self.pk)
        self.app.flash(f"Student {values['name'].strip()} updated successfully.")


# ── Calendar ──────────────────────────────────────────────────────────────────
class CalendarPage(Page):
    def __init__(self, app, parent):
        super().__init__(app, parent)
        self.header("Attendance Calendar", "Track attendance visually across the month.")
        self.day = date.today()
        self.week = False
        c = card(self)
        c.pack(fill="both", expand=True)
        bar = tk.Frame(c, bg=CARD)
        bar.pack(fill="x", pady=(0, px(10)))
        button(bar, "\u2039", lambda: self.move(-1)).pack(side="left")
        button(bar, "\u203A", lambda: self.move(1)).pack(side="left", padx=px(6))
        button(bar, "Today", lambda: self.move(0)).pack(side="left")
        self.week_btn = button(bar, "Week", lambda: self.view(True))
        self.week_btn.pack(side="right")
        self.month_btn = button(bar, "Month", lambda: self.view(False))
        self.month_btn.pack(side="right", padx=px(6))
        self.title = label(bar, "", 15, bold=True, anchor="center")
        self.title.pack(fill="x")
        self.grid_box = tk.Frame(c, bg=BORDER)
        self.grid_box.pack(fill="both", expand=True)
        self.draw()

    def view(self, week):
        self.week = week
        self.draw()

    def move(self, step):
        if step == 0:
            self.day = date.today()
        elif self.week:
            self.day += timedelta(days=7 * step)
        elif step > 0:
            self.day = (self.day.replace(day=28) + timedelta(days=4)).replace(day=1)
        else:
            self.day = (self.day.replace(day=1) - timedelta(days=1)).replace(day=1)
        self.draw()

    def draw(self):
        for w in self.grid_box.winfo_children():
            w.destroy()
        for i in range(8):
            self.grid_box.rowconfigure(i, weight=0, uniform="")
        if self.week:
            start = self.day - timedelta(days=(self.day.weekday() + 1) % 7)  # Sunday
            weeks = [[start + timedelta(days=i) for i in range(7)]]
            self.title.configure(text=f"{weeks[0][0]:%b %d} \u2013 {weeks[0][6]:%b %d, %Y}")
        else:
            weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(self.day.year,
                                                                        self.day.month)
            self.title.configure(text=f"{self.day:%B %Y}")
        limit = 14 if self.week else 2
        events = services.records_between(weeks[0][0], weeks[-1][6])
        for i, name in enumerate(("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")):
            self.grid_box.columnconfigure(i, weight=1, uniform="d")
            label(self.grid_box, name, 9, bold=True, color=MUTED, bg=HOVER, anchor="center",
                  pady=px(4)).grid(row=0, column=i, sticky="nsew", padx=1, pady=1)
        for r, week in enumerate(weeks, 1):
            self.grid_box.rowconfigure(r, weight=1, uniform="w")
            for i, day in enumerate(week):
                is_today = day == date.today()
                cell = tk.Frame(self.grid_box, bg="#16324a" if is_today else CARD)
                cell.grid(row=r, column=i, sticky="nsew", padx=1, pady=1)
                cell.pack_propagate(False)
                dim = not self.week and day.month != self.day.month
                label(cell, day.day, 9, bold=is_today, color="#475569" if dim else TEXT,
                      anchor="e").pack(fill="x", padx=px(6))
                records = events.get(day, [])
                for rec in records[:limit]:
                    ev = tk.Label(cell, text=f"{rec.student.name} ({rec.status})", anchor="w",
                                  bg=GREEN if rec.status == "Present" else YELLOW, fg="#06121c",
                                  font=(FONT, 8, "bold"), cursor="hand2", padx=px(4))
                    ev.pack(fill="x", padx=px(3), pady=(0, px(2)))
                    ev.bind("<Button-1>",
                            lambda e, pk=rec.student_id: self.app.show("ProfilePage", pk=pk))
                if len(records) > limit:
                    more = label(cell, f"+{len(records) - limit} more", 8, bold=True, color=BLUE,
                                 cursor="hand2")
                    more.pack(fill="x", padx=px(6))
                    more.bind("<Button-1>", lambda e, d=day.isoformat(): self.app.show(
                        "HistoryPage", date_from=d, date_to=d))


# ── History ───────────────────────────────────────────────────────────────────
class HistoryPage(Page):
    def __init__(self, app, parent, date_from="", date_to=""):
        super().__init__(app, parent)
        self.number = 1
        bar = self.header("Attendance History")
        button(bar, "Export PDF", lambda: self.export("pdf")).pack(side="right")
        button(bar, "Export CSV", lambda: self.export("csv")).pack(side="right", padx=px(8))

        c = card(self)
        c.pack(fill="both", expand=True)
        f = tk.Frame(c, bg=CARD)
        f.pack(fill="x", pady=(0, px(12)))
        self.inputs = {}
        for key, text, value, width in (("date_from", "From (YYYY-MM-DD)", date_from, 14),
                                        ("date_to", "To (YYYY-MM-DD)", date_to, 14),
                                        ("student", "Student name or ID", "", 24)):
            box = tk.Frame(f, bg=CARD)
            box.pack(side="left", padx=(0, px(10)))
            label(box, text, 9, color=MUTED).pack(fill="x")
            e = entry(box, value, width=width)
            e.pack(ipady=px(4))
            e.bind("<Return>", lambda _: self.apply())
            self.inputs[key] = e
        box = tk.Frame(f, bg=CARD)
        box.pack(side="left", padx=(0, px(10)))
        label(box, "Status", 9, color=MUTED).pack(fill="x")
        self.status = ttk.Combobox(box, values=("All", *services.STATUSES), state="readonly",
                                   width=9)
        self.status.set("All")
        self.status.pack()
        button(f, "Filter", self.apply, "primary").pack(side="left", anchor="s")
        button(f, "Clear", self.clear).pack(side="left", anchor="s", padx=px(8))

        foot = tk.Frame(c, bg=CARD)
        foot.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.info = label(foot, "", color=MUTED)
        self.info.pack(side="left")
        self.next = button(foot, "Next", lambda: self.go(1))
        self.next.pack(side="right")
        self.prev = button(foot, "Previous", lambda: self.go(-1))
        self.prev.pack(side="right", padx=px(8))
        self.tree = table(c, [("Date", 110), ("Student Name", 200), ("Student ID", 160),
                              ("Time In", 100), ("Status", 100), ("Confidence", 100)],
                          on_open=lambda pk: app.show("ProfilePage", pk=pk))
        self.filters = {}
        self.apply()

    def read_filters(self):
        """Current filter values, or None (with a message) if a date is not valid."""
        values = {k: e.get().strip() for k, e in self.inputs.items()}
        for key in ("date_from", "date_to"):
            if values[key]:
                try:
                    datetime.strptime(values[key], "%Y-%m-%d")
                except ValueError:
                    self.app.flash(f"'{values[key]}' is not a valid date. Use YYYY-MM-DD, "
                                   "for example 2026-05-04.", YELLOW)
                    return None
        values["status"] = "" if self.status.get() == "All" else self.status.get()
        return values

    def apply(self):
        values = self.read_filters()
        if values is not None:
            self.filters, self.number = values, 1
            self.load()

    def clear(self):
        for e in self.inputs.values():
            e.delete(0, "end")
        self.status.set("All")
        self.apply()

    def go(self, step):
        self.number += step
        self.load()

    def load(self):
        page = services.history_page(self.number, **self.filters)
        self.number = page.number
        self.tree.delete(*self.tree.get_children())
        for r in page:
            add_row(self.tree, (r.date, r.student.name, r.student.student_id,
                                f"{r.time_in:%H:%M:%S}", r.status, f"{r.confidence_score:.2%}"),
                    r.status, r.student_id)
        total = page.paginator.count
        self.info.configure(text=f"{total} records  \u2022  Page {page.number} of "
                                 f"{page.paginator.num_pages}" if total
                            else "No attendance records found.")
        self.prev.configure(state="normal" if page.has_previous() else "disabled")
        self.next.configure(state="normal" if page.has_next() else "disabled")

    def export(self, kind):
        values = self.read_filters()
        if values is not None:
            self.app.export(kind, **values)


PAGES = {cls.__name__: cls for cls in (
    DashboardPage, RegisterPage, AttendancePage, StudentsPage, ProfilePage, EditPage,
    CalendarPage, HistoryPage)}


def main():
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled displays
        except (AttributeError, OSError):
            pass
    App().mainloop()
