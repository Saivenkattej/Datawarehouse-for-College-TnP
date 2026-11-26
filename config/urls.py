"""Project URL routing."""

from django.contrib import admin
from django.urls import include, path
from tnp.views import home

admin.site.site_header = "Campus Data Hub administration"
admin.site.site_title = "Campus Data Hub"
admin.site.index_title = "College warehouse management"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("tnp/", include("tnp.urls")),
    path("", home, name="home"),
]
