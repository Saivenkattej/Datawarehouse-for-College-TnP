"""Page views for the college placement data warehouse."""

from functools import wraps
import csv
import io
import json

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core import signing
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max, Prefetch, Q, Sum
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .etl.loader import load_dataset, suggest_header_mapping, summarize_dataset_with_ai
from .etl.dataset_query import (
    DatasetQueryError,
    execute_dataset_query,
    iter_filtered_rows,
    plan_dataset_query,
)
from .etl.olap import (
    get_company_analysis,
    get_department_analysis,
    get_placement_summary,
    get_passed_out_year_analysis,
    get_year_analysis,
)
from .etl.qa import answer_question
from .forms import FacultyRegistrationForm, StudentRegistrationForm
from .models import (
    Company,
    ETLJob,
    Placement,
    Student,
    UserProfile,
    WarehouseDataset,
    WarehouseRecord,
)

MAX_DATASET_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_DATASET_ROWS = 100_000
MAX_DATASET_COLUMNS = 250


def _profile_role(user):
    try:
        return user.campus_profile.role
    except UserProfile.DoesNotExist:
        return None


def _account_role(user):
    if user.is_superuser or user.is_staff:
        return "admin"
    role = _profile_role(user)
    # Faculty sign in separately but receive the same warehouse access as staff.
    return "admin" if role == UserProfile.FACULTY else role


