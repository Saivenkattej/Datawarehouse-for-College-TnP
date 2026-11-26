from django.db.models import Avg, Count, Max, Min, Q

from tnp.models import Student, Company, Placement


def get_placement_summary(passed_out_year=None, opportunity_type=None):
    """Calculate overall placement KPIs."""

    students = Student.objects.all()
    placements = Placement.objects.all()
    if passed_out_year is not None:
        students = students.filter(year=passed_out_year)
        placements = placements.filter(student__year=passed_out_year)
    if opportunity_type:
        placements = placements.filter(opportunity_type=opportunity_type)

    total_students = students.count()

    placed_students = (
        placements
        .values("student_id")
        .distinct()
        .count()
    )

    total_placements = placements.count()

    package_stats = placements.aggregate(
        average_package=Avg("package_lpa"),
        highest_package=Max("package_lpa"),
        lowest_package=Min("package_lpa"),
    )

    placement_rate = (
        round(placed_students / total_students * 100, 2)
        if total_students else 0
    )

    return {
        "total_students": total_students,
        "placed_students": placed_students,
        "unplaced_students": max(
            0, total_students - placed_students
        ),
        "total_placements": total_placements,
        "placement_rate": placement_rate,
        "average_package": float(
            package_stats["average_package"] or 0
        ),
        "highest_package": float(
            package_stats["highest_package"] or 0
        ),
        "lowest_package": float(
            package_stats["lowest_package"] or 0
        ),
    }


def get_department_analysis(passed_out_year=None, opportunity_type=None):
    """Analyze placements by department."""

    students = Student.objects.all()
    if passed_out_year is not None:
        students = students.filter(year=passed_out_year)

    departments = list(students.values("department").annotate(
        total_students=Count("id"),
        average_cgpa=Avg("cgpa"),
    ).order_by("department"))
    placements = Placement.objects.all()
    if passed_out_year is not None:
        placements = placements.filter(student__year=passed_out_year)
    if opportunity_type:
        placements = placements.filter(opportunity_type=opportunity_type)
    placement_stats = {
        item["student__department"]: item
        for item in placements.values("student__department").annotate(
            placed_students=Count("student_id", distinct=True),
            average_package=Avg("package_lpa"),
        )
    }

    results = []

    for item in departments:
        total = item["total_students"]
        department_placements = placement_stats.get(item["department"], {})
        placed = department_placements.get("placed_students", 0)

        results.append({
            "department": item["department"],
            "total_students": total,
            "placed_students": placed,
            "placement_rate": (
                round(placed / total * 100, 2)
                if total else 0
            ),
            "average_cgpa": float(
                item["average_cgpa"] or 0
            ),
            "average_package": float(
                department_placements.get("average_package") or 0
            ),
        })

    return results


def get_company_analysis(passed_out_year=None, opportunity_type=None):
    """Analyze hiring and salary statistics by company."""

    companies = Company.objects.all()
    if passed_out_year is not None:
        companies = companies.filter(placements__student__year=passed_out_year)
    if opportunity_type:
        companies = companies.filter(placements__opportunity_type=opportunity_type)

    companies = (
        companies
        .annotate(
            students_hired=Count(
                "placements__student",
                distinct=True,
            ),
            average_package=Avg(
                "placements__package_lpa"
            ),
            highest_package=Max(
                "placements__package_lpa"
            ),
        )
        .order_by("-students_hired")
    )

    return [
        {
            "company": item.company_name,
            "industry": item.industry,
            "students_hired": item.students_hired,
            "average_package": float(
                item.average_package or 0
            ),
            "highest_package": float(
                item.highest_package or 0
            ),
        }
        for item in companies
    ]


def get_passed_out_year_analysis(opportunity_type=None):
    """Compare graduating cohorts across student and placement measures."""
    students = Student.objects.filter(year__gte=1900, year__lte=2100)
    years = (
        students
        .values("year")
        .annotate(
            total_students=Count("id", distinct=True),
            placed_students=Count("placements__student", distinct=True,
                filter=Q(placements__opportunity_type=opportunity_type) if opportunity_type else Q()),
            average_package=Avg("placements__package_lpa",
                filter=Q(placements__opportunity_type=opportunity_type) if opportunity_type else Q()),
        )
        .order_by("year")
    )
    return [
        {
            "passed_out_year": item["year"],
            "total_students": item["total_students"],
            "placed_students": item["placed_students"],
            "placement_rate": round(
                item["placed_students"] / item["total_students"] * 100, 2
            ) if item["total_students"] else 0,
            "average_package": float(item["average_package"] or 0),
        }
        for item in years
    ]


def get_year_analysis(passed_out_year=None, opportunity_type=None):
    """Analyze placements by placement year."""

    placements = Placement.objects.all()
    if passed_out_year is not None:
        placements = placements.filter(student__year=passed_out_year)
    if opportunity_type:
        placements = placements.filter(opportunity_type=opportunity_type)

    years = (
        placements
        .values("placement_year")
        .annotate(
            total_placements=Count("id"),
            average_package=Avg("package_lpa"),
            highest_package=Max("package_lpa"),
        )
        .order_by("placement_year")
    )

    return [
        {
            "year": item["placement_year"],
            "total_placements": item["total_placements"],
            "average_package": float(
                item["average_package"] or 0
            ),
            "highest_package": float(
                item["highest_package"] or 0
            ),
        }
        for item in years
    ]
