from django.core.management.base import BaseCommand
from academics.models import Course, CourseEnrollment
from attendance.models import AttendanceSession, AttendanceRecord


class Command(BaseCommand):
    help = "Read-only inspection of sample test course CSC 301 dependencies."

    def handle(self, *args, **options):
        courses = Course.objects.filter(code__icontains="301")
        if not courses.exists():
            self.stdout.write("CSC 301 INSPECTION: No matching course found.")
            return
        for c in courses:
            enr_count = CourseEnrollment.objects.filter(course=c).count()
            sess_qs = AttendanceSession.objects.filter(course=c)
            rec_count = AttendanceRecord.objects.filter(session__course=c).count()
            self.stdout.write(
                f"CSC 301 INSPECTION: id={c.id} code={c.code!r} title={c.title!r} | "
                f"enrollments={enr_count}, sessions={sess_qs.count()}, attendance_records={rec_count}"
            )

