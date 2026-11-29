"""
Safely inventory or wipe all student-related data while preserving courses,
colleges, schools/faculties, departments, programmes, programme-course links,
system settings, and lecturer/admin accounts.

Usage:
  python manage.py wipe_student_data --dry-run
  python manage.py wipe_student_data --execute
"""

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Q

from academics.models import (
    College,
    Course,
    CourseCatalog,
    CourseEnrollment,
    Department,
    LectureSchedule,
    Programme,
    ProgrammeCourse,
    SchoolFaculty,
    Venue,
)
from accounts.models import (
    EmailChangeToken,
    IndexDisputeReport,
    MessagingDeliveryLog,
    PasswordResetToken,
    RegistrationOTP,
    SecurityAuditLog,
    User,
    UserSession,
)
from attendance.models import AttendanceRecord, AttendanceSession, AuditLog, QRToken
from biometrics.models import (
    BiometricConsent,
    BiometricSystemConfig,
    FaceEnrollment,
    FaceVerificationAttempt,
    StudentBiometricProfile,
)
from lecturers.models import LecturerProfile
from notifications.models import (
    Announcement,
    EmailDeliveryLog,
    Notification,
    NotificationPreference,
    PushDeviceToken,
)
from reports.models import DatabaseBackup
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from students.models import RosterAccessRequest, StudentProfile, UniversityStudentRecord


class Command(BaseCommand):
    help = "Inventory and optionally wipe all student data in a single transaction."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Show before/after counts without deleting anything (default if --execute not passed).",
        )
        parser.add_argument(
            "--execute",
            action="store_true",
            default=False,
            help="Actually delete all student-related rows in a single transaction.",
        )

    def _collect_counts(self):
        student_q = Q(role="STUDENT")
        student_user_ids = list(User.objects.filter(student_q).values_list("id", flat=True))
        student_emails = list(User.objects.filter(student_q).values_list("email", flat=True))

        audit_q = (
            Q(actor_id__in=student_user_ids)
            | Q(actor_role="STUDENT")
            | Q(affected_model__in=["StudentProfile", "UniversityStudentRecord", "RosterAccessRequest"])
        )

        to_delete = [
            ("biometrics_faceverificationattempt", FaceVerificationAttempt.objects.all()),
            ("biometrics_faceenrollment", FaceEnrollment.objects.all()),
            ("biometrics_studentbiometricprofile", StudentBiometricProfile.objects.all()),
            ("biometrics_biometricconsent", BiometricConsent.objects.all()),
            ("attendance_attendancerecord", AttendanceRecord.objects.all()),
            ("attendance_qrtoken", QRToken.objects.all()),
            ("attendance_auditlog (student)", AuditLog.objects.filter(Q(actor_id__in=student_user_ids) | Q(action__icontains="STUDENT"))),
            ("academics_courseenrollment", CourseEnrollment.objects.all()),
            ("students_rosteraccessrequest", RosterAccessRequest.objects.all()),
            ("students_studentprofile", StudentProfile.objects.all()),
            ("students_universitystudentrecord", UniversityStudentRecord.objects.all()),
            ("accounts_registrationotp", RegistrationOTP.objects.all()),
            ("index_dispute_reports", IndexDisputeReport.objects.all()),
            ("messaging_delivery_logs (OTP)", MessagingDeliveryLog.objects.filter(purpose__in=["REGISTRATION_OTP", "SECOND_EMAIL_VERIFY"])),
            ("accounts_passwordresettoken (student)", PasswordResetToken.objects.filter(user_id__in=student_user_ids)),
            ("accounts_emailchangetoken (student)", EmailChangeToken.objects.filter(user_id__in=student_user_ids)),
            ("accounts_usersession (student)", UserSession.objects.filter(user_id__in=student_user_ids)),
            ("token_blacklist_blacklistedtoken (student)", BlacklistedToken.objects.filter(token__user_id__in=student_user_ids)),
            ("token_blacklist_outstandingtoken (student)", OutstandingToken.objects.filter(user_id__in=student_user_ids)),
            ("notifications_notification (student)", Notification.objects.filter(recipient_id__in=student_user_ids)),
            ("notifications_notificationpreference (student)", NotificationPreference.objects.filter(user_id__in=student_user_ids)),
            ("notifications_pushdevicetoken (student)", PushDeviceToken.objects.filter(user_id__in=student_user_ids)),
            ("notifications_emaildeliverylog (student)", EmailDeliveryLog.objects.filter(recipient_id__in=student_user_ids)),
            ("accounts_securityauditlog (student)", SecurityAuditLog.objects.filter(audit_q)),
            ("accounts_user (role=STUDENT)", User.objects.filter(student_q)),
        ]

        preserved = [
            ("colleges", College.objects.count()),
            ("schools_faculties", SchoolFaculty.objects.count()),
            ("academics_department", Department.objects.count()),
            ("academics_programme", Programme.objects.count()),
            ("courses_catalog", CourseCatalog.objects.count()),
            ("programme_courses", ProgrammeCourse.objects.count()),
            ("academics_course", Course.objects.count()),
            ("academics_venue", Venue.objects.count()),
            ("academics_lectureschedule", LectureSchedule.objects.count()),
            ("attendance_attendancesession", AttendanceSession.objects.count()),
            ("biometrics_biometricsystemconfig", BiometricSystemConfig.objects.count()),
            ("lecturers_lecturerprofile", LecturerProfile.objects.count()),
            ("accounts_user (LECTURER)", User.objects.filter(role="LECTURER").count()),
            ("accounts_user (ADMIN/DEPT_ADMIN)", User.objects.filter(role__in=["ADMIN", "DEPT_ADMIN"]).count()),
            ("notifications_announcement", Announcement.objects.count()),
            ("reports_databasebackup", DatabaseBackup.objects.count()),
        ]
        return to_delete, preserved

    def handle(self, *args, **options):
        execute = bool(options.get("execute"))
        to_delete, preserved = self._collect_counts()

        before_delete_counts = [(name, qs.count()) for name, qs in to_delete]
        self.stdout.write("=== PRESERVED TABLES (BEFORE) ===")
        for name, cnt in preserved:
            self.stdout.write(f"  {name}: {cnt}")

        self.stdout.write("\n=== STUDENT DATA TO DELETE (BEFORE) ===")
        for name, cnt in before_delete_counts:
            self.stdout.write(f"  {name}: {cnt}")

        if not execute:
            self.stdout.write(self.style.WARNING("\nDRY RUN ONLY — 0 rows deleted. Re-run with --execute to delete."))
            return

        with transaction.atomic():
            for name, qs in to_delete:
                qs.delete()

            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    for table in (
                        "token_blacklist_blacklistedtoken",
                        "token_blacklist_outstandingtoken",
                        "django_admin_log",
                    ):
                        cursor.execute(
                            f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), 1, false) "
                            f"WHERE pg_get_serial_sequence('{table}', 'id') IS NOT NULL;"
                        )

        after_delete, after_preserved = self._collect_counts()
        self.stdout.write("\n=== STUDENT DATA (AFTER) ===")
        for name, qs in after_delete:
            self.stdout.write(f"  {name}: {qs.count()}")

        self.stdout.write("\n=== PRESERVED TABLES (AFTER) ===")
        for name, cnt in after_preserved:
            self.stdout.write(f"  {name}: {cnt}")

        self.stdout.write(self.style.SUCCESS("\nStudent data wipe completed successfully."))
