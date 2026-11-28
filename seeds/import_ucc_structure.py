"""
Idempotent UCC Academic Structure Importer (Colleges, Schools/Faculties, Departments, Programmes).

Usage:
  python seeds/import_ucc_structure.py --dry-run
  python seeds/import_ucc_structure.py
"""
import argparse
import csv
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "attendx_core.settings")

import django  # noqa: E402

django.setup()

from academics.ucc_structure_importer import import_ucc_structure  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Import UCC colleges, schools, departments, and programmes.")
    parser.add_argument("--departments", default=str(BASE_DIR / "seeds" / "ucc_departments.csv"))
    parser.add_argument("--programmes", default=str(BASE_DIR / "seeds" / "ucc_undergraduate_programmes_completed.csv"))
    parser.add_argument("--review", default=str(BASE_DIR / "seeds" / "review_report.csv"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    dept_path = Path(args.departments)
    prog_path = Path(args.programmes)
    if not dept_path.exists() or not prog_path.exists():
        print(f"ERROR: Missing input CSV(s): {dept_path} / {prog_path}", file=sys.stderr)
        sys.exit(1)

    with dept_path.open("r", encoding="utf-8-sig", newline="") as fh:
        dept_rows = list(csv.DictReader(fh))
    with prog_path.open("r", encoding="utf-8-sig", newline="") as fh:
        prog_rows = list(csv.DictReader(fh))

    summary = import_ucc_structure(dept_rows, prog_rows, dry_run=args.dry_run)
    mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
    print(f"[{mode}] Colleges: +{summary['colleges_created']} / ~{summary['colleges_updated']}")
    print(f"[{mode}] Schools/Faculties: +{summary['schools_created']} / ~{summary['schools_updated']}")
    print(f"[{mode}] Departments: +{summary['departments_created']} / ~{summary['departments_updated']}")
    print(f"[{mode}] Programmes: +{summary['programmes_created']} / ~{summary['programmes_updated']}")
    print(f"Unresolved programmes: {len(summary['unresolved'])}")
    print(f"Flagged possible duplicates (unmerged): {len(summary['flagged_duplicates'])}")

    review_path = Path(args.review)
    with review_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["issue_type", "programme", "department", "url", "note"])
        writer.writeheader()
        for item in summary["unresolved"]:
            writer.writerow(
                {
                    "issue_type": "UNRESOLVED_DEPARTMENT",
                    "programme": item["name"],
                    "department": item["department"],
                    "url": item["url"],
                    "note": item["reason"],
                }
            )
        for item in summary["flagged_duplicates"]:
            writer.writerow(
                {
                    "issue_type": "POSSIBLE_DUPLICATE",
                    "programme": item["name"],
                    "department": item["department"],
                    "url": item["url"],
                    "note": item["note"],
                }
            )


if __name__ == "__main__":
    main()

