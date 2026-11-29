import logging
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from notifications.models import Notification
from students.models import StudentProfile, UniversityStudentRecord
from students.normalization import is_valid_ucc_index_format, normalize_index_number
from .messaging_service import (
    DeliveryResult,
    get_email_provider,
    get_sms_provider,
    normalize_ghana_phone_for_sms,
)
from .models import RegistrationOTP, SecurityAuditLog, User
from .security_service import get_client_ip, parse_device_info, record_successful_login
from .serializers import UserProfileSerializer

logger = logging.getLogger(__name__)

GENERIC_ROSTER_MISMATCH_MSG = (
    "We couldn't verify your details against the class list. "
    "Check your index number, name and email, or contact your lecturer."
)


class RegisterRateThrottle(AnonRateThrottle):
    scope = "register"


class OTPVerifyRateThrottle(AnonRateThrottle):
    scope = "otp_verify"


def mask_index(idx: str) -> str:
    if not idx or len(idx) < 4:
        return "***"
    return f"{idx[:-4]}****"


def mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 4:
        return "***"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def check_index_rate_limit(index_number: str, scope: str, max_attempts: int = 8, window_seconds: int = 600) -> bool:
    if not index_number:
        return True
    key = f"idx_rl:{scope}:{index_number}"
    count = cache.get(key, 0)
    if count >= max_attempts:
        return False
    cache.set(key, count + 1, timeout=window_seconds)
    return True


def record_sanitized_registration_failure(request, index_number: str, reason: str, action: str = "REGISTRATION_FAILED") -> None:
    SecurityAuditLog.objects.create(
        actor_email=mask_index(index_number),
        actor_role="STUDENT",
        action=action,
        description=f"Verification failed ({reason}) for index {mask_index(index_number)}.",
        affected_model="StudentProfile",
        ip_address=get_client_ip(request),
        device_info=parse_device_info(request)[2][:255],
        status="FAILED",
    )


def _resolve_destinations(user: User, registry_record: UniversityStudentRecord) -> tuple[str, str, str]:
    school_email = (getattr(user, "school_email", None) or "").strip().lower()
    personal_email = (getattr(user, "personal_email", None) or "").strip().lower()
    if not school_email and not personal_email:
        fallback = (user.email or "").strip().lower()
        if fallback and not fallback.endswith("@pending.ucc.local"):
            if fallback.endswith("@stu.ucc.edu.gh") or fallback.endswith("@ucc.edu.gh"):
                school_email = fallback
            else:
                personal_email = fallback
    target_phone = (user.phone_number or registry_record.phone_number or "").strip()
    return school_email, personal_email, target_phone


