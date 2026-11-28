"""
Idempotent importer for sb_pcm_25_index_numbers.csv (320 rows: SB/PCM/25/0001..0320).

Usage:
  python seeds/import_sb_pcm_25.py --dry-run
  python seeds/import_sb_pcm_25.py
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

from students.sb_pcm_importer import import_sb_pcm_rows  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Import SB/PCM/25 index numbers into UniversityStudentRecord.")
    parser.add_argument("--file", default=str(BASE_DIR / "seeds" / "sb_pcm_25_index_numbers.csv"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    csv_path = Path(args.file)
    if not csv_path.exists():
        print(f"ERROR: CSV not found: {csv_path}", file=sys.stderr)
        sys.exit(1)

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    summary = import_sb_pcm_rows(rows, dry_run=args.dry_run)
    mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
    print(f"[{mode}] inserted={summary['inserted']}, updated={summary['updated']}, skipped={summary['skipped']}")


if __name__ == "__main__":
    main()

