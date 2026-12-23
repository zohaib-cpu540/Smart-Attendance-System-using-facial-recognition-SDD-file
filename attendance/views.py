import json
import csv
import logging
from datetime import timedelta, datetime

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.views.decorators.http import require_POST

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

from .models import Student, AttendanceRecord
from .forms import StudentRegistrationForm, StudentEditForm
from .face_utils import (
    get_all_encodings_from_base64,
    compare_faces_batch,
    encode_face,
    get_encoding_cache,
    invalidate_cache,
)

logger = logging.getLogger(__name__)


# ============================================================
# DASHBOARD
# ============================================================

@login_required
def dashboard_view(request):
    today = timezone.now().date()
    total_students = Student.objects.filter(is_active=True).count()

    # Single aggregated query for today's attendance stats
    today_stats = AttendanceRecord.objects.filter(date=today).aggregate(
        present=Count('id', filter=Q(status='Present')),
        late=Count('id', filter=Q(status='Late')),
    )
    present_today = today_stats['present']
    late_today = today_stats['late']
    absent_today = max(0, total_students - (present_today + late_today))

    # Recent attendance with select_related to avoid N+1
    recent_attendance = (
        AttendanceRecord.objects
        .select_related('student')
        .order_by('-date', '-time_in')[:10]
    )

    # 7-day trend data in a single query with aggregation
    week_ago = today - timedelta(days=6)
    daily_counts = (
        AttendanceRecord.objects
        .filter(date__gte=week_ago, status__in=['Present', 'Late'])
        .values('date')
        .annotate(count=Count('id'))
        .order_by('date')
    )

    # Build lookup dict for quick access
    count_by_date = {item['date']: item['count'] for item in daily_counts}
    dates = []
    attendance_data = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        dates.append(day.strftime('%b %d'))
        attendance_data.append(count_by_date.get(day, 0))

    context = {
        'total_students': total_students,
        'present_today': present_today,
        'late_today': late_today,
        'absent_today': absent_today,
        'recent_attendance': recent_attendance,
        'dates': json.dumps(dates),
        'attendance_data': json.dumps(attendance_data),
    }
    return render(request, 'attendance/dashboard.html', context)


# ============================================================
# STUDENT REGISTRATION
# ============================================================

@login_required
def register_student_view(request):
    if request.method == 'POST':
        form = StudentRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            student = form.save(commit=False)
            student.save()  # Save first to get the file path

            encoding = encode_face(student.face_image.path)
            if encoding:
                student.set_encoding(encoding)
                student.save()
                # Invalidate the face encoding cache so the new student is recognized
                invalidate_cache()
                messages.success(request, f"Student {student.name} registered successfully!")
                return redirect('dashboard')
            else:
                student.delete()
                form.add_error('face_image', 'No face detected in the image. Please try again with a clearer photo.')
    else:
        form = StudentRegistrationForm()

    return render(request, 'attendance/register_student.html', {'form': form})


# ============================================================
# MARK ATTENDANCE (Live Face Recognition)
# ============================================================

@login_required
def mark_attendance_view(request):
    return render(request, 'attendance/mark_attendance.html')