def role_required(*roles):
    """Restrict a page to the listed account roles and staff administrators."""
    def decorate(view):
        @wraps(view)
        def guarded(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("home")
            role = _account_role(request.user)
            if role not in roles:
                messages.warning(request, "Your account does not have access to that page.")
                return redirect({"student": "student_dashboard", "faculty": "faculty_dashboard"}.get(role, "home"))
            return view(request, *args, **kwargs)
        return guarded
    return decorate


def home(request):
    """Route signed-in users to their role-specific workspace."""
    role = _account_role(request.user) if request.user.is_authenticated else None
    if role == "admin":
        return redirect("dashboard")
    if role == "faculty":
        return redirect("faculty_dashboard")
    if role == "student":
        return redirect("student_dashboard")
    return render(request, "tnp/login_landing.html")


def role_login(request, role):
    """Authenticate a student or faculty account from its matching login page."""
    if role not in (UserProfile.STUDENT, UserProfile.FACULTY):
        return redirect("home")
    if request.user.is_authenticated:
        if _profile_role(request.user) == role:
            return home(request)
        return render(request, "tnp/role_login.html", {
            "role": role,
            "error": "You are already signed in to another account. Sign out first to switch accounts.",
            "already_signed_in": True,
        })
    error = ""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        if username:
            User = get_user_model()
            matches = User.objects.filter(username__iexact=username)
            exact_match = matches.filter(username=username).first()
            if exact_match:
                username = exact_match.get_username()
            elif matches.count() > 1:
                error = "This username matches more than one account. Contact the administrator to resolve the duplicate usernames."
            else:
                canonical_username = matches.values_list("username", flat=True).first()
                if canonical_username:
                    username = canonical_username
        user = authenticate(request, username=username, password=password) if not error else None
        if user and _profile_role(user) == role:
            login(request, user)
            target = request.POST.get("next", "")
            if target and url_has_allowed_host_and_scheme(target, {request.get_host()}):
                return redirect(target)
            return home(request)
        if not error and user:
            error = "This account is not registered for the selected login. Use the matching student or faculty login page."
        elif not error and username and not UserProfile.objects.filter(user__username__iexact=username, user__is_active=True).exists():
            error = "Your account may be waiting for administrator approval. If it is already active, check your username and password."
        elif not error:
            error = "The username or password is incorrect, or this account is not enabled for this login."
    return render(request, "tnp/role_login.html", {"role": role, "error": error})


def role_register(request, role):
    """Create a pending student or faculty login for administrator review."""
    if role == UserProfile.STUDENT:
        form_class = StudentRegistrationForm
    elif role == UserProfile.FACULTY:
        form_class = FacultyRegistrationForm
    else:
        return redirect("home")

    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            form.save()
            return render(request, "tnp/role_registration.html", {
                "role": role,
                "submitted": True,
                "auto_approved": getattr(form, "auto_approve", False),
            })
    else:
        form = form_class()
    return render(request, "tnp/role_registration.html", {"role": role, "form": form})


def sign_out(request):
    if request.method == "POST":
        logout(request)
    return redirect("home")


@login_required
def account_profile(request):
    """Show the signed-in user's account and campus profile details."""
    profile = UserProfile.objects.select_related("student").filter(
        user=request.user
    ).first()
    student = profile.student if profile and profile.role == UserProfile.STUDENT else None
    if profile:
        role_label = profile.get_role_display()
        department = profile.department or (student.department if student else "")
    else:
        role_label = "Administrator" if request.user.is_superuser else "Staff"
        department = ""
    return render(request, "tnp/account_profile.html", {
        "profile": profile,
        "student": student,
        "role_label": role_label,
        "department": department,
    })


@role_required("student")
def student_dashboard(request):
    profile = request.user.campus_profile
    student = profile.student
    placements = student.placements.select_related("company").order_by("-placement_year") if student else Placement.objects.none()
    selected_department = request.GET.get("department", "").strip()
    search_name = request.GET.get("search", "").strip()
    selected_opportunity = request.GET.get("opportunity_type", "").strip()
    if selected_opportunity not in {"internship", "job"}:
        selected_opportunity = ""
    try:
        selected_year = int(request.GET.get("passed_out_year", ""))
    except (TypeError, ValueError):
        selected_year = None
    all_placements = Placement.objects.filter(
        student=student
    ).select_related("student", "company").order_by("-placement_year")
    if selected_opportunity:
        all_placements = all_placements.filter(opportunity_type=selected_opportunity)
    if selected_year is not None:
        all_placements = all_placements.filter(student__year=selected_year)
    if search_name:
        all_placements = all_placements.filter(student__name__icontains=search_name)
    placement_paginator = Paginator(all_placements, 50)
    all_placements_page = placement_paginator.get_page(request.GET.get("page"))
    return render(request, "tnp/student_portal.html", {
        "student": student,
        "placements": placements,
        "all_placements_page": all_placements_page,
        "all_placement_count": placement_paginator.count,
    })


@role_required("admin", "faculty", "student")
def placement_export(request):
    """Download the placement records matching the current list filters."""
    placements = Placement.objects.select_related("student", "company")
    role = _account_role(request.user)
    if role == "student" and not request.user.campus_profile.student_id:
        return HttpResponseForbidden("Your student account is not linked to a warehouse student record.")
    department = request.GET.get("department", "").strip()
    company = request.GET.get("company", "").strip()
    search = request.GET.get("search", "").strip()
    opportunity_type = request.GET.get("opportunity_type", "").strip()
    year = request.GET.get("passed_out_year", "").strip()

    if role == "faculty":
        assigned_department = request.user.campus_profile.department
        if department and department != assigned_department:
            return HttpResponseForbidden("You can only export students in your assigned department.")
        department = assigned_department
    if department:
        placements = placements.filter(student__department=department)
    if company:
        placements = placements.filter(company__company_name=company)
    if search:
        placements = placements.filter(
            Q(student__name__icontains=search) | Q(student__roll_no__icontains=search)
        )
    if opportunity_type in {"internship", "job"}:
        placements = placements.filter(opportunity_type=opportunity_type)
    if year:
        try:
            placements = placements.filter(student__year=int(year))
        except ValueError:
            pass

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="campus-placement-records.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow((
        "Roll number", "Student", "Department", "Passed-out year",
        "Opportunity", "Company", "Industry", "Package (LPA)",
        "Placement year", "Status",
    ))
    def safe_text(value):
        value = str(value or "")
        first_value = value.lstrip(" \t\r\n")[:1]
        return f"'{value}" if first_value in {"=", "+", "-", "@"} else value

    for placement in placements.order_by(
        "-placement_year", "student__department", "student__roll_no"
    ).iterator(chunk_size=1000):
        writer.writerow((
            safe_text(placement.student.roll_no),
            safe_text(placement.student.name),
            safe_text(placement.student.department),
            placement.student.year,
            safe_text(placement.get_opportunity_type_display()),
            safe_text(placement.company.company_name),
            safe_text(placement.company.industry),
            placement.package_lpa,
            placement.placement_year,
            safe_text(placement.status),
        ))
    return response


