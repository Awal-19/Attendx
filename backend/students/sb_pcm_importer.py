from django.db import transaction
from .models import UniversityStudentRecord
from .normalization import is_valid_ucc_index_format, normalize_index_number


def import_sb_pcm_rows(rows: list[dict], dry_run: bool = False) -> dict:
    """
    Idempotently imports index-only rows (e.g., SB/PCM/25/0001..0320) into UniversityStudentRecord.
    Leaves full_name, institutional_email, phone_number, department, and programme empty/null.
    Marks name_verified=False, source='SB/PCM/25 range', and records listed_in_group2_pdf.
    """
    summary = {
        "dry_run": dry_run,
        "inserted": 0,
        "updated": 0,
        "skipped": 0,
    }

    with transaction.atomic():
        seen = set()
        for row in rows:
            raw_idx = (row.get("index_number") or "").strip()
            idx = normalize_index_number(raw_idx)
            if not is_valid_ucc_index_format(idx) or idx in seen:
                summary["skipped"] += 1
                continue
            seen.add(idx)

            listed = str(row.get("listed_in_group2_pdf") or "").strip().lower() in ("yes", "true", "1")
            existing = UniversityStudentRecord.objects.filter(index_number=idx).first()
            if existing:
                changed = False
                if existing.listed_in_group2_pdf != listed:
                    existing.listed_in_group2_pdf = listed
                    changed = True
                if not existing.source:
                    existing.source = "SB/PCM/25 range"
                    changed = True
                if changed:
                    existing.save(update_fields=["listed_in_group2_pdf", "source", "updated_at"])
                    summary["updated"] += 1
                else:
                    summary["skipped"] += 1
            else:
                UniversityStudentRecord.objects.create(
                    index_number=idx,
                    full_name=None,
                    name_verified=False,
                    institutional_email=None,
                    phone_number="",
                    department=None,
                    programme=None,
                    academic_level="100",
                    admission_year=2025,
                    listed_in_group2_pdf=listed,
                    source="SB/PCM/25 range",
                    is_active=True,
                )
                summary["inserted"] += 1

        if dry_run:
            transaction.set_rollback(True)

    return summary

