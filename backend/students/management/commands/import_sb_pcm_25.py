import csv
from pathlib import Path
from django.core.management.base import BaseCommand
from students.sb_pcm_importer import import_sb_pcm_rows

DEFAULT_CSV = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "academics"
    / "data"
    / "sb_pcm_25_index_numbers.csv"
)


class Command(BaseCommand):
    help = "Idempotently import SB/PCM/25 index numbers into UniversityStudentRecord."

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
        summary = import_sb_pcm_rows(rows, dry_run=options["dry_run"])
        mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
        self.stdout.write(
            f"[{mode}] SB/PCM/25 import: inserted={summary['inserted']}, "
            f"updated={summary['updated']}, skipped={summary['skipped']}"
        )

