"""Universal tabular ingestion, quality profiling, and dimensional sync."""

import json
import re

import pandas as pd
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from tnp.models import (
    Company,
    Placement,
    Student,
    WarehouseDataset,
    WarehouseRecord,
)

MAX_DATASET_ROWS = 100_000
MAX_DATASET_COLUMNS = 250


COLUMN_ALIASES = {
    "roll_number": "roll_no",
    "rollnumber": "roll_no",
    "student_id": "roll_no",
    "student_roll_no": "roll_no",
    "student_roll_number": "roll_no",
    "student_rollno": "roll_no",
    "student_number": "roll_no",
    "registration_number": "roll_no",
    "registration_no": "roll_no",
    "reg_no": "roll_no",
    "usn": "roll_no",
    "student_name": "name",
    "full_name": "name",
    "student_full_name": "name",
    "dept": "department",
    "branch": "department",
    "course": "department",
    "program": "department",
    "programme": "department",
    "department_name": "department",
    "academic_program": "department",
    "cgpa_score": "cgpa",
    "academic_year": "year",
    "study_year": "year",
    "graduation_year": "year",
    "passing_year": "year",
    "passed_out_year": "year",
    "pass_out_year": "year",
    "passout_year": "year",
    "passedoutyear": "year",
    "company": "company_name",
    "employer": "company_name",
    "employer_name": "company_name",
    "companyname": "company_name",
    "package": "package_lpa",
    "package_in_lpa": "package_lpa",
    "stipend_lpa": "package_lpa",
    "salary_lpa": "package_lpa",
    "ctc_lpa": "package_lpa",
    "year_of_placement": "placement_year",
}

MAPPABLE_FIELDS = {
    "roll_no", "name", "department", "year", "cgpa", "email",
    "company_name", "industry", "location", "package_lpa",
    "package_rupees", "placement_year", "placement_status",
}


