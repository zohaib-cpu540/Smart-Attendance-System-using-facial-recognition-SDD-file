from django.urls import path
from . import views

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('register/', views.register_student_view, name='register_student'),
    path('mark-attendance/', views.mark_attendance_view, name='mark_attendance'),
    path('api/process-frame/', views.process_frame_api, name='process_frame_api'),
    path('history/', views.attendance_history_view, name='attendance_history'),
    path('export/', views.export_report_view, name='export_report'),
    path('students/', views.student_list_view, name='student_list'),
    path('student/<int:pk>/', views.student_profile_view, name='student_profile'),
    path('student/<int:pk>/edit/', views.student_edit_view, name='student_edit'),
    path('student/<int:pk>/delete/', views.student_delete_view, name='student_delete'),
    path('student/<int:pk>/toggle-status/', views.student_toggle_status_view, name='student_toggle_status'),
    path('calendar/', views.calendar_view, name='calendar'),
    path('api/calendar-events/', views.calendar_events_api, name='calendar_events_api'),
]
