"""Registration forms for pending student and faculty accounts."""

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Student, UserProfile

User = get_user_model()


class PasswordPairForm(forms.Form):
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("The passwords do not match.")
        return password2

    def validate_password(self, username, email=""):
        candidate = User(username=username, email=email)
        try:
            password_validation.validate_password(
                self.cleaned_data["password1"], user=candidate
            )
        except ValidationError as error:
            self.add_error("password1", error)


class StudentRegistrationForm(PasswordPairForm):
    roll_no = forms.CharField(max_length=30, label="Student roll number")
    email = forms.EmailField()

    def clean_roll_no(self):
        return self.cleaned_data["roll_no"].strip()

    def clean(self):
        cleaned = super().clean()
        roll_no = cleaned.get("roll_no")
        email = cleaned.get("email", "").strip()
        self.auto_approve = False
        if roll_no:
            student = Student.objects.filter(roll_no__iexact=roll_no).first()
            if not student:
                self.add_error("roll_no", "We could not match that roll number. Check it or contact the college administrator.")
            elif UserProfile.objects.filter(student=student).exists() or User.objects.filter(username__iexact=student.roll_no).exists():
                self.add_error("roll_no", "An account is already registered for that student record.")
            elif student.email and email.casefold() != student.email.strip().casefold():
                self.add_error("email", "Use the email address already recorded for this student. Contact the administrator if it needs updating.")
            else:
                self.student_record = student
                # A matching address is not proof of mailbox ownership. All
                # public registrations require an administrator to activate.
                self.auto_approve = False
                self.validate_password(student.roll_no, email)
        return cleaned

    @transaction.atomic
    def save(self):
        student = self.student_record
        user = User.objects.create_user(
            username=student.roll_no,
            email=self.cleaned_data["email"],
            password=self.cleaned_data["password1"],
            is_active=self.auto_approve,
        )
        UserProfile.objects.create(role=UserProfile.STUDENT, student=student, user=user)
        return user


class FacultyRegistrationForm(PasswordPairForm):
    username = forms.CharField(max_length=150)
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    department = forms.CharField(max_length=100, required=False)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("That username is already in use.")
        return username

    def clean(self):
        cleaned = super().clean()
        username = cleaned.get("username")
        if username and "password1" in cleaned:
            self.validate_password(username, cleaned.get("email", ""))
        return cleaned

    @transaction.atomic
    def save(self):
        full_name = self.cleaned_data["full_name"].strip()
        first_name, _, last_name = full_name.partition(" ")
        user = User.objects.create_user(
            username=self.cleaned_data["username"],
            first_name=first_name,
            last_name=last_name,
            email=self.cleaned_data["email"],
            password=self.cleaned_data["password1"],
            is_active=False,
        )
        UserProfile.objects.create(
            role=UserProfile.FACULTY,
            department=self.cleaned_data.get("department", ""),
            user=user,
        )
        return user
