"""Generate equivalent synthetic duplicate-focused datasets for import tests."""

import csv
import json
import random
from pathlib import Path

from openpyxl import Workbook


OUTPUT_DIR = Path(__file__).resolve().parent
SEED = 20261026
BASE_ROW_COUNT = 500
DUPLICATE_ROW_COUNT = 25
FIELDS = [
    "roll_no",
    "name",
    "department",
    "passed_out_year",
    "cgpa",
    "gender",
    "city",
    "skills",
    "training_completed",
    "internship_completed",
    "placement_status",
    "company",
    "package_rupees",
]


def build_rows():
    randomizer = random.Random(SEED)
    first_names = [
        "Aarav", "Aditi", "Akash", "Ananya", "Arjun", "Diya", "Ishaan",
        "Kavya", "Kiran", "Meera", "Neha", "Nikhil", "Pooja", "Rahul",
        "Riya", "Sanjay", "Sneha", "Varun", "Vikram", "Zoya",
    ]
    last_names = [
        "Sharma", "Reddy", "Rao", "Patel", "Gupta", "Kumar", "Singh",
        "Nair", "Iyer", "Das", "Menon", "Joshi", "Verma", "Khan",
        "Pillai", "Ghosh", "Bose", "Shetty", "Naidu", "Mishra",
    ]
    departments = ["CSE", "ECE", "EEE", "ME", "CE", "IT", "CSBS", "AIML"]
    cities = [
        "Hyderabad", "Bengaluru", "Chennai", "Pune", "Mysuru", "Vijayawada",
        "Kochi", "Coimbatore", "Mumbai", "Delhi", "Jaipur", "Kolkata",
    ]
    companies = [
        "Northstar Digital", "BluePeak Systems", "Cedarline Analytics",
        "OrbitWorks", "Meridian Cloud", "BrightPath AI", "Summit Software",
        "Riverstone Tech", "Pioneer Networks", "Evergreen Data",
        "Copperfield Labs", "Skybridge Solutions", "Silveroak Consulting",
        "Westwind Robotics", "Lighthouse Systems", "Maplewave Technologies",
        "Granite Bay Software", "Redwood Innovations", "Clearwater Cyber",
        "HorizonStack", "Keystone Mobility", "Sunrise Fintech",
        "Vertex Manufacturing", "Oakwell HealthTech", "Cobalt Commerce",
    ]
    skills = [
        "Python;SQL;Power BI", "Java;Spring;REST APIs",
        "C++;Embedded Systems;MATLAB", "Python;Django;PostgreSQL",
        "JavaScript;React;Node.js", "Excel;SQL;Tableau",
        "AWS;Docker;Kubernetes", "C#;.NET;Azure",
        "Python;Machine Learning;Pandas", "Figma;HTML;CSS",
    ]

    rows = []
    for index in range(1, BASE_ROW_COUNT + 1):
        batch = 2022 + ((index - 1) % 4)
        placed = index % 5 != 0
        rows.append({
            "roll_no": f"DUPTEST-{index:04d}",
            "name": (
                f"{randomizer.choice(first_names)} "
                f"{randomizer.choice(last_names)} {index:04d}"
            ),
            "department": randomizer.choice(departments),
            "passed_out_year": batch,
            "cgpa": round(6.0 + randomizer.random() * 3.99, 2),
            "gender": randomizer.choice(["Female", "Male", "Non-binary"]),
            "city": "" if index % 29 == 0 else randomizer.choice(cities),
            "skills": "" if index % 13 == 0 else randomizer.choice(skills),
            "training_completed": randomizer.choice(["Yes", "No"]),
            "internship_completed": randomizer.choice(["Yes", "No"]),
            "placement_status": "Placed" if placed else "Not Placed",
            "company": randomizer.choice(companies) if placed else "",
            "package_rupees": (
                randomizer.randrange(300_000, 1_800_001, 10_000) if placed else 0
            ),
        })

    duplicate_rows = [dict(row) for row in rows[:DUPLICATE_ROW_COUNT]]
    return rows + duplicate_rows


def write_delimited(path, rows, delimiter):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Student outcomes"
    sheet.append(FIELDS)
    for row in rows:
        sheet.append([row[field] for field in FIELDS])
    workbook.save(path)


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = build_rows()

    write_delimited(OUTPUT_DIR / "college_repeats_525.csv", rows, ",")
    write_delimited(OUTPUT_DIR / "college_repeats_525.tsv", rows, "\t")
    (OUTPUT_DIR / "college_repeats_525.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUTPUT_DIR / "college_repeats_525.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )
    write_xlsx(OUTPUT_DIR / "college_repeats_525.xlsx", rows)

    notes = (
        "Synthetic duplicate and repetition import samples\n"
        "==================================================\n"
        f"Source rows per file: {len(rows)}\n"
        f"Unique rows after exact deduplication: {BASE_ROW_COUNT}\n"
        f"Exact duplicate rows included: {DUPLICATE_ROW_COUNT}\n"
        f"Placed unique students: {BASE_ROW_COUNT - BASE_ROW_COUNT // 5}\n"
        "Repeated departments, companies, skills, and status values are intentional.\n"
        "Some optional city and skills cells are blank for quality-profile checks.\n"
        "All five formats contain the same records; upload one file at a time.\n"
    )
    (OUTPUT_DIR / "README.txt").write_text(notes, encoding="utf-8")
    print(notes)


if __name__ == "__main__":
    main()
