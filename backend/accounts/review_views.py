from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import IndexDisputeReport, User
from notifications.models import Notification
from accounts.security_service import record_security_audit, revoke_all_user_sessions
from students.models import StudentProfile
from students.normalization import is_valid_ucc_index_format, normalize_index_number


class IsAdminOrLecturerRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "role", "") in ("ADMIN", "DEPT_ADMIN", "LECTURER")
        )


class IndexDisputeReportCreateView(APIView):
    """Public endpoint for 'This is my index number' dispute reports when registration fails."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        idx = normalize_index_number(request.data.get("index_number"))
        reporter_name = (request.data.get("full_name") or "").strip()[:180]
        reporter_email = (request.data.get("email") or "").strip().lower()[:180]
        details = (request.data.get("details") or "").strip()[:500]

        if not idx or not is_valid_ucc_index_format(idx):
            return Response(
                {"error": "Provide a valid UCC index number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        report = IndexDisputeReport.objects.create(
            index_number=idx,
            reporter_name=reporter_name,
            reporter_email=reporter_email,
            details=details or "Student reported that this index number belongs to them.",
        )

        admins = User.objects.filter(role__in=["ADMIN", "DEPT_ADMIN"], is_active=True)
        Notification.objects.bulk_create(
            [
                Notification(
                    recipient=adm,
                    title=f"Index Ownership Dispute: {idx}",
                    message=f"{reporter_name or 'A student'} reported 'This is my index number' for {idx}.",
                    notification_type="SYSTEM",
                )
                for adm in admins
            ]
        )
        return Response(
            {
                "id": str(report.id),
                "message": "Your report has been sent to an administrator for review.",
            },
            status=status.HTTP_201_CREATED,
        )


class RegistrationReviewListView(APIView):
    """Admin / Lecturer list of unconfirmed registrations, flagged face enrollments, and index disputes."""

    permission_classes = [IsAdminOrLecturerRole]

    def get(self, request):
        status_filter = (request.query_params.get("status") or "UNCONFIRMED").strip().upper()
        qs = StudentProfile.objects.select_related(
            "user", "department", "programme", "user__biometric_profile"
        ).order_by("-created_at")

        if status_filter == "ALL":
            qs = qs.filter(identity_confirmed=False)
        else:
            qs = qs.filter(identity_review_status=status_filter)

        items = []
        for sp in qs[:100]:
            bp = getattr(sp.user, "biometric_profile", None)
            items.append(
                {
                    "student_id": str(sp.user.id),
                    "profile_id": str(sp.id),
                    "index_number": sp.index_number,
                    "full_name": sp.user.full_name,
                    "school_email": sp.user.school_email or "",
                    "personal_email": sp.user.personal_email or "",
                    "school_email_verified": sp.user.school_email_verified,
                    "personal_email_verified": sp.user.personal_email_verified,
                    "phone_number": sp.user.phone_number or "",
                    "verification_channel": sp.verification_channel or "",
                    "identity_confirmed": sp.identity_confirmed,
                    "identity_review_status": sp.identity_review_status,
                    "identity_review_note": sp.identity_review_note,
                    "department_name": sp.department.name if sp.department else "",
                    "programme_name": sp.programme.name if sp.programme else "",
                    "is_suspended": sp.user.is_suspended,
                    "biometric_status": bp.enrollment_status if bp else "NOT_ENROLLED",
                    "face_flagged_for_review": bool(bp and bp.flagged_for_review),
                    "created_at": sp.created_at.isoformat(),
                }
            )

        disputes = [
            {
                "id": str(d.id),
                "index_number": d.index_number,
                "reporter_name": d.reporter_name,
                "reporter_email": d.reporter_email,
                "details": d.details,
                "status": d.status,
                "created_at": d.created_at.isoformat(),
            }
            for d in IndexDisputeReport.objects.order_by("-created_at")[:50]
        ]

        return Response({"students": items, "disputes": disputes})


class RegistrationReviewActionView(APIView):
    """Approve, reject, or revoke access for an unconfirmed student registration."""

    permission_classes = [IsAdminOrLecturerRole]

    @transaction.atomic
    def post(self, request, student_id):
        action = (request.data.get("action") or "").strip().upper()
        note = (request.data.get("note") or "").strip()[:300]
        if action not in ("APPROVE", "REJECT", "REVOKE"):
            return Response(
                {"error": "Action must be APPROVE, REJECT, or REVOKE."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        sp = StudentProfile.objects.filter(user_id=student_id).select_related("user").first()
        if not sp:
            return Response({"error": "Student not found."}, status=status.HTTP_404_NOT_FOUND)

        if action == "APPROVE":
            sp.identity_confirmed = True
            sp.identity_review_status = "APPROVED"
            sp.user.is_suspended = False
            sp.user.save(update_fields=["is_suspended", "updated_at"])
            bp = getattr(sp.user, "biometric_profile", None)
            if bp and bp.flagged_for_review:
                bp.flagged_for_review = False
                bp.save(update_fields=["flagged_for_review", "updated_at"])
        else:
            # REJECT or REVOKE: only Admins can revoke/reject if strict, or lecturers/admins per policy
            sp.identity_confirmed = False
            sp.identity_review_status = "REJECTED"
            sp.user.is_suspended = True
            sp.user.save(update_fields=["is_suspended", "updated_at"])
            revoke_all_user_sessions(sp.user, actor=request.user, request=request)

        sp.identity_reviewed_by = request.user
        sp.identity_reviewed_at = timezone.now()
        if note:
            sp.identity_review_note = note
        sp.save(
            update_fields=[
                "identity_confirmed",
                "identity_review_status",
                "identity_reviewed_by",
                "identity_reviewed_at",
                "identity_review_note",
                "updated_at",
            ]
        )

        record_security_audit(
            action="PROFILE_UPDATED",
            description=f"Registration review {action} for {sp.index_number}.",
            actor=request.user,
            affected_model="StudentProfile",
            affected_id=sp.user.id,
            request=request,
        )
        return Response(
            {
                "message": f"Student {sp.index_number} marked as {sp.identity_review_status}.",
                "identity_review_status": sp.identity_review_status,
                "identity_confirmed": sp.identity_confirmed,
            }
        )