def faculty_dashboard(request):
    if not request.user.is_authenticated:
        return redirect("faculty_login")
    if _account_role(request.user) == "admin":
        return redirect("dashboard")
    return redirect("home")


def _available_passed_out_years():
    """Return stored cohort years and include the current calendar year."""
    years = list(
        Student.objects.filter(year__gte=1900, year__lte=2100)
        .order_by("year")
        .values_list("year", flat=True)
        .distinct()
    )
    return sorted(set(years) | {timezone.localdate().year})


def _passed_out_year_filter(request):
    """Return available cohort years and a valid requested selection."""
    years = _available_passed_out_years()
    try:
        requested = int(request.GET.get("passed_out_year", ""))
    except (TypeError, ValueError):
        requested = None
    selected = requested if requested in years else None
    return years, selected


def _opportunity_filter(request):
    choices = {value for value, _label in Placement._meta.get_field("opportunity_type").choices}
    requested = request.GET.get("opportunity_type", "").strip()
    return (requested if requested in choices else ""), list(Placement._meta.get_field("opportunity_type").choices)


@role_required("admin")
def dashboard(request):
    """Show top-level placement warehouse measures."""
    passed_out_years, selected_year = _passed_out_year_filter(request)
    selected_opportunity, opportunity_types = _opportunity_filter(request)
    students = Student.objects.all()
    placements = Placement.objects.all()
    if selected_year is not None:
        students = students.filter(year=selected_year)
        placements = placements.filter(student__year=selected_year)
    if selected_opportunity:
        placements = placements.filter(opportunity_type=selected_opportunity)

    total_students = students.count()
    total_placed = (
        placements.values("student_id").distinct().count()
    )
    package_stats = placements.aggregate(
        average=Avg("package_lpa"),
        highest=Max("package_lpa"),
    )

    company_query = Company.objects.all()
    if selected_year is not None:
        company_query = company_query.filter(
            placements__student__year=selected_year
        )
    if selected_opportunity:
        company_query = company_query.filter(placements__opportunity_type=selected_opportunity)

    context = {
        "passed_out_years": passed_out_years,
        "selected_passed_out_year": selected_year,
        "selected_opportunity_type": selected_opportunity,
        "opportunity_types": opportunity_types,
        "total_students": total_students,
        "total_placed": total_placed,
        "placement_percentage": round(
            total_placed / total_students * 100, 2
        ) if total_students else 0,
        "average_package": package_stats["average"] or 0,
        "highest_package": package_stats["highest"] or 0,
        "department_data": (
            students.values("department")
            .annotate(total_students=Count("id"))
            .order_by("-total_students", "department")
        ),
        "company_data": (
            company_query.values("company_name")
            .annotate(hired=Count("placements__student", distinct=True))
            .order_by("-hired", "company_name")
        ),
        "dataset_count": WarehouseDataset.objects.count(),
        "warehouse_record_count": WarehouseRecord.objects.count(),
        "recent_datasets": WarehouseDataset.objects.all()[:5],
    }
    return render(request, "tnp/dashboard.html", context)


