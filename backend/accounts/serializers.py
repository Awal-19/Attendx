from rest_framework import serializers
from django.db import transaction
from django.db.models import Q
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from .models import User
from students.models import StudentProfile
from students.normalization import (
    is_valid_ucc_index_format,
    names_match_tolerantly,
    normalize_index_number,
)
from students.services import lookup_verified_student_record, auto_enroll_student_courses
from lecturers.models import LecturerProfile
from academics.models import Department, Programme, CourseEnrollment


class StudentProfileInlineSerializer(serializers.ModelSerializer):
    college_name = serializers.CharField(source="department.college.name", read_only=True, allow_null=True)
    school_faculty_name = serializers.CharField(
        source="department.school_faculty.name", read_only=True, allow_null=True
    )
    department_name = serializers.CharField(source="department.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    programme_name = serializers.CharField(source="programme.name", read_only=True)
    programme_code = serializers.CharField(source="programme.code", read_only=True)

    class Meta:
        model = StudentProfile
        fields = [
            "id",
            "index_number",
            "college_name",
            "school_faculty_name",
            "department",
            "department_name",
            "department_code",
            "programme",
            "programme_name",
            "programme_code",
            "academic_level",
            "admission_year",
            "verification_status",
            "verification_source",
            "verification_channel",
            "identity_confirmed",
            "identity_review_status",
            "identity_review_note",
            "verified_at",
        ]


class LecturerProfileInlineSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)

    class Meta:
        model = LecturerProfile
        fields = [
            "id",
            "staff_id",
            "title",
            "department",
            "department_name",
            "department_code",
            "specialization",
            "office_location",
        ]


class UserProfileSerializer(serializers.ModelSerializer):
    student_profile = StudentProfileInlineSerializer(read_only=True)
    lecturer_profile = LecturerProfileInlineSerializer(read_only=True)
    registered_courses = serializers.SerializerMethodField()
    biometric_status = serializers.SerializerMethodField()
    assigned_department_name = serializers.CharField(
        source="assigned_department.name", read_only=True
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "school_email",
            "personal_email",
            "school_email_verified",
            "personal_email_verified",
            "verified_email_type",
            "full_name",
            "role",
            "assigned_department",
            "assigned_department_name",
            "phone_number",
            "avatar_url",
            "institution",
            "is_active",
            "is_suspended",
            "date_joined",
            "student_profile",
            "lecturer_profile",
            "registered_courses",
            "biometric_status",
        ]
        read_only_fields = [
            "id",
            "email",
            "school_email",
            "personal_email",
            "school_email_verified",
            "personal_email_verified",
            "verified_email_type",
            "role",
            "assigned_department",
            "is_suspended",
            "date_joined",
        ]

    def get_biometric_status(self, obj):
        if obj.role != "STUDENT":
            return None
        bp = getattr(obj, "biometric_profile", None)
        return {
            "enrollment_status": bp.enrollment_status if bp else "NOT_ENROLLED",
            "liveness_enabled": bp.liveness_enabled if bp else True,
            "enrolled_at": bp.enrolled_at.isoformat() if bp and bp.enrolled_at else None,
        }

    def get_registered_courses(self, obj):
        if obj.role != "STUDENT":
            return []
        enrollments = CourseEnrollment.objects.filter(
            student=obj, status="ENROLLED", course__is_active=True
        ).select_related("course__department", "course__programme", "course__lecturer")
        return [
            {
                "id": str(enr.course.id),
                "code": enr.course.code,
                "title": enr.course.title,
                "credit_hours": enr.course.credit_hours,
                "level": enr.course.level,
                "department_name": enr.course.department.name if enr.course.department else "",
                "programme_name": enr.course.programme.name if enr.course.programme else "",
                "lecturer_name": enr.course.lecturer.full_name if enr.course.lecturer else "TBA",
                "venue": enr.course.venue,
                "schedule_day": enr.course.schedule_day,
                "schedule_time": enr.course.schedule_time,
                "status": enr.status,
            }
            for enr in enrollments
        ]


