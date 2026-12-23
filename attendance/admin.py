from django.contrib import admin
from .models import Student, AttendanceRecord

@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('name', 'student_id', 'email', 'registered_at')
    search_fields = ('name', 'student_id', 'email')
    readonly_fields = ('registered_at',)

@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(admin.ModelAdmin):
    list_display = ('student', 'date', 'time_in', 'status', 'confidence_score')
    list_filter = ('date', 'status')
    search_fields = ('student__name', 'student__student_id')
    readonly_fields = ('date', 'time_in')