@role_required("admin")
def universal_upload(request):
    """Store any supported tabular file and sync recognized TNP dimensions."""
    if request.method == "POST":
        uploaded_file = request.FILES.get("file")
        if not uploaded_file:
            messages.error(request, "Choose a dataset to upload.")
            return redirect("universal_upload")

        try:
            if uploaded_file.size > MAX_DATASET_UPLOAD_BYTES:
                raise ValueError("Dataset files must be 50 MB or smaller.")
            department = request.POST.get("department", "").strip()
            opportunity_type = request.POST.get("opportunity_type", "").strip()
            if not department:
                raise ValueError("Select or enter the department for this dataset.")
            if opportunity_type not in {"internship", "job"}:
                raise ValueError("Choose whether this dataset is for internships or jobs.")
            year_value = request.POST.get("passed_out_year", "").strip()
            if year_value:
                try:
                    year_value = int(year_value)
                except ValueError as exc:
                    raise ValueError("Passed-out year must be a valid year.") from exc
                if not 1900 <= year_value <= 2100:
                    raise ValueError("Passed-out year must be between 1900 and 2100.")
            result = load_dataset(
                uploaded_file,
                passed_out_year=year_value or None,
                department=department,
                opportunity_type=opportunity_type,
                column_mapping=request.POST.get("column_mapping", "{}"),
            )
            status = (
                "SUCCESS" if not result["rejected_rows"]
                and not result["canonical_rejected_rows"]
                else "PARTIAL" if result["loaded_rows"]
                else "FAILED"
            )
            detail = (
                f"{result['loaded_rows']} cleaned rows stored; "
                f"{result['duplicate_rows']} duplicates skipped; "
                f"{result['rejected_rows']} rows rejected."
            )
            if result["canonical_loaded_rows"]:
                dimension_label = {
                    "student": "student records",
                    "company": "employer records",
                    "placement": "placement metrics",
                }.get(result["dataset_type"], "standard warehouse records")
                detail += (
                    f" {result['canonical_loaded_rows']} rows also inserted or refreshed "
                    f"{dimension_label}."
                )
            elif result["dataset_type"] == "general":
                detail += " Stored in the data catalog; no standard TNP fields were detected."
            if result["canonical_rejected_rows"]:
                detail += (
                    f" {result['canonical_rejected_rows']} rows could not be "
                    "mapped to the standard placement metrics."
                )
            if result["sync_note"]:
                detail += f" {result['sync_note']}"
            if result["rejected_rows"]:
                detail += " Empty or invalid rows were omitted from stored data."
            ETLJob.objects.create(
                filename=uploaded_file.name[:255],
                dataset_type=result["dataset_type"],
                total_rows=result["total_rows"],
                loaded_rows=result["loaded_rows"],
                rejected_rows=result["rejected_rows"],
                duplicate_rows=result["duplicate_rows"],
                missing_values=result["missing_values"],
                status=status,
                message=detail,
                uploaded_by=request.user,
                warehouse_dataset_id=result["dataset_id"],
            )
            summary = f"{result['dataset_type'].title()} dataset: {detail}"
            if status == "SUCCESS":
                messages.success(request, summary)
            elif status == "PARTIAL":
                messages.warning(request, summary)
            else:
                messages.error(request, summary)
        except Exception as exc:
            # Avoid storing parser internals, paths, or request-derived data
            # in an administrator-visible history message.
            ETLJob.objects.create(
                filename=uploaded_file.name[:255],
                dataset_type="unknown",
                status="FAILED",
                message="Import failed. Check the file format and required fields, then try again.",
                uploaded_by=request.user,
            )
            messages.error(request, "Import failed. Check the file format and required fields, then try again.")
        return redirect("etl_history")

    departments = (
        Student.objects.exclude(department="")
        .order_by("department")
        .values_list("department", flat=True)
        .distinct()
    )
    return render(request, "tnp/universal_upload.html", {"departments": departments})


@role_required("admin")
def preview_upload(request):
    """Validate, clean, and sample an upload without writing to the warehouse."""
    if request.method != "POST":
        return JsonResponse({"error": "Use POST to preview a dataset."}, status=405)
    uploaded_file = request.FILES.get("file")
    department = request.POST.get("department", "").strip()
    opportunity_type = request.POST.get("opportunity_type", "").strip()
    year_value = request.POST.get("passed_out_year", "").strip()
    if not uploaded_file:
        return JsonResponse({"error": "Choose a dataset to preview."}, status=400)
    if uploaded_file.size > MAX_DATASET_UPLOAD_BYTES:
        return JsonResponse({"error": "Dataset files must be 50 MB or smaller."}, status=413)
    try:
        if department and len(department) > 100:
            return JsonResponse({"error": "Department must be 100 characters or fewer."}, status=400)
        if opportunity_type not in {"internship", "job"}:
            return JsonResponse({"error": "Choose a valid opportunity type."}, status=400)
        if year_value:
            year_value = int(year_value)
            if not 1900 <= year_value <= 2100:
                return JsonResponse({"error": "Passed-out year must be between 1900 and 2100."}, status=400)
        result = load_dataset(
            uploaded_file,
            passed_out_year=year_value or None,
            department=department,
            opportunity_type=opportunity_type,
            preview_only=True,
            column_mapping=request.POST.get("column_mapping", "{}"),
        )
    except Exception as exc:
        if isinstance(exc, ValueError):
            return JsonResponse({"error": str(exc)}, status=400)
        return JsonResponse({"error": "The dataset could not be processed. Check its format and contents."}, status=400)
    if result["total_rows"] > MAX_DATASET_ROWS or result["column_count"] > MAX_DATASET_COLUMNS:
        return JsonResponse({"error": "Dataset exceeds the supported limit of 100,000 rows and 250 columns."}, status=413)
    ai_mapping = suggest_header_mapping(result["columns"])
    ambiguous_terms = {"name", "full_name", "title", "type", "year", "status", "id"}
    result["ai_ambiguous_headers"] = [
        source for source in ai_mapping
        if source.strip().lower().replace(" ", "_") in ambiguous_terms
    ]
    result["ai_mapping"] = {
        source: target for source, target in ai_mapping.items()
        if source not in result["ai_ambiguous_headers"]
    }
    if result["ai_ambiguous_headers"]:
        result["quality_checks"].append({
            "status": "warning",
            "label": "AI mapping needs confirmation",
            "detail": "These headers can mean different things and were not mapped automatically: " + ", ".join(result["ai_ambiguous_headers"]) + ". Choose their intended fields below if appropriate.",
        })
    return JsonResponse(result)


