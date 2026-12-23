"""
Logic layer for the Tkinter app.

Face recognition is NOT re-implemented here: it calls the original
attendance/face_utils.py, models.py and forms.py. The functions below are the
bodies of attendance/views.py without the HTTP request/response parts.
"""
import csv
import logging
import os
import threading
from datetime import date, datetime, timedelta

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "facerecognitionsystem.settings")
django.setup()

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import update_last_login
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, Q
from django.utils import timezone
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from attendance.face_utils import (
    compare_faces_batch,
    encode_face,
    get_encoding_cache,
    get_face_encodings_fast,
    invalidate_cache,
)
from attendance.forms import StudentEditForm, StudentRegistrationForm
from attendance.models import AttendanceRecord, Student

logger = logging.getLogger(__name__)

STATUSES = ("Present", "Late", "Absent")
PAGE_SIZE = 25

# dlib's shared detector/encoder objects must not be used by two threads at once.
_face_lock = threading.Lock()


def today():
    # AttendanceRecord.date is filled by auto_now_add, i.e. the local date. The web views
    # compared it with the UTC date, which is still "yesterday" from 00:00 to 05:00 in Pakistan.
    return date.today()


def close_thread_connection():
    """Every thread gets its own SQLite connection; background threads close theirs."""
    connection.close()


# ── Login ─────────────────────────────────────────────────────────────────────
def login(username, password):
    user = authenticate(username=username, password=password)
    if user is not None:
        update_last_login(None, user)
    return user


def has_users():
    return get_user_model().objects.exists()


# ── Dashboard ─────────────────────────────────────────────────────────────────
def dashboard():
    day = today()
    total = Student.objects.filter(is_active=True).count()
    stats = AttendanceRecord.objects.filter(date=day).aggregate(
        present=Count("id", filter=Q(status="Present")),
        late=Count("id", filter=Q(status="Late")),
    )
    daily = (
        AttendanceRecord.objects
        .filter(date__gte=day - timedelta(days=6), status__in=["Present", "Late"])
        .values("date").annotate(count=Count("id")).order_by("date")
    )
    by_date = {row["date"]: row["count"] for row in daily}
    days = [day - timedelta(days=i) for i in range(6, -1, -1)]
    return {
        "total": total,
        "present": stats["present"],
        "late": stats["late"],
        "absent": max(0, total - (stats["present"] + stats["late"])),
        "recent": list(all_records()[:10]),
        "labels": [d.strftime("%b %d") for d in days],
        "counts": [by_date.get(d, 0) for d in days],
    }


# ── Registration ──────────────────────────────────────────────────────────────
def register_student(name, student_id, email, image_name, image_bytes):
    """Returns (student, errors). errors is {field: message}, empty on success."""
    files = {}
    if image_bytes:
        files["face_image"] = SimpleUploadedFile(image_name, image_bytes)
    form = StudentRegistrationForm(
        {"name": name, "student_id": student_id, "email": email}, files
    )
    if not form.is_valid():
        return None, _form_errors(form)

    student = form.save(commit=False)
    student.save()  # Save first to get the file path
    try:
        with _face_lock:
            encoding = encode_face(student.face_image.path)
    except Exception:
        student.delete()
        raise
    if not encoding:
        student.delete()
        return None, {"face_image": "No face detected in the image. "
                                    "Please try again with a clearer photo."}
    student.set_encoding(encoding)
    student.save()
    invalidate_cache()
    return student, {}


def _form_errors(form):
    return {field: " ".join(errors) for field, errors in form.errors.items()}


# ── Mark attendance ───────────────────────────────────────────────────────────
def process_frame(image_rgb):
    """Same steps as process_frame_api, but takes the camera frame directly (RGB array)."""
    start = timezone.now()

    cache = get_encoding_cache()
    if cache.needs_refresh():
        cache.refresh(Student.objects.filter(is_active=True))
    known_encodings, known_students = cache.get_data()
    if not known_encodings:
        return {"status": "error",
                "message": "No registered students found. Please register students first."}

    with _face_lock:
        captured = get_face_encodings_fast(image_rgb)
    if not captured:
        return {"status": "no_face", "message": "No face detected"}

    results = []
    for student, confidence in compare_faces_batch(captured, known_encodings, known_students):
        if student is None:
            results.append({"status": "unknown", "message": "Unknown face detected"})
            continue
        if not student.is_active:
            results.append({
                "status": "warning", "student_name": student.name,
                "message": f"Student {student.name} is deactivated. Attendance not marked.",
            })
            continue

        # One record per student per day
        _, created = AttendanceRecord.objects.get_or_create(
            student=student, date=today(),
            defaults={"status": "Present", "confidence_score": confidence},
        )
        if created:
            results.append({
                "status": "success", "student_name": student.name,
                "student_id": student.student_id, "confidence": f"{confidence:.2%}",
                "message": f"Attendance marked for {student.name}",
            })
        else:
            results.append({
                "status": "already_marked", "student_name": student.name,
                "message": f"Attendance already marked for {student.name}",
            })

    elapsed = int((timezone.now() - start).total_seconds() * 1000)
    return {"status": "multi_result", "results": results, "processing_time_ms": elapsed}


