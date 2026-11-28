from django.core.management.base import BaseCommand
from django.db import transaction
from academics.models import Course, CourseEnrollment
from attendance.models import AttendanceSession, AttendanceRecord


class Command(BaseCommand):
    help = "Inspect or delete the sample test course CSC 301 and its dependencies."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete-test-data",
            action="store_true",
            help="Delete CSC301 test course and its dependent enrollments, sessions, and records.",
        )

    def handle(self, *args, **options):
        courses = Course.objects.filter(code__iexact="CSC301") | Course.objects.filter(code__iexact="CSC 301")
        if not courses.exists():
            self.stdout.write("CSC 301: No matching test course found.")
            return

        for c in courses:
            enr_count = CourseEnrollment.objects.filter(course=c).count()
            sess_count = AttendanceSession.objects.filter(course=c).count()
            rec_count = AttendanceRecord.objects.filter(session__course=c).count()
            if options["delete_test_data"]:
                with transaction.atomic():
                    cid = c.id
                    code = c.code
                    c.delete()
                self.stdout.write(
                    f"DELETED CSC 301 TEST DATA: id={cid} code={code!r} "
                    f"(removed enrollments={enr_count}, sessions={sess_count}, attendance_records={rec_count})"
                )
            else:
                self.stdout.write(
                    f"CSC 301 INSPECTION: id={c.id} code={c.code!r} title={c.title!r} | "
                    f"enrollments={enr_count}, sessions={sess_count}, attendance_records={rec_count}"
                )
