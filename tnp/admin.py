"""Admin views for the warehouse dimensions and ingestion history."""

from django.contrib import admin
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from .models import Company, ETLJob, Placement, Student, UserProfile, WarehouseDataset


class UserProfileInlineFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        for form in self.forms:
            if form.cleaned_data and not form.cleaned_data.get("DELETE", False):
                try:
                    form.instance.clean()
                except ValidationError as error:
                    form.add_error(None, error)


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    formset = UserProfileInlineFormSet
    extra = 0
    max_num = 1
    raw_id_fields = ("student",)


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class CampusUserAdmin(UserAdmin):
    inlines = (UserProfileInline,)
    list_display = ("username", "email", "first_name", "last_name", "is_active", "is_staff")
    list_filter = ("is_active", "is_staff", "is_superuser", "groups")
    actions = ("approve_pending_accounts",)

    @admin.action(description="Approve selected Campus Data Hub registrations")
    def approve_pending_accounts(self, request, queryset):
        approved = queryset.filter(is_active=False, campus_profile__isnull=False).update(is_active=True)
        self.message_user(
            request,
            f"Activated {approved} account(s).",
            level=messages.SUCCESS,
        )


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "student", "department")
    list_filter = ("role", "department")
    search_fields = ("user__username", "student__roll_no", "student__name", "department")
    raw_id_fields = ("user", "student")


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("roll_no", "name", "department", "year", "cgpa")
    list_filter = ("department", "year")
    search_fields = ("roll_no", "name", "department")
    ordering = ("department", "roll_no")


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("company_name", "industry", "location")
    list_filter = ("industry",)
    search_fields = ("company_name", "industry", "location")
    ordering = ("company_name",)


@admin.register(Placement)
class PlacementAdmin(admin.ModelAdmin):
    list_display = ("student", "company", "opportunity_type", "placement_year", "package_lpa", "status")
    list_filter = ("opportunity_type", "placement_year", "status", "company__industry")
    search_fields = ("student__roll_no", "student__name", "company__company_name")
    ordering = ("-placement_year", "company__company_name")


@admin.register(ETLJob)
class ETLJobAdmin(admin.ModelAdmin):
    list_display = (
        "filename", "uploaded_by", "dataset_type", "status", "total_rows", "loaded_rows",
        "rejected_rows", "warehouse_dataset", "created_at",
    )
    list_filter = ("uploaded_by", "dataset_type", "status", "created_at")
    search_fields = ("filename", "message", "uploaded_by__username")
    readonly_fields = (
        "filename", "dataset_type", "total_rows", "loaded_rows",
        "rejected_rows", "duplicate_rows", "missing_values", "status",
        "message", "uploaded_by", "warehouse_dataset", "created_at",
    )
    ordering = ("-created_at",)


@admin.register(WarehouseDataset)
class WarehouseDatasetAdmin(admin.ModelAdmin):
    list_display = (
        "filename", "department", "opportunity_type", "data_domain", "total_rows", "stored_rows",
        "duplicate_rows", "rejected_rows", "created_at",
    )
    list_filter = ("department", "opportunity_type", "data_domain", "created_at")
    search_fields = ("filename", "data_domain", "department")
    readonly_fields = (
        "filename", "department", "opportunity_type", "data_domain", "total_rows", "stored_rows",
        "duplicate_rows", "rejected_rows", "missing_values",
        "canonical_loaded_rows", "canonical_rejected_rows", "columns",
        "field_profile", "created_at",
    )
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False
