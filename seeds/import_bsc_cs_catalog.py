"""
Idempotent BSc Computer Science course catalog importer.

Usage:
  python seeds/import_bsc_cs_catalog.py --dry-run
  python seeds/import_bsc_cs_catalog.py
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

from academics.bsc_cs_importer import import_bsc_cs_rows  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Import BSc Computer Science course catalog CSV.")
    parser.add_argument("--file", default=str(BASE_DIR / "seeds" / "course_catalog_bsc_cs.csv"))
    parser.add_argument("--review", default=str(BASE_DIR / "seeds" / "bsc_cs_review_report.csv"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    csv_path = Path(args.file)
    if not csv_path.exists():
        print(f"ERROR: CSV not found: {csv_path}", file=sys.stderr)
        sys.exit(1)

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    summary = import_bsc_cs_rows(rows, dry_run=args.dry_run)
    mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
    print(
        f"[{mode}] Active created: {summary['created_active']} | "
        f"Inactive created: {summary['created_inactive']} | "
        f"Unchanged: {summary['unchanged']} | "
        f"Programme links: {summary['programme_links_created']}"
    )
    if summary["level_mismatches"]:
        print(f"Level mismatches: {summary['level_mismatches']}")
    if summary["conflicts"]:
        print(f"Conflicts: {summary['conflicts']}")

    review_path = Path(args.review)
    with review_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh, fieldnames=["row", "issue", "course_code", "course_title", "level", "semester", "status", "note"]
        )
        writer.writeheader()
        for item in summary["review_report"]:
            writer.writerow(item)
    print(f"Review report written to {review_path} ({len(summary['review_report'])} item(s)).")


if __name__ == "__main__":
    main()