@login_required
@require_POST
def process_frame_api(request):
    """
    Optimized frame processing API:
    1. Uses cached encodings (avoids DB query per frame)
    2. Uses batch comparison (vectorized numpy operations)
    3. Returns structured results with timing info
    """
    try:
        data = json.loads(request.body)
        image_b64 = data.get('image')
        if not image_b64:
            return JsonResponse({'status': 'error', 'message': 'No image data provided'})
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"Invalid JSON in process_frame_api: {e}")
        return JsonResponse({'status': 'error', 'message': 'Invalid request data'})

    start_time = timezone.now()

    # --- Get or refresh the encoding cache ---
    cache = get_encoding_cache()
    if cache.needs_refresh():
        active_students = Student.objects.filter(is_active=True)
        cache.refresh(active_students)

    known_encodings, known_students = cache.get_data()

    if not known_encodings:
        return JsonResponse({
            'status': 'error',
            'message': 'No registered students found. Please register students first.'
        })

    # --- Extract face encodings from the frame (optimized with downscaling) ---
    captured_encodings = get_all_encodings_from_base64(image_b64)
    if not captured_encodings:
        return JsonResponse({'status': 'no_face', 'message': 'No face detected'})

    # --- Batch comparison against all known students ---
    matches = compare_faces_batch(captured_encodings, known_encodings, known_students)

    # --- Process results ---
    results = []
    today = timezone.now().date()

    for student, confidence in matches:
        if student is None:
            results.append({'status': 'unknown', 'message': 'Unknown face detected'})
            continue

        if not student.is_active:
            results.append({
                'status': 'warning',
                'student_name': student.name,
                'message': f'Student {student.name} is deactivated. Attendance not marked.'
            })
            continue

        # Mark attendance (one per student per day)
        record, created = AttendanceRecord.objects.get_or_create(
            student=student,
            date=today,
            defaults={'status': 'Present', 'confidence_score': confidence}
        )

        if created:
            results.append({
                'status': 'success',
                'student_name': student.name,
                'student_id': student.student_id,
                'confidence': f"{confidence:.2%}",
                'message': f'Attendance marked for {student.name}'
            })
        else:
            results.append({
                'status': 'already_marked',
                'student_name': student.name,
                'message': f'Attendance already marked for {student.name}'
            })

    # Include processing time for frontend adaptive timing
    processing_ms = int((timezone.now() - start_time).total_seconds() * 1000)

    return JsonResponse({
        'status': 'multi_result',
        'results': results,
        'processing_time_ms': processing_ms,
    })


# ============================================================
# ATTENDANCE HISTORY (with pagination and filtering)
# ============================================================

@login_required
def attendance_history_view(request):
    records = (
        AttendanceRecord.objects
        .select_related('student')
        .order_by('-date', '-time_in')
    )

    # Date range filtering
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    student_filter = request.GET.get('student')
    status_filter = request.GET.get('status')

    if date_from:
        try:
            records = records.filter(date__gte=datetime.strptime(date_from, '%Y-%m-%d').date())
        except ValueError:
            pass

    if date_to:
        try:
            records = records.filter(date__lte=datetime.strptime(date_to, '%Y-%m-%d').date())
        except ValueError:
            pass

    if student_filter:
        records = records.filter(
            Q(student__name__icontains=student_filter) |
            Q(student__student_id__icontains=student_filter)
        )

    if status_filter and status_filter in ('Present', 'Late', 'Absent'):
        records = records.filter(status=status_filter)

    # Pagination - 25 records per page
    paginator = Paginator(records, 25)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'records': page_obj,  # backward compat with template
        'date_from': date_from or '',
        'date_to': date_to or '',
        'student_filter': student_filter or '',
        'status_filter': status_filter or '',
        'students': Student.objects.all().order_by('name'),
    }
    return render(request, 'attendance/attendance_history.html', context)


# ============================================================
# EXPORT REPORTS (with filtering support)
# ============================================================

@login_required
def export_report_view(request):
    format_type = request.GET.get('format', 'csv')
    records = (
        AttendanceRecord.objects
        .select_related('student')
        .order_by('-date', '-time_in')
    )

    # Apply same filters as history view
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    student_filter = request.GET.get('student')
    status_filter = request.GET.get('status')

    if date_from:
        try:
            records = records.filter(date__gte=datetime.strptime(date_from, '%Y-%m-%d').date())
        except ValueError:
            pass

    if date_to:
        try:
            records = records.filter(date__lte=datetime.strptime(date_to, '%Y-%m-%d').date())
        except ValueError:
            pass

    if student_filter:
        records = records.filter(
            Q(student__name__icontains=student_filter) |
            Q(student__student_id__icontains=student_filter)
        )

    if status_filter and status_filter in ('Present', 'Late', 'Absent'):
        records = records.filter(status=status_filter)

    if format_type == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="attendance_report.csv"'

        writer = csv.writer(response)
        writer.writerow(['Student Name', 'Student ID', 'Date', 'Time In', 'Status', 'Confidence'])

        for record in records:
            writer.writerow([
                record.student.name,
                record.student.student_id,
                record.date,
                record.time_in,
                record.status,
                f"{record.confidence_score:.2%}"
            ])
        return response

    elif format_type == 'pdf':
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="attendance_report.pdf"'

        p = canvas.Canvas(response, pagesize=letter)
        width, height = letter

        p.setFont("Helvetica-Bold", 16)
        p.drawString(100, height - 50, "Attendance Report")
        p.setFont("Helvetica", 10)
        p.drawString(100, height - 70, f"Generated on: {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}")

        # Add filter info
        filter_info = []
        if date_from:
            filter_info.append(f"From: {date_from}")
        if date_to:
            filter_info.append(f"To: {date_to}")
        if filter_info:
            p.drawString(100, height - 85, " | ".join(filter_info))

        y = height - 110
        p.setFont("Helvetica-Bold", 10)
        p.drawString(50, y, "Student Name")
        p.drawString(200, y, "ID")
        p.drawString(300, y, "Date")
        p.drawString(400, y, "Time")
        p.drawString(480, y, "Status")

        p.line(50, y - 5, 550, y - 5)

        y -= 20
        p.setFont("Helvetica", 10)
        for record in records:
            if y < 50:
                p.showPage()
                y = height - 50
                p.setFont("Helvetica-Bold", 10)
                p.drawString(50, y, "Student Name")
                p.drawString(200, y, "ID")
                p.drawString(300, y, "Date")
                p.drawString(400, y, "Time")
                p.drawString(480, y, "Status")
                p.line(50, y - 5, 550, y - 5)
                y -= 20
                p.setFont("Helvetica", 10)

            p.drawString(50, y, record.student.name[:25])
            p.drawString(200, y, record.student.student_id)
            p.drawString(300, y, str(record.date))
            p.drawString(400, y, str(record.time_in.strftime('%H:%M:%S') if record.time_in else ''))
            p.drawString(480, y, record.status)
            y -= 15

        p.showPage()
        p.save()
        return response

    return redirect('attendance_history')


