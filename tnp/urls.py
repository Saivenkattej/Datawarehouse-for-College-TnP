"""Application routes for the Campus Data Hub."""

from django.urls import path

from . import views

urlpatterns = [
    path("login/student/", views.role_login, {"role": "student"}, name="student_login"),
    path("login/faculty/", views.role_login, {"role": "faculty"}, name="faculty_login"),
    path("register/student/", views.role_register, {"role": "student"}, name="student_register"),
    path("register/faculty/", views.role_register, {"role": "faculty"}, name="faculty_register"),
    path("logout/", views.sign_out, name="logout"),
    path("profile/", views.account_profile, name="account_profile"),
    path("my/", views.student_dashboard, name="student_dashboard"),
    path("faculty/", views.faculty_dashboard, name="faculty_dashboard"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("etl/", views.universal_upload, name="universal_upload"),
    path("etl/preview/", views.preview_upload, name="preview_upload"),
    path("etl/history/", views.etl_history, name="etl_history"),
    path("analytics/", views.analytics, name="analytics"),
    path("olap/", views.olap_dashboard, name="olap_dashboard"),
    path("students/", views.student_directory, name="student_directory"),
    path("placements/export/", views.placement_export, name="placement_export"),
    path("datasets/", views.dataset_catalog, name="dataset_catalog"),
    path("datasets/<int:dataset_id>/", views.dataset_detail, name="dataset_detail"),
    path("ask/", views.ask_data, name="ask_data"),
]
