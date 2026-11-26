from tnp.models import Student, WarehouseDataset, WarehouseRecord
from .olap import (
    get_placement_summary,
    get_department_analysis,
    get_company_analysis,
)


def answer_question(question):

    q = question.lower().strip().rstrip("? ")

    if not q:
        return "Please enter a question."

    datasets = WarehouseDataset.objects.all()
    if "dataset" in q or "data catalog" in q:
        if "how many" in q and "dataset" in q:
            return f"The warehouse contains {datasets.count()} imported datasets."

        if "how many" in q and ("row" in q or "record" in q):
            return (
                f"The warehouse contains {WarehouseRecord.objects.count()} "
                "cleaned source rows across all imported datasets."
            )

        if "column" in q or "field" in q:
            match = next(
                (
                    dataset for dataset in datasets
                    if dataset.filename.lower() in q
                    or dataset.filename.lower().rsplit(".", 1)[0] in q
                ),
                None,
            )
            if match:
                return (
                    f"{match.filename} contains these fields: "
                    f"{', '.join(match.columns)}."
                )

        statistic_key = None
        statistic_label = None
        if "average" in q or "mean" in q:
            statistic_key, statistic_label = "average", "average"
        elif "maximum" in q or "highest" in q or "max " in q:
            statistic_key, statistic_label = "maximum", "maximum"
        elif "minimum" in q or "lowest" in q or "min " in q:
            statistic_key, statistic_label = "minimum", "minimum"
        if statistic_key:
            for dataset in datasets:
                for field in dataset.field_profile:
                    if field["name"] in q and statistic_key in field:
                        return (
                            f"The {statistic_label} {field['name']} in "
                            f"{dataset.filename} is {field[statistic_key]}."
                        )

        if "missing" in q and ("value" in q or "cell" in q):
            match = next(
                (
                    dataset for dataset in datasets
                    if dataset.filename.lower() in q
                    or dataset.filename.lower().rsplit(".", 1)[0] in q
                ),
                None,
            )
            if match:
                return (
                    f"{match.filename} had {match.missing_values} missing "
                    "cells before cleaning."
                )

        if any(word in q for word in ("list", "which", "what", "show")):
            items = [
                f"{item.filename} ({item.data_domain}, {item.stored_rows} rows)"
                for item in datasets[:8]
            ]
            if not items:
                return "No datasets have been imported yet."
            return "Imported datasets: " + "; ".join(items) + "."

    summary = get_placement_summary()

    if (
        "average package" in q
        or "average salary" in q
    ):
        return (
            f"The average recorded package is "
            f"{summary['average_package']:.2f} LPA."
        )

    if (
        "highest package" in q
        or "maximum package" in q
        or "highest salary" in q
    ):
        return (
            f"The highest recorded package is "
            f"{summary['highest_package']:.2f} LPA."
        )

    if (
        "unplaced" in q
        and ("how many" in q or "number" in q or "count" in q)
    ):
        return (
            f"There are {summary['unplaced_students']} "
            f"students without a placement record."
        )

    if (
        "placement rate" in q
        and ("overall" in q or "college" in q or "total" in q)
    ):
        return (
            f"The overall placement rate is "
            f"{summary['placement_rate']:.2f}%."
        )

    if "highest placement rate" in q:
        departments = get_department_analysis()

        if not departments:
            return "No department data is available."

        best = max(
            departments,
            key=lambda item: item["placement_rate"]
        )

        return (
            f"{best['department']} has the highest recorded "
            f"department placement rate at "
            f"{best['placement_rate']:.2f}% "
            f"({best['placed_students']} of "
            f"{best['total_students']} students)."
        )

    if (
        "company" in q
        and ("most students" in q or "most hires" in q
             or "hired the most" in q)
    ):
        companies = get_company_analysis()

        if not companies:
            return "No company data is available."

        best = max(
            companies,
            key=lambda item: item["students_hired"]
        )

        if best["students_hired"] == 0:
            return "No placement records are available for company hiring yet."

        return (
            f"{best['company']} has the most distinct "
            f"student hires in the recorded data: "
            f"{best['students_hired']}."
        )

    if (
        "how many students" in q
        and ("total" in q or "overall" in q or "college" in q)
    ):
        return (
            f"There are {summary['total_students']} "
            f"students in the database."
        )

    if "how many students" in q and " in " in q:
        department = q.rsplit(" in ", 1)[-1].strip()

        if department:
            total = Student.objects.filter(
                department__iexact=department
            ).count()

            return (
                f"There are {total} students in "
                f"{department.upper()}."
            )

    return (
        "I couldn't match that question to a supported query. "
        "Try asking about total students, department placement "
        "rates, company hiring, average package, highest package, "
        "or unplaced students."
    )