@role_required("admin")
def etl_history(request):
    """Search and filter ingestion runs with stable pagination."""
    jobs = ETLJob.objects.select_related(
        "uploaded_by", "warehouse_dataset"
    ).order_by("-created_at")
    search = request.GET.get("search", "").strip()
    selected_status = request.GET.get("status", "").strip()
    selected_department = request.GET.get("department", "").strip()
    selected_opportunity = request.GET.get("opportunity_type", "").strip()
    status_choices = ETLJob.STATUS_CHOICES
    if selected_status not in {value for value, _label in status_choices}:
        selected_status = ""
    departments = list(
        WarehouseDataset.objects.exclude(department="")
        .order_by("department").values_list("department", flat=True).distinct()
    )
    if selected_department not in departments:
        selected_department = ""
    opportunity_choices = WarehouseDataset.OPPORTUNITY_TYPES
    if selected_opportunity not in {value for value, _label in opportunity_choices}:
        selected_opportunity = ""
    uploaders = list(
        get_user_model().objects.filter(warehouse_uploads__isnull=False)
        .order_by("username").distinct()
    )
    uploader_ids = {str(user.pk) for user in uploaders}
    selected_uploader = request.GET.get("uploaded_by", "").strip()
    if selected_uploader not in uploader_ids:
        selected_uploader = ""

    if search:
        jobs = jobs.filter(
            Q(filename__icontains=search)
            | Q(message__icontains=search)
            | Q(uploaded_by__username__icontains=search)
        )
    if selected_status:
        jobs = jobs.filter(status=selected_status)
    if selected_department:
        jobs = jobs.filter(warehouse_dataset__department=selected_department)
    if selected_opportunity:
        jobs = jobs.filter(warehouse_dataset__opportunity_type=selected_opportunity)
    if selected_uploader:
        jobs = jobs.filter(uploaded_by_id=selected_uploader)

    paginator = Paginator(jobs, 25)
    jobs_page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "tnp/etl_history.html",
        {
            "jobs": jobs_page,
            "job_count": paginator.count,
            "search": search,
            "selected_status": selected_status,
            "selected_department": selected_department,
            "selected_opportunity": selected_opportunity,
            "selected_uploader": selected_uploader,
            "status_choices": status_choices,
            "departments": departments,
            "opportunity_choices": opportunity_choices,
            "uploaders": uploaders,
        },
    )


