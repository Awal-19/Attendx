import re
from collections import Counter
from django.db import transaction
from .models import College, SchoolFaculty, Department, Programme


def _norm(val: str) -> str:
    return re.sub(r"\s+", " ", (val or "").strip())


def _parse_duration_years(raw: str) -> int:
    m = re.search(r"(\d+)", raw or "")
    if m:
        val = int(m.group(1))
        if 1 <= val <= 10:
            return val
    return 4


def _make_code(prefix: str, name: str, existing_codes: set) -> str:
    words = [w for w in re.split(r"[^A-Za-z0-9]+", name.upper()) if w and w not in ("OF", "AND", "THE", "IN", "FOR")]
    base = "".join(w[0] for w in words)[:6] or prefix
    candidate = base
    idx = 2
    while candidate in existing_codes:
        candidate = f"{base[:4]}{idx}"
        idx += 1
    existing_codes.add(candidate)
    return candidate


def import_ucc_structure(dept_rows: list[dict], prog_rows: list[dict], dry_run: bool = False) -> dict:
    """
    Idempotently upserts Colleges -> Schools/Faculties -> Departments -> Programmes.
    Does NOT auto-merge rows flagged 'Possibly same as ...' in the note column.
    Reports counts per college, school, department, and unresolved/review items.
    """
    counts = {
        "dry_run": dry_run,
        "colleges_created": 0,
        "colleges_updated": 0,
        "schools_created": 0,
        "schools_updated": 0,
        "departments_created": 0,
        "departments_updated": 0,
        "programmes_created": 0,
        "programmes_updated": 0,
        "per_college": Counter(),
        "per_school": Counter(),
        "per_department": Counter(),
        "unresolved": [],
        "flagged_duplicates": [],
    }

    existing_college_codes = set(College.objects.exclude(code__isnull=True).values_list("code", flat=True))
    existing_dept_codes = set(Department.objects.values_list("code", flat=True))
    existing_prog_codes = set(Programme.objects.values_list("code", flat=True))

    with transaction.atomic():
        dept_map = {}

        # 1. Colleges, Schools/Faculties, and Departments
        for row in dept_rows:
            dept_name = _norm(row.get("name") or row.get("department") or "")
            if not dept_name:
                continue
            college_name = _norm(row.get("college") or "")
            school_name = _norm(
                row.get("school_faculty_or_unit")
                or row.get("school")
                or row.get("school_faculty")
                or row.get("faculty")
                or ""
            )
            dept_code = _norm(row.get("code") or "") or _make_code("DEPT", dept_name, existing_dept_codes)
            dept_url = _norm(row.get("department_url") or row.get("url") or "")

            college_obj = None
            if college_name:
                college_obj = College.objects.filter(name__iexact=college_name).first()
                if not college_obj:
                    college_obj = College.objects.create(
                        name=college_name,
                        code=_make_code("COL", college_name, existing_college_codes),
                    )
                    counts["colleges_created"] += 1
                else:
                    counts["colleges_updated"] += 1

            school_obj = None
            if school_name:
                school_obj = SchoolFaculty.objects.filter(
                    college=college_obj, name__iexact=school_name
                ).first()
                if not school_obj:
                    school_obj = SchoolFaculty.objects.create(
                        name=school_name,
                        college=college_obj,
                    )
                    counts["schools_created"] += 1
                else:
                    counts["schools_updated"] += 1

            dept_obj = Department.objects.filter(name__iexact=dept_name).first()
            if not dept_obj:
                if Department.objects.filter(code=dept_code).exists():
                    dept_code = _make_code(dept_code[:4], dept_name, existing_dept_codes)
                dept_obj = Department.objects.create(
                    name=dept_name,
                    code=dept_code,
                    college=college_obj,
                    school_faculty=school_obj,
                    faculty=school_name or (college_name or "University of Cape Coast"),
                    url=dept_url,
                    is_active=True,
                )
                counts["departments_created"] += 1
            else:
                dept_obj.name = dept_name
                dept_obj.college = college_obj
                dept_obj.school_faculty = school_obj
                if school_name:
                    dept_obj.faculty = school_name
                if dept_url:
                    dept_obj.url = dept_url
                dept_obj.is_active = True
                dept_obj.save()
                counts["departments_updated"] += 1

            dept_map[dept_name] = dept_obj
            if college_name:
                counts["per_college"][college_name] += 1
            if school_name:
                counts["per_school"][school_name] += 1

        # 2. Programmes
        for row in prog_rows:
            prog_name = _norm(row.get("programme_name") or row.get("name") or row.get("programme_title") or row.get("title") or "")
            prog_url = _norm(row.get("programme_url") or row.get("url") or "") or None
            if not prog_name:
                continue

            dept_name = _norm(row.get("department") or "")
            note = _norm(row.get("note") or "")
            award = _norm(row.get("award") or "")
            award_code = _norm(row.get("award_code") or "")
            title = _norm(row.get("programme_title") or row.get("title") or prog_name)
            qual_level = _norm(row.get("qualification_level") or "Undergraduate")
            duration = _norm(row.get("duration") or "")
            study_mode = _norm(row.get("study_mode") or "")
            active_raw = _norm(row.get("active", "true")).lower()
            is_active = active_raw not in ("false", "0", "no")

            if note.lower().startswith("possibly same as"):
                counts["flagged_duplicates"].append(
                    {"name": prog_name, "url": prog_url or "", "department": dept_name, "note": note}
                )

            dept_obj = dept_map.get(dept_name) if dept_name else None
            if not dept_obj and dept_name:
                dept_obj = Department.objects.filter(name=dept_name).first()
            if not dept_obj:
                counts["unresolved"].append(
                    {
                        "name": prog_name,
                        "department": dept_name,
                        "url": prog_url or "",
                        "reason": "Missing department" if not dept_name else f"Unmatched department: {dept_name}",
                    }
                )

            prog_obj = None
            if prog_url:
                prog_obj = Programme.objects.filter(url=prog_url).first()
            if not prog_obj:
                prog_obj = Programme.objects.filter(name=prog_name).first()

            if not prog_obj:
                prog_code = _norm(row.get("code") or "") or _make_code("PRG", prog_name, existing_prog_codes)
                Programme.objects.create(
                    name=prog_name,
                    code=prog_code,
                    award=award,
                    award_code=award_code,
                    title=title,
                    qualification_level=qual_level,
                    department=dept_obj,
                    duration=duration,
                    duration_years=_parse_duration_years(duration),
                    study_mode=study_mode,
                    degree_type=award_code or award or "B.Sc.",
                    url=prog_url,
                    active=is_active,
                    note=note,
                )
                counts["programmes_created"] += 1
            else:
                prog_obj.award = award or prog_obj.award
                prog_obj.award_code = award_code or prog_obj.award_code
                prog_obj.title = title or prog_obj.title
                prog_obj.qualification_level = qual_level or prog_obj.qualification_level
                if dept_obj:
                    prog_obj.department = dept_obj
                if duration:
                    prog_obj.duration = duration
                    prog_obj.duration_years = _parse_duration_years(duration)
                if study_mode:
                    prog_obj.study_mode = study_mode
                if prog_url:
                    prog_obj.url = prog_url
                prog_obj.active = is_active
                if note:
                    prog_obj.note = note
                prog_obj.save()
                counts["programmes_updated"] += 1

            if dept_obj:
                counts["per_department"][dept_obj.name] += 1

        if dry_run:
            transaction.set_rollback(True)

    counts["per_college"] = dict(counts["per_college"])
    counts["per_school"] = dict(counts["per_school"])
    counts["per_department"] = dict(counts["per_department"])
    return counts

