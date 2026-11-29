import re
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.security_service import record_security_audit
from notifications.models import Notification


def normalize_ghana_phone(raw_phone: str) -> str:
    """
    Validates a Ghana phone number and normalizes it to 0XXXXXXXXX (10 digits).
    Accepts +233..., 233..., or 0... with spaces/dashes. Returns '' if invalid.
    """
    cleaned = re.sub(r"[\s\-()]", "", (raw_phone or "").strip())
    if cleaned.startswith("+233"):
        cleaned = "0" + cleaned[4:]
    elif cleaned.startswith("233") and len(cleaned) == 12:
        cleaned = "0" + cleaned[3:]
    if not re.fullmatch(r"0[235]\d{8}", cleaned):
        return ""
    return cleaned


def _mask_phone_for_audit(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) < 4:
        return "***"
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


class StudentPhoneChangeRequestView(APIView):
    """Validates and updates a student's optional Ghana contact phone number (no SMS verification)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        raw_phone = (request.data.get("phone_number") or "").strip()
        if not raw_phone:
            old_phone = user.phone_number or ""
            user.phone_number = ""
            user.save(update_fields=["phone_number", "updated_at"])
            record_security_audit(
                action="PROFILE_UPDATED",
                description=f"Contact phone number cleared (was {_mask_phone_for_audit(old_phone)}).",
                actor=user,
                affected_model="User",
                affected_id=user.id,
                request=request,
            )
            return Response({"message": "Contact phone number removed.", "phone_number": ""})

        normalized = normalize_ghana_phone(raw_phone)
        if not normalized:
            return Response(
                {"error": "Enter a valid Ghana phone number (e.g. 0241234567 or +233 24 123 4567)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        old_phone = user.phone_number or ""
        user.phone_number = normalized
        user.save(update_fields=["phone_number", "updated_at"])
        if hasattr(user, "registry_record") and user.registry_record:
            user.registry_record.phone_number = normalized
            user.registry_record.save(update_fields=["phone_number", "updated_at"])

        record_security_audit(
            action="PROFILE_UPDATED",
            description=(
                f"Contact phone number updated from {_mask_phone_for_audit(old_phone)} to {_mask_phone_for_audit(normalized)}."
            ),
            actor=user,
            affected_model="User",
            affected_id=user.id,
            request=request,
        )
        return Response(
            {
                "message": "Contact phone number updated.",
                "phone_number": normalized,
            }
        )


class ReportIncorrectRosterDetailsView(APIView):
    """Allows a student to report incorrect locked roster details to administrators."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        details = (request.data.get("details") or "").strip()[:500]
        if not details:
            return Response(
                {"error": "Please describe which details need correction."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        idx = user.student_profile.index_number if hasattr(user, "student_profile") else "N/A"
        admins = User.objects.filter(role__in=["ADMIN", "DEPT_ADMIN"], is_active=True)
        Notification.objects.bulk_create(
            [
                Notification(
                    recipient=adm,
                    title=f"Roster Correction Request: {idx}",
                    message=f"{user.full_name} ({idx}) reported: {details}",
                    notification_type="SYSTEM",
                )
                for adm in admins
            ]
        )
        record_security_audit(
            action="PROFILE_UPDATED",
            description=f"Student {idx} reported incorrect roster details: {details[:200]}",
            actor=user,
            affected_model="StudentProfile",
            affected_id=user.id,
            request=request,
        )
        return Response(
            {"message": "Your correction request has been sent to the department administrator."}
        )
