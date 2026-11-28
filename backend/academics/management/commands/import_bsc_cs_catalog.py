import csv
from pathlib import Path
from django.core.management.base import BaseCommand
from academics.bsc_cs_importer import import_bsc_cs_rows

DEFAULT_CSV = Path(__file__).resolve().parent.parent.parent / "data" / "course_catalog_bsc_cs.csv"


class Command(BaseCommand):
    help = "Idempotently import BSc Computer Science course catalog CSV."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_CSV))
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        csv_path = Path(options["file"])
        if not csv_path.exists():
            self.stderr.write(f"CSV not found: {csv_path}")
            return
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        summary = import_bsc_cs_rows(rows, dry_run=options["dry_run"])
        mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
        self.stdout.write(
            f"[{mode}] Active created: {summary['created_active']}, "
            f"Inactive (NEEDS REVIEW) created: {summary['created_inactive']}, "
            f"Unchanged: {summary['unchanged']}, "
            f"Programme links: {summary['programme_links_created']}, "
            f"Conflicts: {len(summary['conflicts'])}, "
            f"Level mismatches: {len(summary['level_mismatches'])}"
        )