# ============================================================
# STUDENT MANAGEMENT
# ============================================================

@login_required
def student_list_view(request):
    students = Student.objects.annotate(
        attendance_count=Count('attendance_records', filter=Q(attendance_records__status__in=['Present', 'Late']))
    ).order_by('name')
    return render(request, 'attendance/student_list.html', {'students': students})


@login_required
def student_profile_view(request, pk):
    student = get_object_or_404(Student, pk=pk)
    records = student.attendance_records.all().order_by('-date', '-time_in')

    # Calculate attendance percentage
    total_days = AttendanceRecord.objects.values('date').distinct().count()
    if total_days > 0:
        student_present_days = records.filter(status__in=['Present', 'Late']).count()
        attendance_percentage = (student_present_days / total_days) * 100
    else:
        attendance_percentage = 0

    context = {
        'student': student,
        'records': records[:20],  # Limit to recent 20 for profile view
        'total_records': records.count(),
        'attendance_percentage': attendance_percentage,
    }
    return render(request, 'attendance/student_profile.html', context)


@login_required
def student_edit_view(request, pk):
    student = get_object_or_404(Student, pk=pk)
    if request.method == 'POST':
        form = StudentEditForm(request.POST, instance=student)
        if form.is_valid():
            form.save()
            invalidate_cache()  # Refresh cache in case name changed
            messages.success(request, f"Student {student.name} updated successfully.")
            return redirect('student_profile', pk=student.pk)
    else:
        form = StudentEditForm(instance=student)

    return render(request, 'attendance/student_edit.html', {'form': form, 'student': student})


@login_required
def student_delete_view(request, pk):
    student = get_object_or_404(Student, pk=pk)
    if request.method == 'POST':
        student_name = student.name
        student.delete()
        invalidate_cache()  # Remove from cache
        messages.success(request, f"Student {student_name} deleted successfully.")
        return redirect('student_list')
    return render(request, 'attendance/student_confirm_delete.html', {'student': student})


@login_required
def student_toggle_status_view(request, pk):
    student = get_object_or_404(Student, pk=pk)
    if request.method == 'POST':
        student.is_active = not student.is_active
        student.save()
        invalidate_cache()  # Active status affects recognition
        status = "activated" if student.is_active else "deactivated"
        messages.success(request, f"Student {student.name} has been {status}.")
    return redirect('student_profile', pk=student.pk)


# ============================================================
# CALENDAR
# ============================================================

@login_required
def calendar_view(request):
    return render(request, 'attendance/calendar.html')


@login_required
def calendar_events_api(request):
    records = AttendanceRecord.objects.select_related('student').all()
    events = []
    for record in records:
        color = '#22c55e' if record.status == 'Present' else '#f59e0b'
        events.append({
            'title': f"{record.student.name} ({record.status})",
            'start': record.date.isoformat(),
            'color': color,
            'url': f"/student/{record.student.id}/"
        })
    return JsonResponse(events, safe=False)