@role_required("admin")
def analytics(request):
    """Render placement analytics and JSON-safe chart series."""
    passed_out_years, selected_year = _passed_out_year_filter(request)
    selected_opportunity, opportunity_types = _opportunity_filter(request)
    students = Student.objects.all()
    placements = Placement.objects.all()
    if selected_year is not None:
        students = students.filter(year=selected_year)
        placements = placements.filter(student__year=selected_year)
    if selected_opportunity:
        placements = placements.filter(opportunity_type=selected_opportunity)

    total_students = students.count()
    total_placements = placements.count()
    placed_students = (
        placements.values("student_id").distinct().count()
    )
    package_stats = placements.aggregate(
        average_package=Avg("package_lpa"),
        highest_package=Max("package_lpa"),
    )
    department_stats = get_department_analysis(selected_year, selected_opportunity)
    company_stats = get_company_analysis(selected_year, selected_opportunity)
    package_distribution = list(
        placements.values("package_lpa")
        .annotate(total=Count("id"))
        .order_by("package_lpa")
    )
    etl_stats = ETLJob.objects.aggregate(
        total_jobs=Count("id"),
        successful_jobs=Count("id", filter=Q(status="SUCCESS")),
        failed_jobs=Count("id", filter=Q(status="FAILED")),
        total_loaded=Sum("loaded_rows"),
    )
    context = {
        "passed_out_years": passed_out_years,
        "selected_passed_out_year": selected_year,
        "selected_opportunity_type": selected_opportunity,
        "opportunity_types": opportunity_types,
        "passed_out_year_stats": get_passed_out_year_analysis(selected_opportunity),
        "total_students": total_students,
        "total_placements": total_placements,
        "placed_students": placed_students,
        "unplaced_students": max(0, total_students - placed_students),
        "placement_rate": round(placed_students / total_students * 100, 2)
        if total_students else 0,
        "average_package": package_stats["average_package"] or 0,
        "highest_package": package_stats["highest_package"] or 0,
        "department_stats": department_stats,
        "company_stats": company_stats,
        "package_distribution": package_distribution,
        "etl_stats": etl_stats,
        "warehouse_dataset_count": WarehouseDataset.objects.count(),
        "warehouse_record_count": WarehouseRecord.objects.count(),
        "warehouse_datasets": WarehouseDataset.objects.all()[:10],
    }
    return render(request, "tnp/analytics.html", context)


@role_required("admin")
def olap_dashboard(request):
    """Show dimensional summaries by department, company, and year."""
    passed_out_years, selected_year = _passed_out_year_filter(request)
    selected_opportunity, opportunity_types = _opportunity_filter(request)
    context = {
        "passed_out_years": passed_out_years,
        "selected_passed_out_year": selected_year,
        "selected_opportunity_type": selected_opportunity,
        "opportunity_types": opportunity_types,
        "summary": get_placement_summary(selected_year, selected_opportunity),
        "departments": get_department_analysis(selected_year, selected_opportunity),
        "companies": get_company_analysis(selected_year, selected_opportunity),
        "years": get_year_analysis(selected_year, selected_opportunity),
    }
    return render(
        request,
        "tnp/olap_dashboard.html",
        context,
    )


@role_required("admin", "faculty")
def student_directory(request):
    """List student records for a selected department or hiring company."""
    passed_out_years, selected_year = _passed_out_year_filter(request)
    selected_opportunity, opportunity_types = _opportunity_filter(request)
    department = request.GET.get("department", "").strip()
    company_name = request.GET.get("company", "").strip()
    search_name = request.GET.get("search", "").strip()[:100]
    role = _account_role(request.user)

    if role == "faculty":
        assigned_department = request.user.campus_profile.department
        if department and department != assigned_department:
            return HttpResponseForbidden("You can only view students in your assigned department.")
        department = assigned_department

    if department:
        students = Student.objects.filter(department=department)
        placements = Placement.objects.select_related("company").order_by(
            "placement_year", "company__company_name"
        )
        if company_name:
            company = get_object_or_404(Company, company_name=company_name)
            students = students.filter(placements__company=company).distinct()
            placements = placements.filter(company=company)
            title = f"{department} students hired by {company.company_name}"
            subtitle = "Placement details for students in this department hired by this employer."
        else:
            title = f"{department} students"
            subtitle = "Students enrolled in this department, with their placement records."
    elif company_name:
        company = get_object_or_404(Company, company_name=company_name)
        students = Student.objects.filter(placements__company=company).distinct()
        title = f"Students hired by {company.company_name}"
        subtitle = "Student academic details and placement offers recorded for this employer."
        placements = Placement.objects.filter(company=company).select_related(
            "company"
        ).order_by("placement_year")
    else:
        messages.info(request, "Choose a department or company to view its students.")
        return redirect("dashboard")

    if selected_year is not None:
        students = students.filter(year=selected_year)
        placements = placements.filter(student__year=selected_year)
    if selected_opportunity:
        students = students.filter(placements__opportunity_type=selected_opportunity).distinct()
        placements = placements.filter(opportunity_type=selected_opportunity)
    if search_name:
        students = students.filter(
            Q(name__icontains=search_name) | Q(roll_no__icontains=search_name)
        ).distinct()
    students = students.prefetch_related(
        Prefetch("placements", queryset=placements, to_attr="directory_placements")
    ).order_by("department", "roll_no")

    return render(
        request,
        "tnp/student_directory.html",
        {
            "students": students,
            "student_count": students.count(),
            "directory_title": title,
            "directory_subtitle": subtitle,
            "department": department,
            "company_name": company_name,
            "search_name": search_name,
            "passed_out_years": passed_out_years,
            "selected_passed_out_year": selected_year,
            "selected_opportunity_type": selected_opportunity,
            "opportunity_types": opportunity_types,
        },
    )


