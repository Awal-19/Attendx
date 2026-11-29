import csv
import io
from pathlib import Path
from django.test import TestCase
from rest_framework.test import APIClient
from accounts.models import User
from academics.models import (
    College,
    SchoolFaculty,
    Department,
    Programme,
    ProgrammeCourse,
    CourseCatalog,
    Course,
)
from academics.catalog_service import import_catalog_rows
from academics.bsc_cs_importer import import_bsc_cs_rows, derive_level_from_code
from academics.ucc_structure_importer import import_ucc_structure
from students.models import StudentProfile, UniversityStudentRecord
from students.normalization import normalize_index_number, is_valid_ucc_index_format
from students.sb_pcm_importer import import_sb_pcm_rows


class CourseCatalogTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.dept = Department.objects.create(
            name="Department of Computer Science and Information Technology",
            code="CSIT",
            faculty="School of Physical Sciences",
        )
        self.other_dept = Department.objects.create(
            name="Department of Mathematics",
            code="MATH",
            faculty="School of Physical Sciences",
        )
        self.admin = User.objects.create_user(
            email="admin@ucc.edu.gh",
            password="StrongPassword!123",
            full_name="Catalog Admin",
            role="ADMIN",
        )
        self.lecturer = User.objects.create_user(
            email="lecturer@ucc.edu.gh",
            password="StrongPassword!123",
            full_name="Dr. Mensah",
            role="LECTURER",
        )
        self.student = User.objects.create_user(
            email="student@stu.ucc.edu.gh",
            password="StrongPassword!123",
            full_name="Ama Student",
            role="STUDENT",
        )
        StudentProfile.objects.create(
            user=self.student,
            index_number="PS/CSC/24/0001",
            department=self.dept,
            academic_level="300",
            verification_status="VERIFIED",
        )
        UniversityStudentRecord.objects.create(
            index_number="PS/CSC/24/0001",
            full_name="Ama Student",
            institutional_email="student@stu.ucc.edu.gh",
            department=self.dept,
            academic_level="300",
            user=self.student,
        )

    def test_import_dry_run_and_real_idempotent_with_duplicates_and_malformed(self):
        rows = [
            {
                "course_code": "csc101",
                "course_title": "Introduction to Computer Science",
                "credits": "3",
                "level": "100",
                "semester": "1",
                "department": "CSIT",
            },
            {
                "course_code": "CSC 101",
                "course_title": "Duplicate Row",
                "credits": "3",
                "level": "100",
                "semester": "1",
                "department": "CSIT",
            },
            {
                "course_code": "CSC 202",
                "course_title": "Bad Level Row",
                "credits": "3",
                "level": "999",
                "semester": "1",
                "department": "CSIT",
            },
        ]

        dry = import_catalog_rows(rows, dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["created"], 1)
        self.assertEqual(len(dry["duplicates"]), 1)
        self.assertEqual(len(dry["malformed"]), 1)
        self.assertEqual(CourseCatalog.objects.count(), 0)

        real = import_catalog_rows(rows, dry_run=False)
        self.assertFalse(real["dry_run"])
        self.assertEqual(real["created"], 1)
        self.assertEqual(CourseCatalog.objects.count(), 1)
        entry = CourseCatalog.objects.get()
        self.assertEqual(entry.course_code, "CSC 101")

        second = import_catalog_rows(rows, dry_run=False)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 1)
        self.assertEqual(CourseCatalog.objects.count(), 1)

    def test_lecturer_must_select_catalog_entry_and_filter_by_dept(self):
        entry = CourseCatalog.objects.create(
            course_code="CSC 305",
            course_title="Software Engineering",
            credits=3,
            level="300",
            semester=1,
            department=self.dept,
        )
        CourseCatalog.objects.create(
            course_code="MAT 301",
            course_title="Real Analysis",
            credits=3,
            level="300",
            semester=1,
            department=self.other_dept,
        )
        self.client.force_authenticate(user=self.lecturer)

        filtered = self.client.get(f"/api/academics/catalog/?department={self.dept.id}")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([c["course_code"] for c in filtered.data], ["CSC 305"])

        bad_resp = self.client.post(
            "/api/courses/",
            {"code": "FAKE 999", "title": "Invented Course", "level": "300"},
            format="json",
        )
        self.assertEqual(bad_resp.status_code, 400)

        good_resp = self.client.post(
            "/api/courses/",
            {
                "catalog_entry": str(entry.id),
                "code": "TAMPERED 111",
                "title": "Tampered Title",
                "venue": "LT 12",
                "schedule_day": "Monday",
                "schedule_time": "08:30 AM - 10:30 AM",
            },
            format="json",
        )
        self.assertEqual(good_resp.status_code, 201)
        course = Course.objects.get(id=good_resp.data["id"])
        self.assertEqual(course.code, "CSC 305")
        self.assertEqual(course.title, "Software Engineering")
        self.assertEqual(course.catalog_entry_id, entry.id)

    def test_admin_only_catalog_and_structure_editing(self):
        entry = CourseCatalog.objects.create(
            course_code="CSC 401",
            course_title="Artificial Intelligence",
            credits=3,
            level="400",
            semester=1,
            department=self.dept,
        )
        payload = {
            "course_code": "CSC 402",
            "course_title": "Compiler Construction",
            "credits": 3,
            "level": "400",
            "semester": 2,
            "department": str(self.dept.id),
        }

        for non_admin in (self.student, self.lecturer):
            self.client.force_authenticate(user=non_admin)
            self.assertEqual(self.client.post("/api/academics/catalog/", payload, format="json").status_code, 403)
            self.assertEqual(
                self.client.patch(f"/api/academics/catalog/{entry.id}/", {"credits": 4}, format="json").status_code,
                403,
            )
            self.assertEqual(
                self.client.post("/api/academics/departments/", {"name": "Fake", "code": "FAKE"}, format="json").status_code,
                403,
            )
            self.assertEqual(
                self.client.post("/api/academics/programmes/", {"name": "Fake Prog", "code": "FP"}, format="json").status_code,
                403,
            )

        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.post("/api/academics/catalog/", payload, format="json").status_code, 201)
        # Deleting a department with linked student returns 409 Conflict
        self.assertEqual(self.client.delete(f"/api/academics/departments/{self.dept.id}/").status_code, 409)

    def test_ucc_structure_import_dry_run_idempotency_unmatched_and_unmerged_duplicates(self):
        dept_rows = [
            {
                "name": "Faculty of Law",
                "code": "LAW",
                "college": "College of Humanities and Legal Studies",
                "school": "Faculty of Law",
            }
        ]
        prog_rows = [
            {
                "name": "LL.B. Law",
                "programme_url": "https://ucc.edu.gh/programmes/llb-law",
                "department": "Faculty of Law",
                "duration": "4 Years",
                "study_mode": "Full-Time",
                "note": "Possibly same as LL.B. Llb",
            },
            {
                "name": "LL.B. Llb",
                "programme_url": "https://ucc.edu.gh/programmes/llb-llb",
                "department": "Faculty of Law",
                "duration": "4 Years",
                "study_mode": "Full-Time",
                "note": "Possibly same as LL.B. Law",
            },
            {
                "name": "B.Sc. Unmatched",
                "programme_url": "https://ucc.edu.gh/programmes/unmatched",
                "department": "Nonexistent Department",
            },
        ]

        dry = import_ucc_structure(dept_rows, prog_rows, dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["programmes_created"], 3)
        self.assertEqual(len(dry["unresolved"]), 1)
        self.assertEqual(len(dry["flagged_duplicates"]), 2)
        self.assertEqual(Programme.objects.count(), 0)

        real = import_ucc_structure(dept_rows, prog_rows, dry_run=False)
        self.assertEqual(real["programmes_created"], 3)
        self.assertEqual(Programme.objects.filter(name__in=["LL.B. Law", "LL.B. Llb"]).count(), 2)

        again = import_ucc_structure(dept_rows, prog_rows, dry_run=False)
        self.assertEqual(again["programmes_created"], 0)
        self.assertEqual(again["programmes_updated"], 3)

    def test_student_cannot_change_programme_or_department_and_admin_can_assign(self):
        prog = Programme.objects.create(
            name="B.Sc. Computer Science",
            code="BSC-CSC",
            department=self.dept,
        )
        self.client.force_authenticate(user=self.student)
        resp = self.client.put(
            "/api/auth/profile/",
            {"programme": str(prog.id), "department": str(self.other_dept.id)},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

        self.client.force_authenticate(user=self.admin)
        prefix_resp = self.client.post(
            "/api/students/assign-programme/prefix/",
            {"prefix": "PS/CSC", "programme_id": str(prog.id)},
            format="json",
        )
        self.assertEqual(prefix_resp.status_code, 200)
        self.student.student_profile.refresh_from_db()
        self.assertEqual(self.student.student_profile.programme_id, prog.id)

    def test_bsc_cs_catalog_import_dry_run_real_idempotency_codeless_and_conflicts(self):
        prog = Programme.objects.create(
            name="BSc Computer Science",
            code="BSC-CS",
            department=self.dept,
        )
        csv_path = Path(__file__).resolve().parent / "data" / "course_catalog_bsc_cs.csv"
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))

        self.assertEqual(len(rows), 54)
        self.assertEqual(derive_level_from_code("CSC 301"), "300")
        self.assertEqual(derive_level_from_code("MAT 102"), "100")

        dry = import_bsc_cs_rows(rows, dry_run=True)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["created_active"], 52)
        self.assertEqual(dry["created_inactive"], 2)
        self.assertEqual(len(dry["review_report"]), 2)
        self.assertEqual(CourseCatalog.objects.count(), 0)

        real = import_bsc_cs_rows(rows, dry_run=False)
        self.assertEqual(real["created_active"], 52)
        self.assertEqual(real["created_inactive"], 2)
        self.assertEqual(real["programme_links_created"], 54)
        self.assertEqual(CourseCatalog.objects.filter(is_active=True).count(), 52)
        self.assertEqual(CourseCatalog.objects.filter(is_active=False, approval_status="NEEDS_REVIEW").count(), 2)
        self.assertEqual(ProgrammeCourse.objects.filter(programme=prog).count(), 54)

        # Idempotent re-run
        again = import_bsc_cs_rows(rows, dry_run=False)
        self.assertEqual(again["created_active"], 0)
        self.assertEqual(again["created_inactive"], 0)
        self.assertEqual(again["unchanged"], 54)

        # Conflict detection when existing code appears with different data
        conflict_res = import_bsc_cs_rows(
            [{"course_code": "MAT 302", "course_title": "Different Title", "level": "300", "semester": "2"}],
            dry_run=False,
        )
        self.assertEqual(len(conflict_res["conflicts"]), 1)
        self.assertEqual(CourseCatalog.objects.get(course_code="MAT 302").course_title, "Advanced Calculus")

    def test_lecturer_submission_duplicate_block_approval_and_pending_session_blocked(self):
        # Lecturer submits a new course -> pending
        self.client.force_authenticate(user=self.lecturer)
        sub_resp = self.client.post(
            "/api/academics/catalog/submit/",
            {
                "course_code": "csc 309",
                "course_title": "Cloud Computing",
                "credits": 3,
                "level": "300",
                "semester": 1,
                "department": str(self.dept.id),
            },
            format="json",
        )
        self.assertEqual(sub_resp.status_code, 201)
        self.assertEqual(sub_resp.data["course"]["course_code"], "CSC 309")
        self.assertEqual(sub_resp.data["course"]["approval_status"], "PENDING")
        pending_id = sub_resp.data["course"]["id"]

        # Duplicate normalized code is blocked with 409
        dup_resp = self.client.post(
            "/api/academics/catalog/submit/",
            {
                "course_code": "CSC309",
                "course_title": "Cloud Computing Duplicate",
                "credits": 3,
                "level": "300",
                "semester": 1,
                "department": str(self.dept.id),
            },
            format="json",
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Pending catalog course cannot be used to start a QR attendance session
        pending_entry = CourseCatalog.objects.get(id=pending_id)
        offering = Course.objects.create(
            catalog_entry=pending_entry,
            code="CSC 309",
            title="Cloud Computing",
            level="300",
            department=self.dept,
            lecturer=self.lecturer,
        )
        sess_resp = self.client.post(
            "/api/attendance/sessions/",
            {"course": str(offering.id)},
            format="json",
        )
        self.assertEqual(sess_resp.status_code, 403)

        # Student cannot submit or approve catalog courses
        self.client.force_authenticate(user=self.student)
        self.assertEqual(
            self.client.post(f"/api/academics/catalog/{pending_id}/approve/").status_code, 403
        )
        self.assertEqual(
            self.client.post(
                "/api/academics/catalog/submit/",
                {"course_code": "CSC 999", "course_title": "Hack", "department": str(self.dept.id)},
                format="json",
            ).status_code,
            403,
        )

        # Admin approves -> session can now start
        self.client.force_authenticate(user=self.admin)
        app_resp = self.client.post(f"/api/academics/catalog/{pending_id}/approve/")
        self.assertEqual(app_resp.status_code, 200)
        self.assertEqual(app_resp.data["approval_status"], "APPROVED")

        self.client.force_authenticate(user=self.lecturer)
        ok_sess = self.client.post(
            "/api/attendance/sessions/",
            {"course": str(offering.id)},
            format="json",
        )
        self.assertEqual(ok_sess.status_code, 201)

    def test_registration_search_hidden_non_teaching_units_and_index_validation(self):
        col = College.objects.create(name="College of Humanities and Legal Studies", code="CHLS")
        sob = SchoolFaculty.objects.create(name="School of Business", college=col)
        acct = Department.objects.create(
            name="Department of Accounting",
            code="DA",
            college=col,
            school_faculty=sob,
            faculty="School of Business",
        )
        Department.objects.create(
            name="Consultancy Section",
            code="CONS",
            faculty="University-wide & Other",
        )
        Programme.objects.create(
            name="BCom Procurement and Supply Chain Management",
            code="BCOM-PSM",
            award="Bachelor of Commerce",
            award_code="BCom",
            department=acct,
        )
        Programme.objects.create(
            name="BSc Unassigned Dept Programme",
            code="BSC-NODEPT",
            department=None,
        )

        # Student-facing departments hide non-teaching units without programmes
        stud_depts = self.client.get("/api/academics/departments/?for_student=true")
        self.assertEqual(stud_depts.status_code, 200)
        names = [d["name"] for d in stud_depts.data]
        self.assertIn("Department of Accounting", names)
        self.assertNotIn("Consultancy Section", names)

        # Admin / full list keeps Consultancy Section
        all_depts = self.client.get("/api/academics/departments/")
        self.assertIn("Consultancy Section", [d["name"] for d in all_depts.data])

        # Programmes include unassigned-department programmes
        progs = self.client.get("/api/academics/programmes/")
        prog_names = [p["name"] for p in progs.data]
        self.assertIn("BCom Procurement and Supply Chain Management", prog_names)
        self.assertIn("BSc Unassigned Dept Programme", prog_names)

        # Index validation & normalization across all UCC schools
        self.assertTrue(is_valid_ucc_index_format(normalize_index_number("ps/csc/24/159")))
        self.assertEqual(normalize_index_number("sb/pcm/25/202"), "SB/PCM/25/0202")
        self.assertTrue(is_valid_ucc_index_format("SB/PCM/25/0202"))
        self.assertFalse(is_valid_ucc_index_format("INVALID-123"))
        self.assertFalse(is_valid_ucc_index_format("PS/CSC/2024/0159"))

    def test_sb_pcm_25_import_idempotent_and_index_only_registration_flow(self):
        csv_path = Path(__file__).resolve().parent / "data" / "sb_pcm_25_index_numbers.csv"
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 320)

        dry = import_sb_pcm_rows(rows, dry_run=True)
        self.assertEqual(dry["inserted"], 320)
        self.assertEqual(UniversityStudentRecord.objects.filter(source="SB/PCM/25 range").count(), 0)

        real = import_sb_pcm_rows(rows, dry_run=False)
        self.assertEqual(real["inserted"], 320)
        self.assertEqual(UniversityStudentRecord.objects.filter(source="SB/PCM/25 range", name_verified=False).count(), 320)

        again = import_sb_pcm_rows(rows, dry_run=False)
        self.assertEqual(again["inserted"], 0)

        bsc_cs = Programme.objects.create(
            name="BSc Computer Science",
            code="BSC-CS-TEST",
            department=self.dept,
        )
        no_dept_prog = Programme.objects.create(
            name="BSc No Dept Programme",
            code="BSC-ND-TEST",
            department=None,
        )

        # Reject non-@stu.ucc.edu.gh email in school_email field
        bad_email = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Gifty Twumwaa Owusu",
                "index_number": "SB/PCM/25/0202",
                "school_email": "gifty@gmail.com",
                "password": "StrongerPassword!2026",
                "programme_id": str(bsc_cs.id),
            },
            format="json",
        )
        self.assertEqual(bad_email.status_code, 400)

        # Reject common weak password like 1234567890a
        weak_pw = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Gifty Twumwaa Owusu",
                "index_number": "SB/PCM/25/0202",
                "email": "ssbpcm250202@stu.ucc.edu.gh",
                "password": "1234567890a",
                "programme_id": str(bsc_cs.id),
            },
            format="json",
        )
        self.assertEqual(weak_pw.status_code, 400)

        # Forged department_id is ignored; server derives department from programme & requires OTP
        ok_reg = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Gifty Twumwaa Owusu",
                "index_number": "SB/PCM/25/0202",
                "email": "ssbpcm250202@stu.ucc.edu.gh",
                "password": "StrongerPassword!2026",
                "programme_id": str(bsc_cs.id),
                "department_id": str(self.other_dept.id),
            },
            format="json",
        )
        self.assertEqual(ok_reg.status_code, 201)
        self.assertTrue(ok_reg.data["requires_otp"])
        created_user = User.objects.get(email="ssbpcm250202@stu.ucc.edu.gh")
        self.assertFalse(created_user.is_active)
        self.assertEqual(created_user.student_profile.department_id, self.dept.id)

        # Programme without department still completes registration with department=None
        ok_no_dept = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Kwame Mensah",
                "index_number": "SB/PCM/25/0203",
                "email": "ssbpcm250203@stu.ucc.edu.gh",
                "password": "StrongerPassword!2026",
                "programme_id": str(no_dept_prog.id),
            },
            format="json",
        )
        self.assertEqual(ok_no_dept.status_code, 201)
        u2 = User.objects.get(email="ssbpcm250203@stu.ucc.edu.gh")
        self.assertIsNone(u2.student_profile.department)


class MessagingAndOTPReliabilityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.dept = Department.objects.create(
            name="Department of Computer Science and Information Technology",
            code="CSIT",
            faculty="School of Physical Sciences",
        )
        self.prog = Programme.objects.create(
            name="BSc Computer Science",
            code="BSC_CS",
            award="BSc",
            department=self.dept,
            duration_years=4,
        )
        self.roster = UniversityStudentRecord.objects.create(
            index_number="SB/PCM/25/0901",
            full_name=None,
            name_verified=False,
            source="SB/PCM/25 range",
            listed_in_group2_pdf=True,
        )

    def test_phone_normalization(self):
        from accounts.messaging_service import normalize_ghana_phone_for_sms

        self.assertEqual(normalize_ghana_phone_for_sms("0592007270"), "233592007270")
        self.assertEqual(normalize_ghana_phone_for_sms("+233592007270"), "233592007270")
        self.assertEqual(normalize_ghana_phone_for_sms("233 59 200 7270"), "233592007270")
        self.assertEqual(normalize_ghana_phone_for_sms("12345"), "")
        self.assertEqual(normalize_ghana_phone_for_sms(""), "")

    def test_otp_delivery_success_failure_limits_and_verify(self):
        from datetime import timedelta
        import io
        import urllib.error
        from unittest.mock import MagicMock, patch
        from django.utils import timezone
        from accounts.models import MessagingDeliveryLog, RegistrationOTP

        # 1. Mocked SMS failure (HTTP 403) returns honest failure with EMAIL fallback
        http_403 = urllib.error.HTTPError(
            url="https://sms.arkesel.com/api/v2/sms/send",
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(b'{"message":"Forbidden"}'),
        )
        with patch.dict("os.environ", {"ARKESEL_API_KEY": "test-arkesel"}), patch(
            "accounts.messaging_service.urllib.request.urlopen", side_effect=http_403
        ):
            reg_fail = self.client.post(
                "/api/auth/register/",
                {
                    "role": "STUDENT",
                    "full_name": "Ama Serwaa",
                    "index_number": "SB/PCM/25/0901",
                    "email": "ssbpcm250901@stu.ucc.edu.gh",
                    "phone_number": "0592007270",
                    "password": "StrongerPassword!2026",
                    "programme_id": str(self.prog.id),
                    "preferred_channel": "PHONE",
                },
                format="json",
            )
        self.assertEqual(reg_fail.status_code, 201)
        self.assertFalse(reg_fail.data["delivery_ok"])
        self.assertEqual(reg_fail.data["fallback_channel"], "EMAIL")
        self.assertIn("couldn't send", reg_fail.data["message"].lower())
        self.assertEqual(MessagingDeliveryLog.objects.filter(status="FAILED", channel="SMS").count(), 1)

        # 2. Switch channel via resend-otp to EMAIL (cooldown bypassed since previous send failed)
        user = User.objects.get(email="ssbpcm250901@stu.ucc.edu.gh")
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read.return_value = b'{"id":"re_msg_123"}'
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_resp
        mock_cm.__exit__.return_value = False
        # Clear rate-limit cache for clean resend test
        from django.core.cache import cache
        cache.clear()
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", return_value=mock_cm):
            resend_ok = self.client.post(
                "/api/auth/register/resend-otp/",
                {
                    "index_number": "SB/PCM/25/0901",
                    "channel": "EMAIL",
                },
                format="json",
            )
        self.assertEqual(resend_ok.status_code, 200)
        self.assertTrue(resend_ok.data["delivery_ok"])
        self.assertEqual(resend_ok.data["delivery_channel"], "EMAIL")

        # 3. Immediate second resend hits 60s cooldown (429)
        cooldown_res = self.client.post(
            "/api/auth/register/resend-otp/",
            {"index_number": "SB/PCM/25/0901", "channel": "EMAIL"},
            format="json",
        )
        self.assertEqual(cooldown_res.status_code, 429)

        # 4. Wrong OTP increments attempts; 5 wrong attempts invalidates OTP
        for _ in range(5):
            bad_verify = self.client.post(
                "/api/auth/register/verify-otp/",
                {"index_number": "SB/PCM/25/0901", "code": "000000"},
                format="json",
            )
        self.assertEqual(bad_verify.status_code, 400)
        self.assertIn("maximum", bad_verify.data["error"].lower())

        # 5. Issue fresh OTP via resend-otp, capture 6-digit code from Resend payload, verify expiry, success & reuse block
        import json as _json
        import re as _re
        captured_codes = []

        def _capture_urlopen(req, timeout=12):
            body = _json.loads(req.data.decode("utf-8"))
            match = _re.search(r"\b(\d{6})\b", body.get("html", "") or body.get("text", ""))
            if match:
                captured_codes.append(match.group(1))
            return mock_cm

        cache.clear()
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", side_effect=_capture_urlopen):
            resend_2 = self.client.post(
                "/api/auth/register/resend-otp/",
                {"index_number": "SB/PCM/25/0901", "channel": "EMAIL"},
                format="json",
            )
        self.assertEqual(resend_2.status_code, 200)
        self.assertEqual(len(captured_codes), 1)
        otp_code = captured_codes[0]

        # Verify raw OTP is not stored in MessagingDeliveryLog
        for log in MessagingDeliveryLog.objects.all():
            self.assertNotIn(otp_code, log.error_message)
            self.assertNotIn(otp_code, log.masked_destination)

        # Expired OTP is rejected
        otp_obj = RegistrationOTP.objects.filter(user=user, is_used=False).latest("created_at")
        otp_obj.expires_at = timezone.now() - timedelta(minutes=1)
        otp_obj.save(update_fields=["expires_at"])
        exp_res = self.client.post(
            "/api/auth/register/verify-otp/",
            {"index_number": "SB/PCM/25/0901", "code": otp_code},
            format="json",
        )
        self.assertEqual(exp_res.status_code, 400)
        self.assertIn("this code has expired", exp_res.data["error"].lower())

        # Restore expiry & unused flag, verify succeeds, sets verification_channel, and blocks reuse
        otp_obj.expires_at = timezone.now() + timedelta(minutes=10)
        otp_obj.is_used = False
        otp_obj.save(update_fields=["expires_at", "is_used"])
        good_res = self.client.post(
            "/api/auth/register/verify-otp/",
            {"index_number": "SB/PCM/25/0901", "code": otp_code},
            format="json",
        )
        self.assertEqual(good_res.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertEqual(user.student_profile.verification_channel, "EMAIL")

        reuse_res = self.client.post(
            "/api/auth/register/verify-otp/",
            {"index_number": "SB/PCM/25/0901", "code": otp_code},
            format="json",
        )
        self.assertEqual(reuse_res.status_code, 400)

    def test_admin_messaging_health_permissions(self):
        admin_user = User.objects.create_user(
            email="admin_msg@ucc.edu.gh",
            password="StrongerPassword!2026",
            role="ADMIN",
            full_name="Admin User",
        )
        student_user = User.objects.create_user(
            email="student_msg@stu.ucc.edu.gh",
            password="StrongerPassword!2026",
            role="STUDENT",
            full_name="Student User",
        )
        self.client.force_authenticate(user=student_user)
        forbidden = self.client.get("/api/auth/messaging-health/")
        self.assertEqual(forbidden.status_code, 403)

        self.client.force_authenticate(user=admin_user)
        allowed = self.client.get("/api/auth/messaging-health/")
        self.assertEqual(allowed.status_code, 200)
        self.assertIn("email_provider", allowed.data)
        self.assertIn("sms_provider", allowed.data)
        self.assertIn("metrics_24h", allowed.data)
        self.assertIn("metrics_7d", allowed.data)
        self.assertIn("alerts", allowed.data)
        self.assertIn("logs", allowed.data)

    def test_stale_otp_dropped_45s_fallback_and_sms_failover(self):
        import io
        import urllib.error
        from datetime import timedelta
        from unittest.mock import MagicMock, patch
        from django.utils import timezone
        from accounts.messaging_service import get_sms_provider
        from accounts.models import MessagingDeliveryLog

        # 1. Queued/stale OTP older than 10 minutes is DROPPED and never sent
        stale_ts = timezone.now() - timedelta(minutes=11)
        with patch.dict("os.environ", {"ARKESEL_API_KEY": "test-arkesel"}), patch(
            "accounts.messaging_service.urllib.request.urlopen"
        ) as mock_open:
            res = get_sms_provider().send_sms_with_result(
                "0592007270",
                "Your AttendX code is 123456. Valid for 10 minutes. Don't share it.",
                purpose="REGISTRATION_OTP",
                otp_created_at=stale_ts,
            )
        self.assertFalse(res.ok)
        self.assertEqual(res.status, "DROPPED")
        mock_open.assert_not_called()
        self.assertEqual(MessagingDeliveryLog.objects.filter(status="DROPPED").count(), 1)

        # 2. Failover SMS provider uses mNotify when Arkesel fails
        http_500 = urllib.error.HTTPError(
            url="https://sms.arkesel.com/api/v2/sms/send",
            code=500,
            msg="Server Error",
            hdrs=None,
            fp=io.BytesIO(b"error"),
        )
        mnotify_ok = MagicMock()
        mnotify_ok.status = 200
        mnotify_ok.read.return_value = b'{"status":"success","summary":{"_id":"mn_123"}}'
        mnotify_cm = MagicMock()
        mnotify_cm.__enter__.return_value = mnotify_ok
        mnotify_cm.__exit__.return_value = False

        def _side_effect(req, timeout=7):
            if "arkesel.com" in req.full_url:
                raise http_500
            return mnotify_cm

        with patch.dict(
            "os.environ", {"ARKESEL_API_KEY": "test-arkesel", "MNOTIFY_API_KEY": "test-mnotify"}
        ), patch("accounts.messaging_service.time.sleep"), patch(
            "accounts.messaging_service.urllib.request.urlopen", side_effect=_side_effect
        ):
            failover_res = get_sms_provider().send_sms_with_result(
                "0592007270",
                "Your AttendX code is 654321. Valid for 10 minutes. Don't share it.",
                purpose="REGISTRATION_OTP",
            )
        self.assertTrue(failover_res.ok)
        self.assertEqual(failover_res.provider, "mnotify")
        self.assertEqual(failover_res.message_id, "mn_123")

        # 3. Provider delaying > 45s triggers suggest_email_fallback=True
        delayed_log = MessagingDeliveryLog.objects.get(id=failover_res.log_id)
        MessagingDeliveryLog.objects.filter(id=delayed_log.id).update(
            created_at=timezone.now() - timedelta(seconds=50)
        )
        with patch("accounts.messaging_service.refresh_delivery_status", return_value="SENT"):
            poll = self.client.get(f"/api/auth/register/otp-status/{delayed_log.id}/")
        self.assertEqual(poll.status_code, 200)
        self.assertTrue(poll.data["suggest_email_fallback"])
        self.assertGreaterEqual(poll.data["elapsed_seconds"], 45)


class DualEmailAndIdentityConfirmationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.dept = Department.objects.create(
            name="Department of Computer Science and Information Technology",
            code="CSIT",
            faculty="School of Physical Sciences",
        )
        self.prog = Programme.objects.create(
            name="BSc Computer Science",
            code="BSC_CS",
            award="BSc",
            department=self.dept,
            duration_years=4,
        )
        self.r_school = UniversityStudentRecord.objects.create(
            index_number="PS/CSC/24/0501",
            full_name="Kwabena Boateng",
            institutional_email="k.boateng@stu.ucc.edu.gh",
            phone_number="+233592007201",
            name_verified=True,
        )
        self.r_personal_match = UniversityStudentRecord.objects.create(
            index_number="PS/CSC/24/0502",
            full_name="Akosua Mensah",
            institutional_email="akosua.m@gmail.com",
            phone_number="",
            name_verified=True,
        )
        self.r_both = UniversityStudentRecord.objects.create(
            index_number="PS/CSC/24/0503",
            full_name="Yaw Osei",
            institutional_email="y.osei@stu.ucc.edu.gh",
            phone_number="",
            name_verified=True,
        )

    def test_school_only_personal_only_both_and_domain_guards(self):
        from unittest.mock import MagicMock, patch
        import json as _json
        import re as _re

        sent_payloads = []
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.read.return_value = b'{"id":"re_dual_1"}'
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_resp
        mock_cm.__exit__.return_value = False

        def _capture(req, timeout=7):
            sent_payloads.append(_json.loads(req.data.decode("utf-8")))
            return mock_cm

        # 1. Gmail in school_email field is rejected; @stu.ucc.edu.gh in personal_email field is rejected
        bad_school = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Kwabena Boateng",
                "index_number": "PS/CSC/24/0501",
                "school_email": "kwabena@gmail.com",
                "password": "StrongerPassword!2026",
                "programme_id": str(self.prog.id),
            },
            format="json",
        )
        self.assertEqual(bad_school.status_code, 400)
        self.assertIn("school_email", bad_school.data)

        bad_personal = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Kwabena Boateng",
                "index_number": "PS/CSC/24/0501",
                "personal_email": "k.boateng@stu.ucc.edu.gh",
                "password": "StrongerPassword!2026",
                "programme_id": str(self.prog.id),
            },
            format="json",
        )
        self.assertEqual(bad_personal.status_code, 400)
        self.assertIn("personal_email", bad_personal.data)

        # 2. School-only registration -> identity confirmed
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", side_effect=_capture):
            r1 = self.client.post(
                "/api/auth/register/",
                {
                    "role": "STUDENT",
                    "full_name": "Kwabena Boateng",
                    "index_number": "PS/CSC/24/0501",
                    "school_email": "k.boateng@stu.ucc.edu.gh",
                    "password": "StrongerPassword!2026",
                    "programme_id": str(self.prog.id),
                    "preferred_channel": "SCHOOL_EMAIL",
                },
                format="json",
            )
        self.assertEqual(r1.status_code, 201)
        self.assertTrue(r1.data["identity_confirmed"])
        self.assertEqual(sent_payloads[-1]["to"], ["k.boateng@stu.ucc.edu.gh"])

        # 3. Personal-only matching roster email -> identity confirmed
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", side_effect=_capture):
            r2 = self.client.post(
                "/api/auth/register/",
                {
                    "role": "STUDENT",
                    "full_name": "Akosua Mensah",
                    "index_number": "PS/CSC/24/0502",
                    "personal_email": "akosua.m@gmail.com",
                    "password": "StrongerPassword!2026",
                    "programme_id": str(self.prog.id),
                    "preferred_channel": "PERSONAL_EMAIL",
                },
                format="json",
            )
        self.assertEqual(r2.status_code, 201)
        self.assertTrue(r2.data["identity_confirmed"])

        # 4. Both emails, personal selected -> code goes ONLY to personal; school stays unverified;
        #    if neither matches roster -> identity unconfirmed & appears on review list
        self.r_both.institutional_email = "other@stu.ucc.edu.gh"
        self.r_both.save(update_fields=["institutional_email"])
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", side_effect=_capture):
            r3 = self.client.post(
                "/api/auth/register/",
                {
                    "role": "STUDENT",
                    "full_name": "Yaw Osei",
                    "index_number": "PS/CSC/24/0503",
                    "school_email": "y.osei@stu.ucc.edu.gh",
                    "personal_email": "yaw.osei@gmail.com",
                    "password": "StrongerPassword!2026",
                    "programme_id": str(self.prog.id),
                    "preferred_channel": "PERSONAL_EMAIL",
                },
                format="json",
            )
        self.assertEqual(r3.status_code, 201)
        self.assertFalse(r3.data["identity_confirmed"])
        self.assertEqual(sent_payloads[-1]["to"], ["yaw.osei@gmail.com"])
        code_3 = _re.search(r"\b(\d{6})\b", sent_payloads[-1]["html"]).group(1)

        # Verify OTP -> personal_email_verified=True, school_email_verified=False
        v3 = self.client.post(
            "/api/auth/register/verify-otp/",
            {"index_number": "PS/CSC/24/0503", "code": code_3},
            format="json",
        )
        self.assertEqual(v3.status_code, 200)
        u3 = User.objects.get(student_profile__index_number="PS/CSC/24/0503")
        self.assertTrue(u3.personal_email_verified)
        self.assertFalse(u3.school_email_verified)
        self.assertEqual(u3.verified_email_type, "PERSONAL")

        # Duplicate email across accounts/fields rejected
        dup = self.client.post(
            "/api/auth/register/",
            {
                "role": "STUDENT",
                "full_name": "Kwabena Boateng",
                "index_number": "PS/CSC/24/0501",
                "personal_email": "yaw.osei@gmail.com",
                "password": "StrongerPassword!2026",
                "programme_id": str(self.prog.id),
            },
            format="json",
        )
        self.assertEqual(dup.status_code, 400)

        # Password reset only uses verified email (yaw.osei@gmail.com), NOT unverified school email
        sent_payloads.clear()
        with patch.dict(
            "os.environ", {"RESEND_API_KEY": "test-resend", "EMAIL_FROM": "AttendX <noreply@attendx.ucc.edu.gh>"}
        ), patch("accounts.messaging_service.urllib.request.urlopen", side_effect=_capture):
            fp = self.client.post(
                "/api/auth/forgot-password/",
                {"identifier": "y.osei@stu.ucc.edu.gh"},
                format="json",
            )
        self.assertEqual(fp.status_code, 200)
        self.assertEqual(sent_payloads[-1]["to"], ["yaw.osei@gmail.com"])

        # Admin review list shows u3 as UNCONFIRMED; strict mode blocks login until approved
        admin = User.objects.create_user(
            email="admin_rev@ucc.edu.gh",
            password="StrongerPassword!2026",
            role="ADMIN",
            full_name="Admin Rev",
        )
        from biometrics.models import BiometricSystemConfig
        cfg = BiometricSystemConfig.get_active()
        cfg.strict_identity_confirmation = True
        cfg.save(update_fields=["strict_identity_confirmation"])

        blocked_login = self.client.post(
            "/api/auth/student/login/",
            {"identifier": "yaw.osei@gmail.com", "password": "StrongerPassword!2026"},
            format="json",
        )
        self.assertEqual(blocked_login.status_code, 400)

        self.client.force_authenticate(user=admin)
        rev_list = self.client.get("/api/auth/registration-review/?status=UNCONFIRMED")
        self.assertEqual(rev_list.status_code, 200)
        self.assertTrue(any(s["index_number"] == "PS/CSC/24/0503" for s in rev_list.data["students"]))

        approve_res = self.client.post(
            f"/api/auth/registration-review/{u3.id}/",
            {"action": "APPROVE"},
            format="json",
        )
        self.assertEqual(approve_res.status_code, 200)

        self.client.force_authenticate(user=None)
        ok_login = self.client.post(
            "/api/auth/student/login/",
            {"identifier": "yaw.osei@gmail.com", "password": "StrongerPassword!2026"},
            format="json",
        )
        self.assertEqual(ok_login.status_code, 200)