# ── History ───────────────────────────────────────────────────────────────────
def all_records():
    return AttendanceRecord.objects.select_related("student").order_by("-date", "-time_in")


def _parse_date(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def filter_records(date_from="", date_to="", student="", status=""):
    records = all_records()
    if _parse_date(date_from):
        records = records.filter(date__gte=_parse_date(date_from))
    if _parse_date(date_to):
        records = records.filter(date__lte=_parse_date(date_to))
    if student:
        records = records.filter(
            Q(student__name__icontains=student) | Q(student__student_id__icontains=student)
        )
    if status in STATUSES:
        records = records.filter(status=status)
    return records


def history_page(page, **filters):
    return Paginator(filter_records(**filters), PAGE_SIZE).get_page(page)


# ── Export ────────────────────────────────────────────────────────────────────
def export_csv(path, **filters):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Student Name", "Student ID", "Date", "Time In", "Status", "Confidence"])
        for r in filter_records(**filters):
            writer.writerow([r.student.name, r.student.student_id, r.date, r.time_in,
                             r.status, f"{r.confidence_score:.2%}"])


def export_pdf(path, **filters):
    p = canvas.Canvas(path, pagesize=letter)
    _, height = letter

    p.setFont("Helvetica-Bold", 16)
    p.drawString(100, height - 50, "Attendance Report")
    p.setFont("Helvetica", 10)
    p.drawString(100, height - 70, f"Generated on: {datetime.now():%Y-%m-%d %H:%M:%S}")

    info = []
    if filters.get("date_from"):
        info.append(f"From: {filters['date_from']}")
    if filters.get("date_to"):
        info.append(f"To: {filters['date_to']}")
    if info:
        p.drawString(100, height - 85, " | ".join(info))

    def table_header(y):
        p.setFont("Helvetica-Bold", 10)
        for x, text in ((50, "Student Name"), (200, "ID"), (300, "Date"), (400, "Time"), (480, "Status")):
            p.drawString(x, y, text)
        p.line(50, y - 5, 550, y - 5)
        p.setFont("Helvetica", 10)
        return y - 20

    y = table_header(height - 110)
    for r in filter_records(**filters):
        if y < 50:
            p.showPage()
            y = table_header(height - 50)
        p.drawString(50, y, r.student.name[:25])
        p.drawString(200, y, r.student.student_id)
        p.drawString(300, y, str(r.date))
        p.drawString(400, y, r.time_in.strftime("%H:%M:%S") if r.time_in else "")
        p.drawString(480, y, r.status)
        y -= 15

    p.showPage()
    p.save()


# ── Students ──────────────────────────────────────────────────────────────────
def students():
    return list(Student.objects.annotate(
        attendance_count=Count("attendance_records",
                               filter=Q(attendance_records__status__in=["Present", "Late"]))
    ).order_by("name"))


def student_profile(pk):
    student = Student.objects.get(pk=pk)
    records = student.attendance_records.all().order_by("-date", "-time_in")
    total_days = AttendanceRecord.objects.values("date").distinct().count()
    attended = records.filter(status__in=["Present", "Late"]).count()
    return {
        "student": student,
        "records": list(records[:20]),
        "total_records": records.count(),
        "percentage": (attended / total_days) * 100 if total_days else 0,
        "registered": timezone.localtime(student.registered_at),
    }


def edit_student(pk, name, student_id, email):
    """Returns {field: message}, empty on success."""
    form = StudentEditForm({"name": name, "student_id": student_id, "email": email},
                           instance=Student.objects.get(pk=pk))
    if not form.is_valid():
        return _form_errors(form)
    form.save()
    invalidate_cache()
    return {}


def delete_student(pk):
    Student.objects.get(pk=pk).delete()
    invalidate_cache()


def toggle_student(pk):
    student = Student.objects.get(pk=pk)
    student.is_active = not student.is_active
    student.save()
    invalidate_cache()
    return student


# ── Calendar ──────────────────────────────────────────────────────────────────
def records_between(start, end):
    """{date: [records]} for the visible part of the calendar."""
    out = {}
    for r in (AttendanceRecord.objects.select_related("student")
              .filter(date__gte=start, date__lte=end).order_by("date", "time_in")):
        out.setdefault(r.date, []).append(r)
    return out