@role_required("admin")
def ask_data(request):
    """Answer placement questions or analyze arbitrary imported datasets."""
    question = ""
    answer = None
    error = None
    result = None
    selected_dataset_id = ""
    datasets = WarehouseDataset.objects.all()
    if request.method == "POST":
        question = request.POST.get("question", "").strip()
        selected_dataset_id = request.POST.get("dataset_id", "").strip()
        if selected_dataset_id == "all":
            datasets_to_query = list(datasets)
            if request.POST.get("action") == "export":
                try:
                    export_request = signing.loads(request.POST.get("plan_token", ""), salt="dataset-query-export", max_age=3600)
                except signing.BadSignature:
                    error = "The export link has expired. Analyze the question again before exporting."
                else:
                    if (not isinstance(export_request, dict)
                            or export_request.get("question") != question
                            or export_request.get("dataset_ids") != [item.pk for item in datasets_to_query]):
                        error = "The export does not match the analyzed warehouse question. Analyze it again."
                    else:
                        return _export_dataset_rows(datasets_to_query, export_request["plan"])
            elif not datasets_to_query:
                error = "No imported datasets are available in the warehouse yet."
            else:
                try:
                    from types import SimpleNamespace
                    columns = list(dict.fromkeys(column for item in datasets_to_query for column in item.columns))
                    schema = SimpleNamespace(columns=columns)
                    plan = plan_dataset_query(schema, question)
                    result = execute_dataset_query(datasets_to_query, plan)
                    result["explanation"] = plan["explanation"]
                    result["summary"] = "Across all imported datasets: " + result["summary"]
                    result["export_token"] = signing.dumps({"dataset_ids": [item.pk for item in datasets_to_query], "question": question, "plan": plan}, salt="dataset-query-export")
                except DatasetQueryError as exc:
                    error = str(exc)
        elif selected_dataset_id:
            dataset = (
                WarehouseDataset.objects.filter(pk=int(selected_dataset_id)).first()
                if selected_dataset_id.isdecimal() and len(selected_dataset_id) <= 19
                else None
            )
            if dataset is None:
                error = "Choose a valid dataset from the catalog."
            else:
                if request.POST.get("action") == "export":
                    try:
                        export_request = signing.loads(
                            request.POST.get("plan_token", ""),
                            salt="dataset-query-export",
                            max_age=3600,
                        )
                    except signing.BadSignature:
                        error = "The export link has expired. Analyze the question again before exporting."
                    else:
                        if (
                            not isinstance(export_request, dict)
                            or export_request.get("dataset_id") != dataset.pk
                            or export_request.get("question") != question
                        ):
                            error = "The export does not match the analyzed dataset question. Analyze it again."
                        else:
                            return _export_dataset_rows(dataset, export_request["plan"])
                else:
                    try:
                        plan = plan_dataset_query(dataset, question)
                        result = execute_dataset_query(dataset, plan)
                        result["explanation"] = plan["explanation"]
                        result["export_token"] = signing.dumps(
                            {
                                "dataset_id": dataset.pk,
                                "question": question,
                                "plan": plan,
                            },
                            salt="dataset-query-export",
                        )
                    except DatasetQueryError as exc:
                        error = str(exc)
        else:
            answer = answer_question(question)
    return render(
        request,
        "tnp/ask_data.html",
        {
            "question": question,
            "answer": answer,
            "error": error,
            "result": result,
            "datasets": datasets,
            "selected_dataset_id": selected_dataset_id,
            "gemini_configured": bool(getattr(settings, "GEMINI_API_KEY", "")),
        },
    )