DISPOSABLE_EMAIL_DOMAINS = {
    "mailinator.com",
    "tempmail.com",
    "10minutemail.com",
    "guerrillamail.com",
    "yopmail.com",
    "trashmail.com",
    "throwawaymail.com",
    "temp-mail.org",
    "getnada.com",
    "sharklasers.com",
    "dispostable.com",
    "fakeinbox.com",
    "maildrop.cc",
    "mintemail.com",
    "mohmal.com",
    "emailondeck.com",
}


def _is_disposable_email(addr: str) -> bool:
    if not addr or "@" not in addr:
        return False
    domain = addr.split("@", 1)[1].strip().lower()
    return domain in DISPOSABLE_EMAIL_DOMAINS


def _email_in_use(addr: str, exclude_user_id=None) -> bool:
    if not addr:
        return False
    qs = User.objects.filter(
        Q(email__iexact=addr) | Q(school_email__iexact=addr) | Q(personal_email__iexact=addr)
    )
    if exclude_user_id:
        qs = qs.exclude(id=exclude_user_id)
    return qs.exists()


class RegisterSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=180)
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    school_email = serializers.EmailField(required=False, allow_blank=True, default="")
    personal_email = serializers.EmailField(required=False, allow_blank=True, default="")
    password = serializers.CharField(write_only=True, min_length=8)
    role = serializers.ChoiceField(choices=["STUDENT"], default="STUDENT")
    phone_number = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    institution = serializers.CharField(
        max_length=180, required=False, default="University of Cape Coast (UCC)"
    )

    # Student specific fields (submitted values; never treated as verified unless matched with university registry)
    index_number = serializers.CharField(max_length=40, required=False, allow_blank=True)
    department_id = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    department_name = serializers.CharField(max_length=180, required=False, allow_blank=True)
    programme_id = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    programme_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    academic_level = serializers.ChoiceField(
        choices=["100", "200", "300", "400", "500", "600"],
        required=False,
        default="300",
    )

    # Lecturer specific fields
    staff_id = serializers.CharField(max_length=40, required=False, allow_blank=True)
    title = serializers.ChoiceField(
        choices=["Dr.", "Prof.", "Mr.", "Mrs.", "Ms.", "Ing."],
        required=False,
        default="Dr.",
    )
    specialization = serializers.CharField(max_length=180, required=False, allow_blank=True, default="")
    office_location = serializers.CharField(
        max_length=120, required=False, allow_blank=True, default="Science Complex, Block B"
    )

    def validate_email(self, value):
        return (value or "").strip().lower()

    def validate_school_email(self, value):
        return (value or "").strip().lower()

    def validate_personal_email(self, value):
        return (value or "").strip().lower()

    def validate(self, attrs):
        from .phone_views import normalize_ghana_phone
        from .registration_otp import GENERIC_ROSTER_MISMATCH_MSG

        role = attrs.get("role", "STUDENT")
        legacy_email = (attrs.get("email") or "").strip().lower()
        school_email = (attrs.get("school_email") or "").strip().lower()
        personal_email = (attrs.get("personal_email") or "").strip().lower()
        if not school_email and not personal_email and legacy_email:
            if legacy_email.endswith("@stu.ucc.edu.gh") or legacy_email.endswith("@ucc.edu.gh"):
                school_email = legacy_email
            else:
                personal_email = legacy_email

        password = attrs.get("password") or ""

        weak_passwords = {"1234567890a", "123456789a", "password123", "qwerty1234", "1234567890"}
        if password.lower() in weak_passwords:
            raise serializers.ValidationError(
                {"password": "This password is too common. Please choose a stronger password."}
            )
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)[0]})

        if role == "STUDENT":
            if not school_email and not personal_email:
                raise serializers.ValidationError(
                    {"error": "Enter at least one email address (your school email or personal email)."}
                )
            if school_email:
                if _is_disposable_email(school_email):
                    raise serializers.ValidationError(
                        {"school_email": "Disposable or temporary email addresses are not allowed."}
                    )
                if not school_email.endswith("@stu.ucc.edu.gh"):
                    raise serializers.ValidationError(
                        {"school_email": "School email must end in @stu.ucc.edu.gh."}
                    )
            if personal_email:
                if _is_disposable_email(personal_email):
                    raise serializers.ValidationError(
                        {"personal_email": "Disposable or temporary email addresses are not allowed."}
                    )
                if personal_email.endswith("@stu.ucc.edu.gh") or personal_email.endswith("@ucc.edu.gh"):
                    raise serializers.ValidationError(
                        {"personal_email": "Personal email must not be a @stu.ucc.edu.gh or @ucc.edu.gh address."}
                    )
            if school_email and personal_email and school_email == personal_email:
                raise serializers.ValidationError(
                    {"personal_email": "Personal email must be different from your school email."}
                )

            idx = normalize_index_number(attrs.get("index_number"))
            if not is_valid_ucc_index_format(idx):
                raise serializers.ValidationError({"error": GENERIC_ROSTER_MISMATCH_MSG})

            existing_sp = StudentProfile.objects.filter(index_number=idx).select_related("user").first()
            if existing_sp and existing_sp.user.is_active and existing_sp.user.has_usable_password():
                # Do not reveal which index numbers exist; use generic message
                raise serializers.ValidationError({"error": GENERIC_ROSTER_MISMATCH_MSG})

            claim_uid = existing_sp.user_id if existing_sp else None
            for addr, field_name in ((school_email, "school_email"), (personal_email, "personal_email")):
                if addr and _email_in_use(addr, exclude_user_id=claim_uid):
                    raise serializers.ValidationError(
                        {field_name: "This email address is already linked to an account."}
                    )

            registry_record = lookup_verified_student_record(idx)
            if not registry_record:
                from students.models import UniversityStudentRecord
                if not UniversityStudentRecord.objects.filter(is_active=True).exists():
                    raise serializers.ValidationError({"error": "Registration is not open yet."})
                raise serializers.ValidationError({"error": GENERIC_ROSTER_MISMATCH_MSG})

            is_index_only = (not registry_record.name_verified) or not (registry_record.full_name or "").strip()
            if is_index_only:
                if not (attrs.get("full_name") or "").strip():
                    raise serializers.ValidationError({"full_name": "Full name is required."})
            else:
                if not names_match_tolerantly(attrs.get("full_name"), registry_record.full_name):
                    raise serializers.ValidationError({"error": GENERIC_ROSTER_MISMATCH_MSG})

            roster_email = (registry_record.institutional_email or "").strip().lower()
            valid_roster_email = (
                roster_email if roster_email and "@" in roster_email and not roster_email.endswith("@pending.ucc.local") else ""
            )
            roster_phone = normalize_ghana_phone(registry_record.phone_number or "")
            raw_phone = (attrs.get("phone_number") or "").strip()
            typed_phone = normalize_ghana_phone(raw_phone) if raw_phone else ""
            if raw_phone and not typed_phone:
                raise serializers.ValidationError(
                    {"phone_number": "Enter a valid Ghana phone number (e.g. 0241234567 or +233 24 123 4567)."}
                )
            attrs["phone_number"] = typed_phone

            identity_confirmed = bool(
                (school_email and valid_roster_email and school_email == valid_roster_email)
                or (personal_email and valid_roster_email and personal_email == valid_roster_email)
                or (typed_phone and roster_phone and typed_phone == roster_phone)
            )

            attrs["school_email"] = school_email
            attrs["personal_email"] = personal_email
            attrs["email"] = school_email or personal_email
            attrs["index_number"] = idx
            attrs["_registry_record"] = registry_record
            attrs["_identity_confirmed"] = identity_confirmed
        elif role == "LECTURER":
            if User.objects.filter(email=email).exists():
                raise serializers.ValidationError(
                    {"email": "A user with this university email already exists."}
                )
            if not email.endswith("@ucc.edu.gh"):
                raise serializers.ValidationError(
                    {"email": "Please use a valid UCC faculty email address (@ucc.edu.gh)."}
                )
            sid = (attrs.get("staff_id") or "").strip().upper()
            if not sid:
                raise serializers.ValidationError({"staff_id": "Lecturer Staff ID is required."})
            if LecturerProfile.objects.filter(staff_id=sid).exists():
                raise serializers.ValidationError(
                    {"staff_id": "A lecturer with this Staff ID is already registered."}
                )
            attrs["staff_id"] = sid
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        role = validated_data.get("role", "STUDENT")
        department = None
        dept_id = (validated_data.get("department_id") or "").strip()
        dept_name = (validated_data.get("department_name") or "").strip()
        if dept_id:
            try:
                department = Department.objects.filter(id=dept_id).first()
            except Exception:
                department = None
        if not department and dept_name:
            code = "".join([w[0] for w in dept_name.split() if w and w[0].isalpha()])[:10].upper() or "UCC"
            department, _ = Department.objects.get_or_create(
                name=dept_name,
                defaults={"code": f"{code}-{Department.objects.count() + 1}"},
            )
        if not department:
            department = Department.objects.first()

        programme = None
        prog_id = (validated_data.get("programme_id") or "").strip()
        prog_name = (validated_data.get("programme_name") or "").strip()
        if prog_id:
            try:
                programme = Programme.objects.filter(id=prog_id).first()
            except Exception:
                programme = None
        if not programme and prog_name and department:
            pcode = "".join([w[0] for w in prog_name.split() if w and w[0].isalpha()])[:10].upper() or "PROG"
            programme, _ = Programme.objects.get_or_create(
                name=prog_name,
                defaults={
                    "code": f"{pcode}-{Programme.objects.count() + 1}",
                    "department": department,
                },
            )
        if not programme and department:
            programme = Programme.objects.filter(department=department).first()

        registry_record = validated_data.pop("_registry_record", None)
        identity_confirmed = validated_data.pop("_identity_confirmed", True)
        school_email = validated_data.get("school_email") or None
        personal_email = validated_data.get("personal_email") or None
        claimed_user = None
        if role == "STUDENT":
            existing_sp = (
                StudentProfile.objects.filter(index_number=validated_data["index_number"])
                .select_related("user")
                .first()
            )
            if existing_sp and (not existing_sp.user.has_usable_password() or not existing_sp.user.is_active):
                claimed_user = existing_sp.user
                claimed_user.email = validated_data["email"]
                claimed_user.school_email = school_email
                claimed_user.personal_email = personal_email
                claimed_user.school_email_verified = False
                claimed_user.personal_email_verified = False
                claimed_user.verified_email_type = ""
                claimed_user.full_name = validated_data["full_name"].strip()
                claimed_user.phone_number = validated_data.get("phone_number", "")
                claimed_user.institution = validated_data.get("institution", "University of Cape Coast (UCC)")
                claimed_user.is_active = False
                claimed_user.set_password(validated_data["password"])
                claimed_user.save()

        user = claimed_user or User.objects.create_user(
            email=validated_data["email"],
            school_email=school_email,
            personal_email=personal_email,
            school_email_verified=False,
            personal_email_verified=False,
            full_name=validated_data["full_name"].strip(),
            password=validated_data["password"],
            role=role,
            phone_number=validated_data.get("phone_number", ""),
            institution=validated_data.get("institution", "University of Cape Coast (UCC)"),
            is_active=(role != "STUDENT"),
        )

        if role == "STUDENT":
            registry_record = registry_record or lookup_verified_student_record(validated_data["index_number"])
            verified_prog = (registry_record.programme if registry_record else None) or programme
            # Server derives department strictly from the programme (ignoring any client department)
            verified_dept = (
                verified_prog.department
                if verified_prog
                else (registry_record.department if registry_record else None)
            )
            verified_level = registry_record.academic_level if registry_record else validated_data.get("academic_level", "300")
            admission_year = registry_record.admission_year if registry_record else 2024

            StudentProfile.objects.update_or_create(
                user=user,
                defaults={
                    "index_number": validated_data["index_number"],
                    "department": verified_dept,
                    "programme": verified_prog,
                    "academic_level": verified_level,
                    "admission_year": admission_year,
                    "verification_status": "PENDING",
                    "verification_source": "SELF_REGISTERED",
                    "identity_confirmed": identity_confirmed,
                    "identity_review_status": "CONFIRMED" if identity_confirmed else "UNCONFIRMED",
                    "verified_at": None,
                },
            )

        elif role == "LECTURER":
            LecturerProfile.objects.create(
                user=user,
                staff_id=validated_data["staff_id"],
                title=validated_data.get("title", "Dr."),
                department=department,
                specialization=validated_data.get("specialization", ""),
                office_location=validated_data.get("office_location", "Science Complex, Block B"),
            )

        return user


