import csv
from pathlib import Path
from django.core.management.base import BaseCommand
from academics.ucc_structure_importer import import_ucc_structure

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


class Command(BaseCommand):
    help = "Idempotently import UCC colleges, schools/faculties, departments, and programmes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--departments",
            default=str(DEFAULT_DATA_DIR / "ucc_departments.csv"),
        )
        parser.add_argument(
            "--programmes",
            default=str(DEFAULT_DATA_DIR / "ucc_undergraduate_programmes_completed.csv"),
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        dept_path = Path(options["departments"])
        prog_path = Path(options["programmes"])
        if not dept_path.exists() or not prog_path.exists():
            self.stderr.write(f"Missing CSV(s): {dept_path} / {prog_path}")
            return

        with dept_path.open("r", encoding="utf-8-sig", newline="") as fh:
            dept_rows = list(csv.DictReader(fh))
        with prog_path.open("r", encoding="utf-8-sig", newline="") as fh:
            prog_rows = list(csv.DictReader(fh))

        summary = import_ucc_structure(dept_rows, prog_rows, dry_run=options["dry_run"])
        mode = "DRY RUN" if summary["dry_run"] else "COMMITTED"
        self.stdout.write(
            f"[{mode}] Colleges: +{summary['colleges_created']}/~{summary['colleges_updated']} | "
            f"Schools: +{summary['schools_created']}/~{summary['schools_updated']} | "
            f"Departments: +{summary['departments_created']}/~{summary['departments_updated']} | "
            f"Programmes: +{summary['programmes_created']}/~{summary['programmes_updated']}"
        )
        self.stdout.write(f"Per college: {summary['per_college']}")
        self.stdout.write(f"Unresolved: {len(summary['unresolved'])} | Flagged duplicates: {len(summary['flagged_duplicates'])}")