def _export_dataset_rows(dataset, plan):
    """Stream filtered source rows as CSV without loading the complete export in memory."""
    columns = (list(dict.fromkeys(column for item in dataset for column in item.columns))
               if isinstance(dataset, (list, tuple)) else list(dataset.columns))
    def csv_content():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        yield "\ufeff"
        writer.writerow([
            f"'{column}" if str(column).lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"} else column
            for column in columns
        ])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        for row in iter_filtered_rows(dataset, plan):
            values = []
            for column in columns:
                value = row.get(column)
                if isinstance(value, str) and value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
                    value = f"'{value}"
                elif isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False, sort_keys=True)
                values.append(value)
            writer.writerow(values)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

    response = StreamingHttpResponse(csv_content(), content_type="text/csv; charset=utf-8")
    filename = "warehouse" if isinstance(dataset, (list, tuple)) else f"dataset-{dataset.pk}"
    response["Content-Disposition"] = f'attachment; filename="{filename}-filtered.csv"'
    return response


@role_required("admin")
def dataset_catalog(request):
    """Filter imported sources and summarize the selected dataset group."""
    datasets = WarehouseDataset.objects.all()
    search = request.GET.get("search", "").strip()
    selected_department = request.GET.get("department", "").strip()
    selected_opportunity = request.GET.get("opportunity_type", "").strip()
    selected_domain = request.GET.get("data_domain", "").strip()
    departments = list(
        WarehouseDataset.objects.exclude(department="").order_by("department")
        .values_list("department", flat=True).distinct()
    )
    domains = list(
        WarehouseDataset.objects.order_by("data_domain")
        .values_list("data_domain", flat=True).distinct()
    )
    opportunity_choices = WarehouseDataset.OPPORTUNITY_TYPES
    if selected_department not in departments:
        selected_department = ""
    if selected_opportunity not in {value for value, _label in opportunity_choices}:
        selected_opportunity = ""
    if selected_domain not in domains:
        selected_domain = ""
    if search:
        datasets = datasets.filter(
            Q(filename__icontains=search)
            | Q(department__icontains=search)
            | Q(data_domain__icontains=search)
        )
    if selected_department:
        datasets = datasets.filter(department=selected_department)
    if selected_opportunity:
        datasets = datasets.filter(opportunity_type=selected_opportunity)
    if selected_domain:
        datasets = datasets.filter(data_domain=selected_domain)

    summary = datasets.aggregate(
        dataset_count=Count("id"),
        total_source_rows=Sum("total_rows"),
        total_stored_rows=Sum("stored_rows"),
        total_duplicates=Sum("duplicate_rows"),
        total_missing_values=Sum("missing_values"),
    )
    paginator = Paginator(datasets, 25)
    datasets_page = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "tnp/dataset_catalog.html",
        {
            "datasets": datasets_page,
            "dataset_count": summary["dataset_count"] or 0,
            "total_source_rows": summary["total_source_rows"] or 0,
            "total_stored_rows": summary["total_stored_rows"] or 0,
            "total_duplicates": summary["total_duplicates"] or 0,
            "total_missing_values": summary["total_missing_values"] or 0,
            "search": search,
            "selected_department": selected_department,
            "selected_opportunity": selected_opportunity,
            "selected_domain": selected_domain,
            "departments": departments,
            "opportunity_choices": opportunity_choices,
            "domains": domains,
        },
    )


@role_required("admin")
def dataset_detail(request, dataset_id):
    """Show field-level quality and dimensional sync details."""
    dataset = get_object_or_404(WarehouseDataset, pk=dataset_id)
    ai_insights = summarize_dataset_with_ai(dataset) if request.method == "POST" and request.POST.get("action") == "ai_insights" else None
    return render(
        request,
        "tnp/dataset_detail.html",
        {"dataset": dataset, "field_profile": dataset.field_profile, "ai_insights": ai_insights},
    )