def issue_and_send_registration_otp(
    user: User,
    registry_record: UniversityStudentRecord,
    channel: str = "AUTO",
) -> tuple[RegistrationOTP | None, DeliveryResult, dict]:
    raw_ch = str(channel or "AUTO").strip().upper()
    school_email, personal_email, target_phone = _resolve_destinations(user, registry_record)
    destinations = {
        "school_email": mask_email(school_email) if school_email else "",
        "personal_email": mask_email(personal_email) if personal_email else "",
        "email": mask_email(school_email or personal_email) if (school_email or personal_email) else "",
        "phone": mask_phone(target_phone) if target_phone else "",
    }

    if raw_ch in ("PHONE", "SMS"):
        chosen = "PHONE"
        target_email = ""
        target_email_type = ""
        chosen_key = "PHONE"
    elif raw_ch == "PERSONAL_EMAIL":
        chosen = "EMAIL"
        target_email = personal_email
        target_email_type = "PERSONAL"
        chosen_key = "PERSONAL_EMAIL"
    elif raw_ch == "SCHOOL_EMAIL":
        chosen = "EMAIL"
        target_email = school_email
        target_email_type = "SCHOOL"
        chosen_key = "SCHOOL_EMAIL"
    else:
        chosen = "EMAIL"
        if school_email:
            target_email = school_email
            target_email_type = "SCHOOL"
            chosen_key = "SCHOOL_EMAIL"
        else:
            target_email = personal_email
            target_email_type = "PERSONAL" if personal_email else ""
            chosen_key = "PERSONAL_EMAIL"

    code = f"{secrets.randbelow(1000000):06d}"
    otp_created_at = timezone.now()

    if chosen == "PHONE":
        if not target_phone or not normalize_ghana_phone_for_sms(target_phone):
            return (
                None,
                DeliveryResult(
                    ok=False,
                    provider="arkesel",
                    status="FAILED",
                    error="No valid Ghana phone number is set for SMS. Enter a Ghana number or use Email.",
                ),
                destinations,
            )
        result = get_sms_provider().send_sms_with_result(
            target_phone,
            f"Your AttendX code is {code}. Valid for 10 minutes. Don't share it.",
            purpose="REGISTRATION_OTP",
            otp_created_at=otp_created_at,
        )
        dest_masked = destinations["phone"]
    else:
        if not target_email:
            return (
                None,
                DeliveryResult(
                    ok=False,
                    provider="resend",
                    status="FAILED",
                    error="No email address is set for that choice. Enter an email or pick another channel.",
                ),
                destinations,
            )
        result = get_email_provider().send_html_with_result(
            target_email,
            "AttendX UCC – Student Registration Verification Code",
            (
                f"<p>Your AttendX code is: "
                f"<strong style='font-size:20px;letter-spacing:4px'>{code}</strong></p>"
                "<p>Valid for 10 minutes. Don't share it.</p>"
            ),
            (
                f"Your AttendX code is {code}. Valid for 10 minutes. Don't share it."
            ),
            purpose="REGISTRATION_OTP",
            otp_created_at=otp_created_at,
        )
        dest_masked = mask_email(target_email)

    if not result.ok:
        return None, result, destinations

    RegistrationOTP.objects.filter(user=user, purpose="STUDENT_REG", is_used=False).update(is_used=True)
    otp = RegistrationOTP.objects.create(
        user=user,
        index_number=registry_record.index_number,
        purpose="STUDENT_REG",
        code_hash=make_password(code),
        delivery_channel=chosen,
        target_email=target_email,
        target_email_type=target_email_type,
        destination_masked=dest_masked,
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    destinations["selected_option"] = chosen_key
    return otp, result, destinations


class RegisterVerifyOTPView(APIView):
    """Confirm 6-digit registration OTP to activate student account and issue JWTs."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [OTPVerifyRateThrottle]

    @transaction.atomic
    def post(self, request):
        idx = normalize_index_number(request.data.get("index_number"))
        code = str(request.data.get("code") or "").strip()

        if not is_valid_ucc_index_format(idx) or not code.isdigit() or len(code) != 6:
            return Response(
                {"error": "Provide a valid index number and 6-digit verification code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not check_index_rate_limit(idx, "otp_verify", max_attempts=10, window_seconds=600):
            return Response(
                {"error": "Too many verification attempts. Please wait 10 minutes and try again."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        otp = (
            RegistrationOTP.objects.filter(index_number=idx, purpose="STUDENT_REG", is_used=False)
            .select_related("user")
            .order_by("-created_at")
            .first()
        )
        if not otp:
            record_sanitized_registration_failure(request, idx, "No active OTP", action="OTP_FAILED")
            return Response(
                {"error": "No active verification code found. Request a new code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if timezone.now() > otp.expires_at:
            otp.is_used = True
            otp.save(update_fields=["is_used"])
            record_sanitized_registration_failure(request, idx, "OTP expired", action="OTP_FAILED")
            return Response(
                {"error": "This code has expired. Request a new one."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if otp.attempts >= otp.max_attempts:
            otp.is_used = True
            otp.save(update_fields=["is_used"])
            record_sanitized_registration_failure(request, idx, "Max OTP attempts exceeded", action="OTP_FAILED")
            return Response(
                {"error": "Maximum verification attempts exceeded. Please request a new code."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        if not check_password(code, otp.code_hash):
            otp.attempts += 1
            otp.save(update_fields=["attempts"])
            remaining = max(0, otp.max_attempts - otp.attempts)
            record_sanitized_registration_failure(request, idx, "Invalid OTP code", action="OTP_FAILED")
            return Response(
                {
                    "error": (
                        "Invalid verification code. Maximum attempts reached; request a new code."
                        if remaining == 0
                        else f"Invalid verification code. {remaining} attempt(s) remaining."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        otp.is_used = True
        otp.save(update_fields=["is_used"])

        user = otp.user
        user.is_active = True
        update_user_fields = ["is_active", "updated_at"]
        if otp.delivery_channel == "EMAIL":
            if otp.target_email_type == "SCHOOL" or (otp.target_email and otp.target_email == user.school_email):
                user.school_email_verified = True
                user.verified_email_type = "SCHOOL"
                update_user_fields.extend(["school_email_verified", "verified_email_type"])
            elif otp.target_email_type == "PERSONAL" or (otp.target_email and otp.target_email == user.personal_email):
                user.personal_email_verified = True
                user.verified_email_type = "PERSONAL"
                update_user_fields.extend(["personal_email_verified", "verified_email_type"])
        user.save(update_fields=update_user_fields)

        strict_blocked = False
        if hasattr(user, "student_profile"):
            sp = user.student_profile
            sp.verification_status = "VERIFIED"
            sp.verification_source = "REGISTRY_MATCH"
            sp.verification_channel = otp.delivery_channel
            sp.verified_at = timezone.now()
            sp.save(
                update_fields=[
                    "verification_status",
                    "verification_source",
                    "verification_channel",
                    "verified_at",
                    "updated_at",
                ]
            )
            from biometrics.models import BiometricSystemConfig
            if BiometricSystemConfig.get_active().strict_identity_confirmation:
                if not sp.identity_confirmed and sp.identity_review_status != "APPROVED":
                    strict_blocked = True

            from students.services import auto_enroll_student_courses

            auto_enroll_student_courses(
                user,
                department=sp.department,
                academic_level=sp.academic_level,
                programme=sp.programme,
            )

        UniversityStudentRecord.objects.filter(index_number=idx).update(user=user)

        Notification.objects.create(
            recipient=user,
            title="Welcome to AttendX – University of Cape Coast",
            message=(
                f"Hello {user.full_name}, your student account ({idx}) has been verified and activated."
            ),
            notification_type="SYSTEM",
        )

        if strict_blocked:
            return Response(
                {
                    "message": "Your code is verified, but strict mode is enabled. An administrator must confirm your identity before your first sign-in.",
                    "pending_identity_review": True,
                    "tokens": None,
                },
                status=status.HTTP_200_OK,
            )

        from .views import get_tokens_for_user

        tokens = get_tokens_for_user(user)
        jti = tokens.pop("jti", "")
        record_successful_login(user, jti, request)
        return Response(
            {
                "message": "Account verified and activated.",
                "user": UserProfileSerializer(user).data,
                "tokens": tokens,
            },
            status=status.HTTP_200_OK,
        )


class RegisterResendOTPView(APIView):
    """Send or resend a 6-digit OTP via Email or Phone (SMS), with 60s cooldown & 5/hour limits."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [OTPVerifyRateThrottle]

    def post(self, request):
        idx = normalize_index_number(request.data.get("index_number"))
        if not is_valid_ucc_index_format(idx):
            return Response({"error": GENERIC_ROSTER_MISMATCH_MSG}, status=status.HTTP_400_BAD_REQUEST)

        # 60-second cooldown per account
        cd_key = f"otp_cd:{idx}"
        if cache.get(cd_key):
            return Response(
                {"error": "Please wait 60 seconds before requesting another code."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        # Max 5 sends per hour per account and per IP
        ip = get_client_ip(request)
        if not check_index_rate_limit(idx, "otp_hr", max_attempts=5, window_seconds=3600):
            return Response(
                {"error": "Hourly code limit (5 per hour) reached for this account. Try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        if not check_index_rate_limit(f"ip:{ip}", "otp_hr_ip", max_attempts=5, window_seconds=3600):
            return Response(
                {"error": "Hourly code limit (5 per hour) reached for this network. Try again later."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        sp = StudentProfile.objects.filter(index_number=idx).select_related("user").first()
        registry_record = UniversityStudentRecord.objects.filter(index_number=idx, is_active=True).first()
        if not sp or not registry_record or sp.user.is_active:
            return Response(
                {"error": "No pending registration found for this index number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = sp.user
        # Allow unactivated user to update school_email, personal_email, or phone_number
        from .serializers import _email_in_use, _is_disposable_email

        new_email = (request.data.get("email") or "").strip().lower()
        new_school = (request.data.get("school_email") or "").strip().lower()
        new_personal = (request.data.get("personal_email") or "").strip().lower()
        channel = (request.data.get("channel") or "AUTO").strip().upper()
        if new_email and not new_school and not new_personal:
            if channel == "SCHOOL_EMAIL" or new_email.endswith("@stu.ucc.edu.gh"):
                new_school = new_email
            else:
                new_personal = new_email

        if new_school:
            if _is_disposable_email(new_school) or not new_school.endswith("@stu.ucc.edu.gh"):
                return Response(
                    {"error": "School email must be a valid @stu.ucc.edu.gh address."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if _email_in_use(new_school, exclude_user_id=user.id):
                return Response(
                    {"error": "That email is already linked to another account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.school_email = new_school
            user.email = new_school
            user.save(update_fields=["school_email", "email", "updated_at"])

        if new_personal:
            if _is_disposable_email(new_personal) or new_personal.endswith("@stu.ucc.edu.gh") or new_personal.endswith("@ucc.edu.gh"):
                return Response(
                    {"error": "Personal email must be a valid non-UCC email address."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if _email_in_use(new_personal, exclude_user_id=user.id):
                return Response(
                    {"error": "That email is already linked to another account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.personal_email = new_personal
            if not user.school_email:
                user.email = new_personal
            user.save(update_fields=["personal_email", "email", "updated_at"])

        new_phone = (request.data.get("phone_number") or "").strip()
        if new_phone:
            if not normalize_ghana_phone_for_sms(new_phone):
                return Response(
                    {"error": "Provide a valid Ghana phone number (e.g. 0592007270 or +233592007270)."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            user.phone_number = new_phone
            user.save(update_fields=["phone_number", "updated_at"])

        otp, result, destinations = issue_and_send_registration_otp(user, registry_record, channel=channel)
        if not result.ok or not otp:
            other = "EMAIL" if channel in ("PHONE", "SMS") else "PHONE"
            label = "SMS" if channel in ("PHONE", "SMS") else "Email"
            other_label = "Email" if other == "EMAIL" else "SMS"
            return Response(
                {
                    "delivery_ok": False,
                    "delivery_channel": channel,
                    "fallback_channel": other if destinations.get(other.lower() if other == "EMAIL" else "phone") else None,
                    "destinations": destinations,
                    "error": f"We couldn't send the code by {label}. Try {other_label} instead.",
                    "provider_error": result.error,
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        cache.set(cd_key, True, timeout=60)
        return Response(
            {
                "delivery_ok": True,
                "delivery_channel": otp.delivery_channel,
                "delivery_log_id": result.log_id,
                "destination": otp.destination_masked,
                "destinations": destinations,
                "cooldown_seconds": 60,
                "message": f"A 6-digit verification code was sent to {otp.destination_masked}.",
            }
        )


class RegisterOTPDeliveryStatusView(APIView):
    """Polls provider delivery status for a registration OTP attempt to trigger 45s email fallback."""

    permission_classes = [permissions.AllowAny]
    throttle_classes = [OTPVerifyRateThrottle]

    def get(self, request, log_id):
        from .messaging_service import refresh_delivery_status
        from .models import MessagingDeliveryLog

        log_entry = MessagingDeliveryLog.objects.filter(id=log_id, purpose="REGISTRATION_OTP").first()
        if not log_entry:
            return Response({"error": "Delivery record not found."}, status=status.HTTP_404_NOT_FOUND)

        current_status = refresh_delivery_status(log_entry)
        elapsed_seconds = max(0, int((timezone.now() - log_entry.created_at).total_seconds()))
        suggest_email_fallback = (
            log_entry.channel == "SMS"
            and current_status != "DELIVERED"
            and (elapsed_seconds >= 45 or current_status in ("FAILED", "DROPPED"))
        )
        return Response(
            {
                "log_id": str(log_entry.id),
                "channel": log_entry.channel,
                "provider": log_entry.provider,
                "status": current_status,
                "elapsed_seconds": elapsed_seconds,
                "suggest_email_fallback": suggest_email_fallback,
            }
        )