def suggest_header_mapping(columns):
    """Suggest source-to-warehouse header mappings using configured AI; never send rows."""
    import json
    from urllib.request import Request, urlopen
    from django.conf import settings

    provider = getattr(settings, "AI_PROVIDER", "gemini").lower()
    fields = sorted(MAPPABLE_FIELDS)
    prompt = (
        "Map source column headers to equivalent standard fields only when meaning is clear. "
        "Return JSON object mapping exact source header to one standard field. Omit uncertain headers. "
        f"Standard fields: {json.dumps(fields)}. Source headers: {json.dumps([str(c) for c in columns], ensure_ascii=False)}"
    )
    try:
        if provider == "ollama":
            base = getattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            body = {"model": getattr(settings, "OLLAMA_MODEL", "llama3.2"), "prompt": prompt, "stream": False, "format": "json"}
            request = Request(f"{base}/api/generate", data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
            with urlopen(request, timeout=90) as response:
                mapping = json.loads(json.loads(response.read().decode())["response"])
        elif provider == "gemini" and getattr(settings, "GEMINI_API_KEY", ""):
            body = {"contents":[{"parts":[{"text":prompt}]}],"generationConfig":{"responseMimeType":"application/json"}}
            request = Request("https://generativelanguage.googleapis.com/v1beta/models/" + getattr(settings,"GEMINI_MODEL","gemini-2.5-flash") + ":generateContent", data=json.dumps(body).encode(), headers={"Content-Type":"application/json","x-goog-api-key":settings.GEMINI_API_KEY})
            with urlopen(request, timeout=30) as response:
                mapping = json.loads(json.loads(response.read().decode())["candidates"][0]["content"]["parts"][0]["text"])
        else:
            return {}
        if not isinstance(mapping, dict): return {}
        allowed_columns = {str(column) for column in columns}
        candidates = [(source, target) for source, target in mapping.items()
                      if source in allowed_columns and target in MAPPABLE_FIELDS]
        # Do not discard every useful suggestion if the model ambiguously maps
        # two headers to one target; omit only the conflicting target.
        target_counts = {}
        for _source, target in candidates:
            target_counts[target] = target_counts.get(target, 0) + 1
        return {source: target for source, target in candidates if target_counts[target] == 1}
    except Exception:
        return {}


def summarize_dataset_with_ai(dataset):
    """Generate plain-language dataset insights from aggregate field profiles only."""
    import json
    from urllib.request import Request, urlopen
    from django.conf import settings
    provider = getattr(settings, "AI_PROVIDER", "gemini").lower()
    profile = dataset.field_profile
    prompt = ("Summarize this dataset schema and aggregate quality profile. Give 3-5 concise, "
              "evidence-based observations and useful next analyses. Do not infer individual-level facts. "
              f"Dataset rows: {dataset.stored_rows}; fields: {json.dumps(profile, ensure_ascii=False)}")
    try:
        if provider == "ollama":
            url = getattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/api/generate"
            body = {"model": getattr(settings,"OLLAMA_MODEL","llama3.2"), "prompt":prompt, "stream":False}
            request = Request(url, data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
            with urlopen(request, timeout=120) as response: return json.loads(response.read().decode())["response"][:4000]
        if provider == "gemini" and getattr(settings,"GEMINI_API_KEY",""):
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + getattr(settings,"GEMINI_MODEL","gemini-2.5-flash") + ":generateContent"
            body = {"contents":[{"parts":[{"text":prompt}]}]}
            request = Request(url, data=json.dumps(body).encode(), headers={"Content-Type":"application/json","x-goog-api-key":settings.GEMINI_API_KEY})
            with urlopen(request, timeout=30) as response: return json.loads(response.read().decode())["candidates"][0]["content"]["parts"][0]["text"][:4000]
    except Exception:
        return "AI insights could not be generated. Check the configured provider and try again."
    return "Configure AI_PROVIDER as gemini or ollama to generate insights."


def _valid_email(value):
    if pd.isna(value) or not str(value).strip():
        return True
    try:
        validate_email(str(value).strip())
    except ValidationError:
        return False
    return True


def _parse_package(series, rupees=False):
    text = series.astype("string").str.lower().str.replace(
        r"inr|₹|rs\.?|,|\s", "", regex=True
    )
    values = pd.to_numeric(text, errors="coerce")
    return values / 100000 if rupees else pd.to_numeric(
        text.str.replace("lpa", "", regex=False), errors="coerce"
    )


def normalize_columns(df):
    """Create stable, readable field names and apply common aliases."""
    normalized = []
    used = set()
    for raw_name in df.columns:
        name = re.sub(r"[^\w]+", "_", str(raw_name).strip().lower())
        name = re.sub(r"_+", "_", name).strip("_") or "column"
        name = COLUMN_ALIASES.get(name, name)
        base = name
        suffix = 2
        while name in used:
            name = f"{base}_{suffix}"
            suffix += 1
        used.add(name)
        normalized.append(name)
    result = df.copy()
    result.columns = normalized
    return result


def _read_tabular_file(uploaded_file):
    filename = uploaded_file.name.lower()
    if filename.endswith(".csv"):
        # Preserve identifiers such as roll numbers with leading zeroes.
        # The default comma parser handles quoted commas and avoids separator
        # sniffing against binary upload streams.
        return pd.read_csv(uploaded_file, dtype=str, encoding="utf-8-sig")
    if filename.endswith(".tsv"):
        return pd.read_csv(uploaded_file, sep="\t", dtype=str)
    if filename.endswith((".xlsx", ".xls", ".xlsm")):
        # Keep identifiers such as roll numbers as text instead of letting
        # Excel's type inference strip leading zeroes or append .0.
        return pd.read_excel(uploaded_file, dtype=str)
    if filename.endswith((".jsonl", ".ndjson")):
        return pd.read_json(uploaded_file, lines=True)
    if filename.endswith(".json"):
        payload = json.load(uploaded_file)
        if isinstance(payload, list):
            frame = pd.DataFrame(payload)
        elif isinstance(payload, dict):
            rows = next(
                (
                    payload[key]
                    for key in ("data", "records", "results", "items", "rows")
                    if isinstance(payload.get(key), list)
                ),
                None,
            )
            if rows is not None:
                frame = pd.DataFrame(rows)
            else:
                try:
                    frame = pd.DataFrame(payload)
                except ValueError:
                    frame = pd.DataFrame([payload])
        else:
            raise ValueError("JSON data must contain an object or an array of records.")
        for column in frame.columns:
            if frame[column].map(lambda value: isinstance(value, (dict, list))).any():
                frame[column] = frame[column].map(
                    lambda value: json.dumps(value, ensure_ascii=False)
                    if isinstance(value, (dict, list)) else value
                )
        return frame
    raise ValueError(
        "Unsupported file type. Upload a CSV, TSV, Excel, JSON, or JSONL file."
    )


def detect_dataset(df, opportunity_type=None):
    """Infer the existing college dimensions when their fields are present."""
    columns = set(df.columns)
    if {"roll_no", "name", "department", "year", "cgpa"}.issubset(columns):
        return "student"
    if {"roll_no", "company_name"}.issubset(columns) and (
        {"package_lpa", "package_rupees"} & columns
    ):
        return "placement"
    if opportunity_type == "internship" and {"roll_no", "company_name"}.issubset(columns) and (
        {"placement_year", "year"} & columns
    ):
        return "placement"
    if {"company_name"}.issubset(columns):
        return "company"
    return "general"


def _clean_dataframe(df, column_mapping=None):
    """Trim text, normalize blank values, and remove empty/exact duplicate rows."""
    frame = normalize_columns(df)
    mapping = column_mapping or {}
    if mapping:
        if not isinstance(mapping, dict):
            raise ValueError("Column mapping must be an object of source and target fields.")
        if any(source not in frame.columns for source in mapping):
            raise ValueError("A mapped source column is no longer present in this file. Preview it again.")
        if any(target not in MAPPABLE_FIELDS for target in mapping.values()):
            raise ValueError("A column was mapped to an unsupported warehouse field.")
        if len(set(mapping.values())) != len(mapping.values()):
            raise ValueError("Map each warehouse field from only one source column.")
        existing_targets = set(frame.columns) - set(mapping.keys())
        conflicts = set(mapping.values()) & existing_targets
        if conflicts:
            names = ", ".join(sorted(conflicts))
            raise ValueError(f"The mapped field(s) {names} already exist in the file. Keep or remap one source column.")
        frame = frame.rename(columns=mapping)
    for column in frame.columns:
        if not (
            pd.api.types.is_object_dtype(frame[column].dtype)
            or pd.api.types.is_string_dtype(frame[column].dtype)
        ):
            continue

        def clean_cell(value):
            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            if isinstance(value, str):
                value = value.strip()
                return value if value else pd.NA
            return value

        frame[column] = frame[column].map(clean_cell)
    missing_values = int(frame.isna().sum().sum())
    total_rows = len(frame)
    frame = frame.dropna(how="all").dropna(axis=1, how="all").copy()

    # Placement exports often call their placement year simply "year". Apply
    # this alias only when the rest of the placement signature is present.
    placement_signature = {"roll_no", "company_name", "package_lpa"}
    if (
        placement_signature.issubset(frame.columns)
        and "placement_year" not in frame.columns
        and "year" in frame.columns
    ):
        if {"roll_no", "name", "cgpa"}.issubset(frame.columns):
            calendar_years = pd.to_numeric(
                frame["year"].astype(str).str.extract(r"(20\d{2})", expand=False),
                errors="coerce",
            ).between(1900, 2100)
            if calendar_years.any():
                frame["placement_year"] = pd.NA
                frame.loc[calendar_years, "placement_year"] = frame.loc[calendar_years, "year"]
        else:
            frame = frame.rename(columns={"year": "placement_year"})

    before_deduplication = len(frame)
    frame = frame.drop_duplicates(keep="first").copy()
    duplicate_rows = before_deduplication - len(frame)
    return frame, total_rows, duplicate_rows, missing_values


def _field_profile(df):
    profiles = []
    for column in df.columns:
        values = df[column]
        profile = {
            "name": str(column),
        "type": str(values.dtype),
            "missing": int(values.isna().sum()),
            "distinct": int(values.nunique(dropna=True)),
        }
        sensitive_key = bool(re.search(
            r"(?:^|_)(?:id|roll|name|email|phone|mobile|registration)(?:_|$)",
            str(column).lower(),
        ))
        if not sensitive_key:
            numeric = pd.to_numeric(values, errors="coerce").dropna()
            if not numeric.empty:
                profile["type"] = "numeric"
                profile.update({
                    "minimum": float(numeric.min()),
                    "maximum": float(numeric.max()),
                    "sum": float(numeric.sum()),
                    "average": round(float(numeric.mean()), 3),
                })
        profiles.append(profile)
    return profiles


def _preview_quality_checks(df, opportunity_type):
    """Summarize canonical mapping readiness without writing any rows."""
    checks = []
    columns = set(df.columns)
    student_columns = {"roll_no", "name", "department", "year", "cgpa"}
    valid_student_rolls = set()
    existing_student_rolls = set()
    if student_columns.issubset(columns):
        students = df.copy()
        year_labels = {
            "first year": "1", "1st year": "1", "year 1": "1",
            "second year": "2", "2nd year": "2", "year 2": "2",
            "third year": "3", "3rd year": "3", "year 3": "3",
            "fourth year": "4", "4th year": "4", "year 4": "4",
            "fifth year": "5", "5th year": "5", "year 5": "5",
            "sixth year": "6", "6th year": "6", "year 6": "6",
        }
        year_values = pd.to_numeric(
            students["year"].astype(str).str.strip().str.lower().replace(year_labels),
            errors="coerce",
        )
        cgpa_values = pd.to_numeric(students["cgpa"], errors="coerce")
        valid = (
            students["roll_no"].notna()
            & students["roll_no"].astype(str).str.strip().ne("")
            & students["roll_no"].astype(str).str.strip().str.len().le(30)
            & students["name"].notna()
            & students["name"].astype(str).str.strip().ne("")
            & students["name"].astype(str).str.len().le(100)
            & students["department"].notna()
            & students["department"].astype(str).str.strip().ne("")
            & students["department"].astype(str).str.len().le(100)
            & year_values.notna()
            & (year_values.between(1, 6) | year_values.between(1900, 2100))
            & year_values.mod(1).eq(0)
            & cgpa_values.between(0, 10)
        )
        if "email" in columns:
            valid &= students["email"].map(_valid_email)
        valid_student_rows = students.loc[valid].copy()
        valid_student_rows["_roll_key"] = (
            valid_student_rows["roll_no"].astype(str).str.strip().str.casefold()
        )
        valid_student_rolls = set(valid_student_rows["_roll_key"])
        duplicate_student_keys = max(0, len(valid_student_rows) - len(valid_student_rolls))
        student_identity_fields = ["name", "department", "year", "cgpa"]
        if "email" in columns:
            student_identity_fields.append("email")
        conflicting_student_keys = int(
            valid_student_rows.groupby("_roll_key")[student_identity_fields]
            .nunique(dropna=False).gt(1).any(axis=1).sum()
        )
        if valid_student_rolls:
            existing_student_rolls = set(
                value.casefold()
                for value in Student.objects.values_list("roll_no", flat=True)
            )
        rejected = int(len(students) - valid.sum())
        missing_roll = int(students["roll_no"].isna().sum() + students["roll_no"].astype(str).str.strip().eq("").sum())
        missing_name = int(students["name"].isna().sum() + students["name"].astype(str).str.strip().eq("").sum())
        checks.append({
            "status": "ready" if rejected == 0 and duplicate_student_keys == 0 else "warning",
            "label": "Student dimension",
            "detail": f"{int(valid.sum())} of {len(students)} rows meet the student field rules; {rejected} will be skipped for invalid or missing required values ({missing_roll} missing roll numbers, {missing_name} missing names). {duplicate_student_keys} repeated roll numbers will use the first row ({conflicting_student_keys} have conflicting student details).",
        })
        checks.append({
            "status": "info",
            "label": "Student import impact",
            "detail": f"Will add {len(valid_student_rolls - existing_student_rolls)} students and refresh {len(valid_student_rolls & existing_student_rolls)} existing student records.",
        })

    if "company_name" in columns:
        names = df["company_name"].astype(str).str.strip()
        present = (
            df["company_name"].notna()
            & names.ne("")
            & ~names.str.lower().isin({"-", "none", "nan", "<na>"})
        )
        company_valid = names.str.len().le(150)
        if "industry" in columns:
            company_valid &= df["industry"].isna() | df["industry"].astype(str).str.len().le(100)
        if "location" in columns:
            company_valid &= df["location"].isna() | df["location"].astype(str).str.len().le(100)
        invalid_companies = int((present & ~company_valid).sum())
        valid_companies = int((present & company_valid).sum())
        missing_company_names = int((~present).sum())
        company_keys = names.loc[present & company_valid].str.casefold()
        duplicate_company_keys = max(0, len(company_keys) - company_keys.nunique())
        existing_company_keys = {
            value.casefold() for value in Company.objects.values_list("company_name", flat=True)
        }
        unique_company_keys = set(company_keys)
        companies_to_add = len(unique_company_keys - existing_company_keys)
        companies_to_update = len(unique_company_keys & existing_company_keys)
        checks.append({
            "status": "ready" if invalid_companies == 0 and duplicate_company_keys == 0 and missing_company_names == 0 else "warning",
            "label": "Company dimension",
            "detail": f"{valid_companies} employer values meet the field limits; {missing_company_names} rows have no company name and cannot create a company, {invalid_companies} names are too long to load, and {duplicate_company_keys} repeat employer names will use the first row.",
        })
        checks.append({
            "status": "info",
            "label": "Company import impact",
            "detail": f"Will add {companies_to_add} new companies, update {companies_to_update} existing companies, skip {missing_company_names + invalid_companies} rows with missing or invalid company values, and ignore {duplicate_company_keys} duplicate company names.",
        })

    year_column = "placement_year" if "placement_year" in columns else "year" if "year" in columns else None
    package_column = "package_lpa" if "package_lpa" in columns else "package_rupees" if "package_rupees" in columns else None
    has_placement_keys = {"roll_no", "company_name"}.issubset(columns)
    if has_placement_keys and year_column and (package_column or opportunity_type == "internship"):
        placements = df.copy()
        years = pd.to_numeric(
            placements[year_column].astype(str).str.extract(r"(20\d{2})", expand=False),
            errors="coerce",
        )
        if package_column == "package_rupees":
            packages = _parse_package(placements[package_column], rupees=True)
        elif package_column:
            packages = _parse_package(placements[package_column])
        else:
            packages = pd.Series(0, index=placements.index, dtype="float64")
        if opportunity_type == "internship":
            packages = packages.fillna(0)
        valid = (
            placements["roll_no"].notna()
            & placements["roll_no"].astype(str).str.strip().ne("")
            & placements["company_name"].notna()
            & placements["company_name"].astype(str).str.strip().ne("")
            & placements["company_name"].astype(str).str.len().le(150)
            & ~placements["company_name"].astype(str).str.lower().isin({"-", "none", "nan", "<na>"})
            & years.between(2000, 2100)
            & (packages.ge(0) if opportunity_type == "internship" else packages.gt(0))
            & packages.le(9999.99)
        )
        if "placement_status" in columns:
            status = placements["placement_status"].astype(str).str.strip().str.lower()
            valid &= status.isin({"placed", "yes", "true", "1", "offer accepted"})
        missing_roll = int((placements["roll_no"].isna() | placements["roll_no"].astype(str).str.strip().eq("")).sum())
        eligible = placements.loc[valid].copy()
        eligible["_placement_year"] = years.loc[valid]
        eligible["_roll_key"] = eligible["roll_no"].astype(str).str.strip().str.casefold()
        eligible["_company_key"] = eligible["company_name"].astype(str).str.strip().str.casefold()
        eligible = eligible.drop_duplicates(subset=["_roll_key", "_company_key", "_placement_year"], keep="first")
        student_keys = {value.casefold() for value in Student.objects.values_list("roll_no", flat=True)} | valid_student_rolls
        known_student_rows = eligible[eligible["_roll_key"].isin(student_keys)]
        candidate_keys = {
            (row["_roll_key"], row["_company_key"], int(row["_placement_year"]), opportunity_type)
            for _, row in known_student_rows.iterrows()
        }
        existing_placement_keys = set()
        if candidate_keys:
            years_in_file = {key[2] for key in candidate_keys}
            existing_placement_keys = {
                (p.student.roll_no.casefold(), p.company.company_name.casefold(), p.placement_year, p.opportunity_type)
                for p in Placement.objects.filter(placement_year__in=years_in_file, opportunity_type=opportunity_type).select_related("student", "company")
                if (p.student.roll_no.casefold(), p.company.company_name.casefold(), p.placement_year, p.opportunity_type) in candidate_keys
            }
        checks.append({
            "status": "info",
            "label": "Placement import impact",
            "detail": f"Will add {len(candidate_keys - existing_placement_keys)} placements, update {len(candidate_keys & existing_placement_keys)} existing placements, skip {len(df) - len(known_student_rows)} rows that are invalid, missing a roll number, or reference an unknown student, and ignore {max(0, int(valid.sum()) - len(eligible))} duplicate placement rows.",
        })
    elif not checks:
        checks.append({
            "status": "info",
            "label": "Canonical mapping",
            "detail": "No standard student or placement field set was detected. Cleaned rows will be kept in the data catalog.",
        })
    return checks


def _sync_student_dimension(df):
    frame = df.copy()
    year_labels = {
        "first year": "1", "1st year": "1", "year 1": "1",
        "second year": "2", "2nd year": "2", "year 2": "2",
        "third year": "3", "3rd year": "3", "year 3": "3",
        "fourth year": "4", "4th year": "4", "year 4": "4",
        "fifth year": "5", "5th year": "5", "year 5": "5",
        "sixth year": "6", "6th year": "6", "year 6": "6",
    }
    student_year = frame["year"].astype(str).str.strip().str.lower()
    frame["year"] = pd.to_numeric(
        student_year.replace(year_labels), errors="coerce"
    )
    frame["cgpa"] = pd.to_numeric(frame["cgpa"], errors="coerce")
    year_valid = frame["year"].between(1, 6) | frame["year"].between(2000, 2100)
    valid = (
        frame["roll_no"].notna()
        & frame["name"].notna()
        & frame["department"].notna()
        & frame["roll_no"].astype(str).str.strip().str.len().le(30)
        & frame["name"].astype(str).str.strip().str.len().le(100)
        & frame["department"].astype(str).str.strip().str.len().le(100)
        & frame["year"].notna()
        & frame["cgpa"].notna()
        & year_valid
        & frame["year"].mod(1).eq(0)
        & frame["cgpa"].between(0, 10)
    )
    if "email" in frame.columns:
        valid &= frame["email"].map(_valid_email)
    frame = frame.loc[valid].copy()
    for column in ("roll_no", "name", "department"):
        frame[column] = frame[column].astype(str).str.strip()
    frame = frame[
        frame["roll_no"].ne("")
        & frame["name"].ne("")
        & frame["department"].ne("")
    ].copy()
    frame["_roll_key"] = frame["roll_no"].str.casefold()
    frame = frame.drop_duplicates(subset=["_roll_key"], keep="first")

    existing = {
        item.roll_no.casefold(): item
        for item in Student.objects.all()
    }
    records = []
    updates = []
    for _, row in frame.iterrows():
        email = row.get("email", "")
        email = str(email).strip() if pd.notna(email) else ""
        student = existing.get(row["_roll_key"])
        if student is None:
            records.append(Student(
                roll_no=row["roll_no"],
                name=row["name"],
                department=row["department"],
                year=int(row["year"]),
                cgpa=float(row["cgpa"]),
                email=email,
            ))
            continue
        student.name = row["name"]
        student.department = row["department"]
        student.year = int(row["year"])
        student.cgpa = float(row["cgpa"])
        if "email" in frame.columns and email:
            student.email = email
        updates.append(student)
    Student.objects.bulk_create(records, ignore_conflicts=True)
    if updates:
        Student.objects.bulk_update(
            updates, ("name", "department", "year", "cgpa", "email"), batch_size=500
        )
    return len(frame)


def _sync_company_dimension(df):
    frame = df.dropna(subset=["company_name"]).copy()
    frame["company_name"] = frame["company_name"].astype(str).str.strip()
    valid_names = frame["company_name"].str.len().le(150)
    if "industry" in frame.columns:
        valid_names &= frame["industry"].isna() | frame["industry"].astype(str).str.len().le(100)
    if "location" in frame.columns:
        valid_names &= frame["location"].isna() | frame["location"].astype(str).str.len().le(100)
    frame = frame[
        valid_names
        & frame["company_name"].str.lower().ne("")
        & ~frame["company_name"].str.lower().isin({"-", "none", "nan", "<na>"})
    ].copy()
    frame["_company_key"] = frame["company_name"].str.casefold()
    frame = frame.drop_duplicates(subset=["_company_key"], keep="first")
    existing = {
        item.company_name.casefold(): item
        for item in Company.objects.all()
    }
    records = []
    updates = []
    for _, row in frame.iterrows():
        industry = row.get("industry", "")
        location = row.get("location", "")
        industry = str(industry).strip() if pd.notna(industry) else ""
        location = str(location).strip() if pd.notna(location) else ""
        company = existing.get(row["_company_key"])
        if company is None:
            records.append(Company(
                company_name=row["company_name"], industry=industry, location=location,
            ))
            continue
        if "industry" in frame.columns and industry:
            company.industry = industry
        if "location" in frame.columns and location:
            company.location = location
        updates.append(company)
    Company.objects.bulk_create(records, ignore_conflicts=True)
    if updates:
        Company.objects.bulk_update(updates, ("industry", "location"), batch_size=500)
    return len(frame)


def _sync_placement_dimension(df, opportunity_type="job"):
    frame = df.copy()
    if "package_lpa" not in frame.columns and "package_rupees" in frame.columns:
        frame["package_lpa"] = _parse_package(frame["package_rupees"], rupees=True)
    if "package_lpa" not in frame.columns and opportunity_type == "internship":
        frame["package_lpa"] = 0
    if "placement_year" not in frame.columns and "year" in frame.columns:
        frame["placement_year"] = frame["year"]
    if "placement_year" not in frame.columns or "package_lpa" not in frame.columns:
        return 0, len(df), "The placement year column could not be identified."

    frame["roll_no"] = frame["roll_no"].astype("string").str.strip()
    frame["company_name"] = frame["company_name"].astype("string").str.strip()
    frame["_roll_key"] = frame["roll_no"].str.casefold()
    frame["_company_key"] = frame["company_name"].str.casefold()
    frame["package_lpa"] = _parse_package(frame["package_lpa"])
    if opportunity_type == "internship":
        frame["package_lpa"] = frame["package_lpa"].fillna(0)
    placement_years = frame["placement_year"].astype(str).str.extract(
        r"(20\d{2})", expand=False
    )
    frame["placement_year"] = pd.to_numeric(placement_years, errors="coerce")
    if "placement_status" in frame.columns:
        placed_status = frame["placement_status"].astype(str).str.strip().str.lower()
        frame = frame.loc[
            placed_status.isin({"placed", "yes", "true", "1", "offer accepted"})
        ].copy()
    valid = (
        frame["roll_no"].notna()
        & frame["company_name"].notna()
        & frame["company_name"].str.lower().ne("")
        & ~frame["company_name"].str.lower().isin({"-", "none", "nan", "<na>"})
        & (frame["package_lpa"].ge(0) if opportunity_type == "internship" else frame["package_lpa"].gt(0))
        & frame["package_lpa"].le(9999.99)
        & frame["placement_year"].between(2000, 2100)
    )
    frame = frame.loc[valid].copy()
    frame = frame.drop_duplicates(
        subset=["_roll_key", "_company_key", "placement_year"], keep="first"
    )

    students = {
        item.roll_no.casefold(): item
        for item in Student.objects.all()
    }
    companies = {
        item.company_name.casefold(): item
        for item in Company.objects.all()
    }
    keys = list(zip(
        frame["_roll_key"].tolist(),
        frame["_company_key"].tolist(),
        frame["placement_year"].astype(int).tolist(),
        [opportunity_type] * len(frame),
    ))
    existing_placements = {}
    roll_keys = set(frame["_roll_key"])
    company_keys = set(frame["_company_key"])
    for item in Placement.objects.filter(
        placement_year__in=frame["placement_year"].astype(int).tolist(),
        opportunity_type=opportunity_type,
    ).select_related("student", "company"):
        key = (item.student.roll_no.casefold(), item.company.company_name.casefold(),
               item.placement_year, item.opportunity_type)
        if key[0] in roll_keys and key[1] in company_keys:
            existing_placements[key] = item
    records = []
    updates = []
    mapped_rows = 0
    for (_, row), key in zip(frame.iterrows(), keys):
        student = students.get(key[0])
        company = companies.get(key[1])
        if student is None or company is None:
            continue
        mapped_rows += 1
        existing = existing_placements.get(key)
        if existing is not None:
            existing.package_lpa = float(row["package_lpa"])
            existing.status = "Placed"
            updates.append(existing)
            continue
        placement = Placement(
            student=student,
            company=company,
            package_lpa=float(row["package_lpa"]),
            placement_year=key[2],
            opportunity_type=key[3],
            status="Placed",
        )
        records.append(placement)
        existing_placements[key] = placement
    Placement.objects.bulk_create(records, ignore_conflicts=True)
    if updates:
        Placement.objects.bulk_update(updates, ("package_lpa", "status"), batch_size=500)
    sync_note = (
        "Placement records must reference student and company keys already "
        "loaded into the warehouse."
        if mapped_rows < len(frame)
        else ""
    )
    return mapped_rows, max(0, len(frame) - mapped_rows), sync_note


def load_dataset(
    uploaded_file,
    passed_out_year=None,
    department=None,
    opportunity_type=None,
    preview_only=False,
    column_mapping=None,
):
    """Clean and store any tabular file, then sync recognized TNP dimensions."""
    department = str(department or "").strip()
    if not department:
        raise ValueError("Select or enter the department for this dataset.")
    if opportunity_type not in {"internship", "job"}:
        raise ValueError("Choose whether this dataset is for internships or jobs.")
    if isinstance(column_mapping, str):
        try:
            column_mapping = json.loads(column_mapping or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Column mapping data is invalid. Preview the file again.") from exc
    if column_mapping is not None and not isinstance(column_mapping, dict):
        raise ValueError("Column mapping must be an object of source and target fields.")

    source = _read_tabular_file(uploaded_file)
    if source.empty:
        raise ValueError("The uploaded file contains no data rows.")
    if len(source) > MAX_DATASET_ROWS or len(source.columns) > MAX_DATASET_COLUMNS:
        raise ValueError("Dataset exceeds the supported limit of 100,000 rows and 250 columns.")

    explicit_cohort_headers = {
        "passed_out_year", "pass_out_year", "passout_year", "passedoutyear",
        "graduation_year", "passing_year",
    }
    source_headers = {
        re.sub(r"_+", "_", re.sub(
            r"[^\w]+", "_", str(column).strip().lower()
        )).strip("_")
        for column in source.columns
    }
    has_explicit_cohort_year = bool(source_headers & explicit_cohort_headers)

    df, total_rows, duplicate_rows, missing_values = _clean_dataframe(
        source, column_mapping
    )
    if df.empty or len(df.columns) == 0:
        raise ValueError("No non-empty rows or columns remain after cleaning.")

    if passed_out_year is not None:
        try:
            passed_out_year = int(passed_out_year)
        except (TypeError, ValueError) as exc:
            raise ValueError("Passed-out year must be a four-digit year.") from exc
        if not 1900 <= passed_out_year <= 2100:
            raise ValueError("Passed-out year must be between 1900 and 2100.")
        if not has_explicit_cohort_year:
            if (
                "year" in df.columns
                and "placement_year" in df.columns
                and {"roll_no", "name", "cgpa"}.issubset(df.columns)
            ):
                original_year = pd.to_numeric(df["year"], errors="coerce")
                non_calendar_years = ~original_year.between(1900, 2100)
                if non_calendar_years.any():
                    df["study_year"] = pd.NA
                    df.loc[non_calendar_years, "study_year"] = df.loc[non_calendar_years, "year"]
                df["year"] = passed_out_year
            elif "year" not in df.columns:
                df["year"] = passed_out_year
            else:
                year_values = pd.to_numeric(df["year"], errors="coerce")
                calendar_years = year_values.between(1900, 2100)
                if not calendar_years.any():
                    df["study_year"] = df["year"]
                    df["year"] = passed_out_year
                else:
                    if (~calendar_years).any():
                        df["study_year"] = pd.NA
                        df.loc[~calendar_years, "study_year"] = df.loc[~calendar_years, "year"]
                    df.loc[~calendar_years, "year"] = passed_out_year

    # The upload form supplies authoritative dataset metadata that can fill a
    # missing department field in otherwise recognizable student exports.
    if "department" not in df.columns and {
        "roll_no", "name", "year", "cgpa"
    }.issubset(df.columns):
        df["department"] = department
    elif "department" in df.columns:
        df["department"] = df["department"].fillna(department)

    # Do not silently accept incomplete TNP-shaped files as generic imports.
    # Arbitrary datasets with unrelated columns remain fully supported.
    columns_present = set(df.columns)
    student_signals = columns_present & {"roll_no", "cgpa", "year", "email"}
    if student_signals and ("roll_no" in columns_present or "cgpa" in columns_present):
        missing = sorted({"roll_no", "name"} - columns_present)
        if missing:
            raise ValueError(
                "Student import is missing required column(s): "
                + ", ".join(missing)
                + ". Map the correct headers in preview before importing."
            )
    placement_signals = bool(columns_present & {"company_name", "package_lpa", "package_rupees", "placement_year"})
    if placement_signals and (columns_present & {"package_lpa", "package_rupees", "placement_year"}):
        missing = sorted({"roll_no", "company_name"} - columns_present)
        if missing:
            raise ValueError(
                "Placement import is missing required column(s): "
                + ", ".join(missing)
                + ". Map the correct headers in preview before importing."
            )

    data_domain = detect_dataset(df, opportunity_type)
    field_profile = _field_profile(df)
    records = json.loads(df.to_json(
        orient="records", date_format="iso", force_ascii=False
    ))
    rejected_rows = max(0, total_rows - len(records) - duplicate_rows)
    sync_note = ""

    if preview_only:
        return {
            "dataset_type": data_domain,
            "total_rows": total_rows,
            "loaded_rows": len(records),
            "rejected_rows": rejected_rows,
            "duplicate_rows": duplicate_rows,
            "missing_values": missing_values,
            "column_count": len(df.columns),
            "columns": list(df.columns),
            "quality_checks": _preview_quality_checks(df, opportunity_type),
            "sample_rows": records[:5],
        }

    with transaction.atomic():
        dataset = WarehouseDataset.objects.create(
            filename=uploaded_file.name[:255],
            data_domain=data_domain,
            department=department,
            opportunity_type=opportunity_type,
            total_rows=total_rows,
            stored_rows=len(records),
            duplicate_rows=duplicate_rows,
            rejected_rows=rejected_rows,
            missing_values=missing_values,
            columns=list(df.columns),
            field_profile=field_profile,
        )
        WarehouseRecord.objects.bulk_create(
            [
                WarehouseRecord(
                    dataset=dataset,
                    row_number=index,
                    data=row,
                )
                for index, row in enumerate(records, start=1)
            ],
            batch_size=500,
        )

        canonical_loaded_rows = 0
        canonical_rejected_rows = 0
        columns = set(df.columns)
        has_student_dimension = {
            "roll_no", "name", "department", "year", "cgpa"
        }.issubset(columns)
        has_company_dimension = "company_name" in columns
        has_placement_dimension = (
            {"roll_no", "company_name"}.issubset(columns)
            and (
                bool({"package_lpa", "package_rupees"} & columns)
                or opportunity_type == "internship"
            )
            and bool({"placement_year", "year"} & columns)
        )
        if data_domain != "general" or has_company_dimension:
            try:
                with transaction.atomic():
                    if has_student_dimension:
                        canonical_loaded_rows = _sync_student_dimension(df)
                        canonical_rejected_rows = max(
                            0, len(df) - canonical_loaded_rows
                        )
                    company_loaded_rows = 0
                    if has_company_dimension:
                        company_loaded_rows = _sync_company_dimension(df)
                    if has_placement_dimension:
                        placement_loaded, placement_rejected, placement_note = (
                            _sync_placement_dimension(df, opportunity_type)
                        )
                        if not has_student_dimension:
                            canonical_loaded_rows = placement_loaded
                            canonical_rejected_rows = placement_rejected
                        sync_note = placement_note
                    elif data_domain == "company" and not has_student_dimension:
                        canonical_loaded_rows = company_loaded_rows
                        canonical_rejected_rows = max(
                            0, len(df) - canonical_loaded_rows
                        )
            except Exception as exc:
                # Preserve the cleaned generic dataset even when its optional
                # dimensional mapping needs user correction.
                canonical_loaded_rows = 0
                canonical_rejected_rows = len(df)
                sync_note = f"Dimension sync was skipped: {exc}"

        dataset.canonical_loaded_rows = canonical_loaded_rows
        dataset.canonical_rejected_rows = canonical_rejected_rows
        dataset.save(update_fields=(
            "canonical_loaded_rows", "canonical_rejected_rows"
        ))

    return {
        "dataset_id": dataset.pk,
        "dataset_type": data_domain,
        "total_rows": total_rows,
        "loaded_rows": len(records),
        "rejected_rows": rejected_rows,
        "duplicate_rows": duplicate_rows,
        "missing_values": missing_values,
        "column_count": len(df.columns),
        "canonical_loaded_rows": canonical_loaded_rows,
        "canonical_rejected_rows": canonical_rejected_rows,
        "sync_note": sync_note,
    }
