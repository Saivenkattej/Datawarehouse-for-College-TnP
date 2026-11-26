from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

OPPORTUNITY_TYPE_CHOICES = (("internship", "Internship"), ("job", "Job"))


class Student(models.Model):
    roll_no = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)
    department = models.CharField(max_length=100)
    year = models.IntegerField()
    cgpa = models.DecimalField(max_digits=4, decimal_places=2)
    email = models.EmailField(blank=True, null=True)

    def __str__(self):
        return f"{self.roll_no} - {self.name}"


class UserProfile(models.Model):
    """Link login accounts to a student or faculty department."""

    STUDENT = "student"
    FACULTY = "faculty"
    ROLE_CHOICES = ((STUDENT, "Student"), (FACULTY, "Faculty"))

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="campus_profile",
    )
    role = models.CharField(max_length=12, choices=ROLE_CHOICES)
    student = models.OneToOneField(
        Student,
        on_delete=models.SET_NULL,
        related_name="login_profile",
        blank=True,
        null=True,
    )
    department = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.user.get_username()} · {self.get_role_display()}"

    def clean(self):
        if self.role == self.STUDENT and not self.student_id:
            raise ValidationError({"student": "Select the student record for this account."})
        if self.role == self.FACULTY and self.student_id:
            raise ValidationError({"student": "Faculty accounts cannot be linked to a student record."})


class Company(models.Model):
    company_name = models.CharField(max_length=150, unique=True)
    industry = models.CharField(max_length=100, blank=True)
    location = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return self.company_name


class Placement(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="placements"
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="placements"
    )
    package_lpa = models.DecimalField(
        max_digits=6,
        decimal_places=2
    )
    placement_year = models.IntegerField()
    opportunity_type = models.CharField(
        max_length=16,
        choices=OPPORTUNITY_TYPE_CHOICES,
        default="job",
    )
    status = models.CharField(max_length=30, default="Placed")

    def __str__(self):
        return f"{self.student.name} - {self.company.company_name}"


class WarehouseDataset(models.Model):
    """Metadata and quality profile for any imported tabular dataset."""

    OPPORTUNITY_TYPES = OPPORTUNITY_TYPE_CHOICES

    filename = models.CharField(max_length=255)
    data_domain = models.CharField(max_length=80, default="general")
    department = models.CharField(max_length=100, blank=True, default="")
    opportunity_type = models.CharField(
        max_length=16,
        choices=OPPORTUNITY_TYPES,
        blank=True,
        default="",
    )
    total_rows = models.PositiveIntegerField(default=0)
    stored_rows = models.PositiveIntegerField(default=0)
    duplicate_rows = models.PositiveIntegerField(default=0)
    rejected_rows = models.PositiveIntegerField(default=0)
    missing_values = models.PositiveIntegerField(default=0)
    canonical_loaded_rows = models.PositiveIntegerField(default=0)
    canonical_rejected_rows = models.PositiveIntegerField(default=0)
    columns = models.JSONField(default=list)
    field_profile = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.filename} ({self.data_domain})"


class WarehouseRecord(models.Model):
    """A cleaned row from an imported, possibly non-standard dataset."""

    dataset = models.ForeignKey(
        WarehouseDataset,
        on_delete=models.CASCADE,
        related_name="records",
    )
    row_number = models.PositiveIntegerField()
    data = models.JSONField(default=dict)

    class Meta:
        ordering = ("dataset_id", "row_number")
        constraints = [
            models.UniqueConstraint(
                fields=("dataset", "row_number"),
                name="unique_warehouse_dataset_row",
            ),
        ]
        indexes = [models.Index(fields=("dataset", "row_number"))]

    def __str__(self):
        return f"{self.dataset.filename} · row {self.row_number}"


class ETLJob(models.Model):
    STATUS_CHOICES = [
        ("SUCCESS", "Success"),
        ("PARTIAL", "Partial"),
        ("FAILED", "Failed"),
    ]

    filename = models.CharField(max_length=255)
    dataset_type = models.CharField(max_length=50)
    total_rows = models.IntegerField(default=0)
    loaded_rows = models.IntegerField(default=0)
    rejected_rows = models.IntegerField(default=0)
    duplicate_rows = models.IntegerField(default=0)
    missing_values = models.IntegerField(default=0)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="FAILED",
    )
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="warehouse_uploads",
        blank=True,
        null=True,
    )
    warehouse_dataset = models.ForeignKey(
        WarehouseDataset,
        on_delete=models.SET_NULL,
        related_name="etl_jobs",
        blank=True,
        null=True,
    )

    def __str__(self):
        return f"{self.filename} - {self.status}"  
