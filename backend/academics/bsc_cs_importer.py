import re
from django.db import transaction
from .models import (
    CourseCatalog,
    Department,
    Programme,
    ProgrammeCourse,
    normalize_course_code,
)

DCSIT_FULL_NAME = "Department of Computer Science and Information Technology"
DEFAULT_PROGRAMME_NAME = "BSc Computer Science"


def derive_level_from_code(course_code: str) -> str | None:
    """
    Derives academic level ('100', '200', '300', '400', ...) from the first digit of the
    numeric part of a normalized course code, e.g. 'CSC 301' -> '300'.
    """
    if not course_code:
        return None
    m = re.search(r"\b(\d)\d{2}[A-Z]?\b", course_code)
    if not m:
        return None
    digit = m.group(1)
    if digit in ("1", "2", "3", "4", "5", "6"):
        return f"{digit}00"
    return None


def _resolve_department(raw_dept: str):
    cleaned = (raw_dept or "").strip()
    if not cleaned:
        return None
    if cleaned.upper() in ("DCSIT", "CSIT"):
        dept = Department.objects.filter(name__iexact=DCSIT_FULL_NAME).first()
        if dept:
            return dept
    dept = Department.objects.filter(code__iexact=cleaned).first()
    if dept:
        return dept
    return Department.objects.filter(name__iexact=cleaned).first()


def import_bsc_cs_rows(
    rows: list[dict],
    dry_run: bool = False,
    programme_name: str = DEFAULT_PROGRAMME_NAME,
) -> dict:
    """
    Idempotently imports BSc Computer Science course catalog rows:
    - Normalizes course_code (uppercase, single space).
    - Derives level from first digit of course number and reports mismatches.
    - Expands DCSIT -> Department of Computer Science and Information Technology.
    - Leaves service course departments empty (None) when not stated.
    - Imports code-less rows as INACTIVE with approval_status='NEEDS_REVIEW' and adds to review_report.
    - Reports conflicts if an existing course_code has different title/level/semester without overwriting silently.
    - Links every imported course to Programme 'BSc Computer Science' via ProgrammeCourse.
    """
    summary = {
        "dry_run": dry_run,
        "created_active": 0,
        "created_inactive": 0,
        "updated": 0,
        "unchanged": 0,
        "programme_links_created": 0,
        "level_mismatches": [],
        "conflicts": [],
        "review_report": [],
        "service_courses_without_dept": 0,
    }

    with transaction.atomic():
        programme = Programme.objects.filter(name__iexact=programme_name).first()
        seen_in_file = set()

        for idx, row in enumerate(rows, start=2):
            raw_code = (row.get("course_code") or "").strip()
            raw_title = " ".join((row.get("course_title") or "").strip().split())
            raw_credits = (row.get("credits") or "").strip()
            raw_level = (row.get("level") or "").strip()
            raw_semester = (row.get("semester") or "").strip()
            raw_dept = (row.get("department") or "").strip()
            raw_status = (row.get("status") or "ok").strip()
            raw_note = (row.get("note") or "").strip()

            if not raw_title:
                summary["review_report"].append(
                    {"row": idx, "issue": "MISSING_TITLE", "course_code": raw_code, "course_title": "", "note": raw_note}
                )
                continue

            credits = None
            if raw_credits:
                try:
                    credits = int(raw_credits)
                except ValueError:
                    credits = None

            try:
                semester = int(raw_semester or 1)
                if semester not in (1, 2):
                    semester = 1
            except ValueError:
                semester = 1

            dept = _resolve_department(raw_dept)
            if not dept:
                summary["service_courses_without_dept"] += 1

            norm_code = normalize_course_code(raw_code) if raw_code else None
            derived_level = derive_level_from_code(norm_code) if norm_code else None
            level = derived_level or (raw_level if raw_level in ("100", "200", "300", "400", "500", "600") else "100")

            if derived_level and raw_level and derived_level != raw_level:
                summary["level_mismatches"].append(
                    {
                        "row": idx,
                        "course_code": norm_code,
                        "csv_level": raw_level,
                        "derived_level": derived_level,
                    }
                )

            if not norm_code:
                existing_codeless = CourseCatalog.objects.filter(
                    course_code__isnull=True,
                    course_title__iexact=raw_title,
                    level=level,
                    semester=semester,
                ).first()
                if existing_codeless:
                    summary["unchanged"] += 1
                    catalog_obj = existing_codeless
                else:
                    catalog_obj = CourseCatalog.objects.create(
                        course_code=None,
                        course_title=raw_title,
                        credits=credits,
                        level=level,
                        semester=semester,
                        department=dept,
                        programme=programme,
                        approval_status="NEEDS_REVIEW",
                        is_active=False,
                        note=raw_note or f"Status: {raw_status}",
                    )
                    summary["created_inactive"] += 1

                summary["review_report"].append(
                    {
                        "row": idx,
                        "issue": "MISSING_COURSE_CODE",
                        "course_code": "",
                        "course_title": raw_title,
                        "level": level,
                        "semester": semester,
                        "status": raw_status,
                        "note": raw_note,
                    }
                )
            else:
                if norm_code in seen_in_file:
                    summary["conflicts"].append(
                        {"row": idx, "course_code": norm_code, "reason": "Duplicate course_code in same CSV"}
                    )
                    continue
                seen_in_file.add(norm_code)

                existing = CourseCatalog.objects.filter(course_code=norm_code).first()
                if existing:
                    diffs = []
                    if existing.course_title.strip().lower() != raw_title.lower():
                        diffs.append(f"title: {existing.course_title!r} vs {raw_title!r}")
                    if existing.level != level:
                        diffs.append(f"level: {existing.level!r} vs {level!r}")
                    if existing.semester != semester:
                        diffs.append(f"semester: {existing.semester!r} vs {semester!r}")
                    if credits is not None and existing.credits is not None and existing.credits != credits:
                        diffs.append(f"credits: {existing.credits!r} vs {credits!r}")
                    if dept is not None and existing.department_id is not None and existing.department_id != dept.id:
                        diffs.append("department differs")

                    if diffs:
                        summary["conflicts"].append(
                            {
                                "row": idx,
                                "course_code": norm_code,
                                "reason": "; ".join(diffs),
                            }
                        )
                        catalog_obj = existing
                    else:
                        summary["unchanged"] += 1
                        catalog_obj = existing
                else:
                    is_active = raw_status.upper() != "NEEDS REVIEW"
                    approval_status = "APPROVED" if is_active else "NEEDS_REVIEW"
                    catalog_obj = CourseCatalog.objects.create(
                        course_code=norm_code,
                        course_title=raw_title,
                        credits=credits,
                        level=level,
                        semester=semester,
                        department=dept,
                        programme=programme,
                        approval_status=approval_status,
                        is_active=is_active,
                        note=raw_note,
                    )
                    if is_active:
                        summary["created_active"] += 1
                    else:
                        summary["created_inactive"] += 1

            if programme and catalog_obj:
                _, link_created = ProgrammeCourse.objects.get_or_create(
                    programme=programme,
                    course=catalog_obj,
                    level=level if level in ("100", "200", "300", "400") else "100",
                    semester=semester,
                )
                if link_created:
                    summary["programme_links_created"] += 1

        if dry_run:
            transaction.set_rollback(True)

    return summary