_DUMMY_PASSWORD_HASH = make_password("attendx-constant-time-dummy-password-2026")


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(
        required=False,
        help_text="Email address, Student Index Number, or Staff ID",
    )
    email = serializers.CharField(required=False)
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        raw_identifier = (attrs.get("identifier") or attrs.get("email") or "").strip()
        password = attrs.get("password")
        expected_roles = self.context.get("expected_roles")

        if not raw_identifier or not password:
            raise serializers.ValidationError("Both email/index number and password are required.")

        user_email = raw_identifier.lower()
        if "@" not in raw_identifier:
            if not expected_roles or "STUDENT" in expected_roles:
                norm_idx = normalize_index_number(raw_identifier)
                student_prof = StudentProfile.objects.filter(
                    index_number__iexact=norm_idx
                ).select_related("user").first()
                if student_prof:
                    user_email = student_prof.user.email
            if user_email == raw_identifier.lower() and (not expected_roles or "LECTURER" in expected_roles):
                lecturer_prof = LecturerProfile.objects.filter(
                    staff_id__iexact=raw_identifier
                ).select_related("user").first()
                if lecturer_prof:
                    user_email = lecturer_prof.user.email

        from .security_service import is_account_locked

        candidate = User.objects.filter(
            Q(email__iexact=user_email) | Q(school_email__iexact=user_email) | Q(personal_email__iexact=user_email)
        ).first()
        if candidate:
            user_email = candidate.email
            locked, mins = is_account_locked(candidate)
            if locked:
                raise serializers.ValidationError(
                    f"Account temporarily protected due to repeated failed attempts. Try again in {mins} minute(s)."
                )
            if candidate.is_suspended:
                raise serializers.ValidationError("Invalid credentials.")
        else:
            # Constant-time dummy hash check to prevent timing-based account enumeration
            check_password(password, _DUMMY_PASSWORD_HASH)
            raise serializers.ValidationError("Invalid credentials.")

        user = authenticate(username=user_email, password=password)
        if not user or not user.is_active:
            attrs["failed_email"] = user_email
            raise serializers.ValidationError("Invalid credentials.")

        if expected_roles and user.role not in expected_roles:
            attrs["failed_email"] = user_email
            raise serializers.ValidationError("Invalid credentials.")

        if user.role == "STUDENT" and hasattr(user, "student_profile"):
            sp = user.student_profile
            if sp.identity_review_status == "REJECTED":
                raise serializers.ValidationError("Your registration was rejected by an administrator.")
            from biometrics.models import BiometricSystemConfig
            if BiometricSystemConfig.get_active().strict_identity_confirmation:
                if not sp.identity_confirmed and sp.identity_review_status != "APPROVED":
                    raise serializers.ValidationError(
                        "Strict mode is enabled: your account is pending administrator identity confirmation before first sign-in."
                    )

        attrs["user"] = user
        return attrs
