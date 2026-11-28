import csv
import difflib
import io
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsAdminUserRole, IsLecturerOrAdmin
from accounts.security_service import record_security_audit
from notifications.models import Notification
from .catalog_service import import_catalog_rows
from .models import Course, CourseCatalog, Department, ProgrammeCourse, normalize_course_code
from .serializers import CourseCatalogSerializer


def _find_similar_title_warnings(raw_title: str, exclude_code: str = "") -> list[dict]:
    norm_title = " ".join((raw_title or "").strip().lower().split())
    if not norm_title:
        return []
    warnings = []
    for entry in CourseCatalog.objects.exclude(course_code=exclude_code).only("id", "course_code", "course_title", "approval_status"):
        existing_norm = " ".join(entry.course_title.strip().lower().split())
        ratio = difflib.SequenceMatcher(None, norm_title, existing_norm).ratio()
        if ratio >= 0.72 or (len(norm_title) >= 6 and (norm_title in existing_norm or existing_norm in norm_title)):
            warnings.append(
                {
                    "id": str(entry.id),
                    "course_code": entry.course_code,
                    "course_title": entry.course_title,
                    "approval_status": entry.approval_status,
                    "similarity": round(ratio, 2),
                }
            )
    return warnings


class CourseCatalogListCreateView(generics.ListCreateAPIView):
    serializer_class = CourseCatalogSerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.IsAuthenticated()]
        return [IsAdminUserRole()]

    def get_queryset(self):
        user = self.request.user
        qs = CourseCatalog.objects.select_related(
            "department", "programme", "submitted_by", "reviewed_by"
        ).all()

        role = getattr(user, "role", "")
        mine_only = self.request.query_params.get("mine", "").lower() in ("true", "1")
        approval_filter = (self.request.query_params.get("approval_status") or "").strip().upper()

        if role in ("ADMIN", "DEPT_ADMIN") or getattr(user, "is_superuser", False):
            include_inactive = self.request.query_params.get("include_inactive", "").lower() in ("true", "1")
            if not include_inactive and not approval_filter:
                qs = qs.filter(Q(is_active=True) | Q(approval_status="PENDING"))
            if approval_filter in ("PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW"):
                qs = qs.filter(approval_status=approval_filter)
        elif role == "LECTURER":
            if mine_only:
                qs = qs.filter(submitted_by=user)
            else:
                qs = qs.filter(
                    Q(approval_status="APPROVED", is_active=True) | Q(submitted_by=user)
                )
            if approval_filter in ("PENDING", "APPROVED", "REJECTED", "NEEDS_REVIEW"):
                qs = qs.filter(approval_status=approval_filter)
        else:
            qs = qs.filter(approval_status="APPROVED", is_active=True)

        search = (self.request.query_params.get("search") or "").strip()
        if search:
            norm_search = normalize_course_code(search)
            qs = qs.filter(
                Q(course_code__icontains=search)
                | Q(course_code__icontains=norm_search)
                | Q(course_title__icontains=search)
            )

        level = (self.request.query_params.get("level") or "").strip()
        if level:
            qs = qs.filter(level=level)

        semester = (self.request.query_params.get("semester") or "").strip()
        if semester in ("1", "2"):
            qs = qs.filter(semester=int(semester))

        department_id = (self.request.query_params.get("department") or "").strip()
        if department_id:
            qs = qs.filter(department_id=department_id)

        programme_id = (self.request.query_params.get("programme") or "").strip()
        if programme_id:
            qs = qs.filter(Q(programme_id=programme_id) | Q(programme__isnull=True))

        return qs

    def perform_create(self, serializer):
        entry = serializer.save(
            approval_status="APPROVED",
            is_active=True,
            submitted_by=self.request.user,
            reviewed_by=self.request.user,
            reviewed_at=timezone.now(),
        )
        record_security_audit(
            action="CATALOG_MODIFIED",
            description=f"Added approved catalog course {entry.course_code} ({entry.course_title}).",
            actor=self.request.user,
            affected_model="CourseCatalog",
            affected_id=entry.id,
            request=self.request,
        )


class CourseCatalogDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = CourseCatalog.objects.select_related(
        "department", "programme", "submitted_by", "reviewed_by"
    ).all()
    serializer_class = CourseCatalogSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.IsAuthenticated()]
        return [IsAdminUserRole()]

    def perform_update(self, serializer):
        entry = serializer.save()
        record_security_audit(
            action="CATALOG_MODIFIED",
            description=f"Updated catalog course {entry.course_code} (active={entry.is_active}, status={entry.approval_status}).",
            actor=self.request.user,
            affected_model="CourseCatalog",
            affected_id=entry.id,
            request=self.request,
        )

    def perform_destroy(self, instance):
        code = instance.course_code
        cid = instance.id
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])
        record_security_audit(
            action="CATALOG_MODIFIED",
            description=f"Deactivated catalog course {code}.",
            actor=self.request.user,
            affected_model="CourseCatalog",
            affected_id=cid,
            request=self.request,
        )


class CourseCatalogCheckDuplicateView(APIView):
    permission_classes = [IsLecturerOrAdmin]

    def get(self, request):
        raw_code = (request.query_params.get("course_code") or "").strip()
        raw_title = (request.query_params.get("course_title") or "").strip()
        norm_code = normalize_course_code(raw_code) if raw_code else ""

        existing_code = None
        if norm_code:
            entry = CourseCatalog.objects.filter(course_code=norm_code).first()
            if entry:
                existing_code = CourseCatalogSerializer(entry).data

        similar_titles = _find_similar_title_warnings(raw_title, exclude_code=norm_code)
        return Response(
            {
                "normalized_code": norm_code,
                "code_exists": existing_code is not None,
                "existing_entry": existing_code,
                "similar_titles": similar_titles,
            }
        )


class CourseCatalogSubmitView(APIView):
    permission_classes = [IsLecturerOrAdmin]

    def post(self, request):
        raw_code = (request.data.get("course_code") or "").strip()
        raw_title = " ".join((request.data.get("course_title") or "").strip().split())
        level = str(request.data.get("level") or "300").strip()
        department_id = request.data.get("department")

        try:
            credits = int(request.data.get("credits") or 3)
            semester = int(request.data.get("semester") or 1)
        except (TypeError, ValueError):
            return Response({"error": "Credits and semester must be valid integers."}, status=status.HTTP_400_BAD_REQUEST)

        if not raw_code or not raw_title or not department_id:
            return Response(
                {"error": "course_code, course_title, and department are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        norm_code = normalize_course_code(raw_code)
        if CourseCatalog.objects.filter(course_code=norm_code).exists():
            return Response(
                {"error": f"Course code '{norm_code}' already exists in the catalog."},
                status=status.HTTP_409_CONFLICT,
            )

        department = Department.objects.filter(id=department_id).first()
        if not department:
            return Response({"error": "Department not found."}, status=status.HTTP_404_NOT_FOUND)

        warnings = _find_similar_title_warnings(raw_title, exclude_code=norm_code)
        entry = CourseCatalog.objects.create(
            course_code=norm_code,
            course_title=raw_title,
            credits=max(1, min(credits, 12)),
            level=level if level in ("100", "200", "300", "400", "500", "600") else "300",
            semester=semester if semester in (1, 2) else 1,
            department=department,
            approval_status="PENDING",
            submitted_by=request.user,
            is_active=False,
        )

        admins = User.objects.filter(role__in=["ADMIN", "DEPT_ADMIN"], is_active=True)
        notifications = [
            Notification(
                recipient=admin,
                title=f"Pending Course Submission: {norm_code}",
                message=f"{request.user.full_name} submitted {norm_code} - {raw_title} for catalog approval.",
                notification_type="ANNOUNCEMENT",
                category="ACADEMIC",
                related_course_code=norm_code,
            )
            for admin in admins
        ]
        if notifications:
            Notification.objects.bulk_create(notifications)

        record_security_audit(
            action="CATALOG_SUBMITTED",
            description=f"Lecturer submitted pending catalog course {norm_code} ({raw_title}).",
            actor=request.user,
            affected_model="CourseCatalog",
            affected_id=entry.id,
            request=request,
        )

        return Response(
            {
                "course": CourseCatalogSerializer(entry).data,
                "warnings": warnings,
            },
            status=status.HTTP_201_CREATED,
        )


class CourseCatalogApproveView(APIView):
    permission_classes = [IsAdminUserRole]

    def post(self, request, pk):
        entry = get_object_or_404(CourseCatalog, id=pk)
        entry.approval_status = "APPROVED"
        entry.is_active = True
        entry.reviewed_by = request.user
        entry.reviewed_at = timezone.now()
        entry.rejection_reason = ""
        entry.save()

        if entry.submitted_by:
            Notification.objects.create(
                recipient=entry.submitted_by,
                title=f"Course Approved: {entry.course_code}",
                message=f"Your submission {entry.course_code} - {entry.course_title} has been approved.",
                notification_type="ANNOUNCEMENT",
                category="ACADEMIC",
                related_course_code=entry.course_code,
            )

        record_security_audit(
            action="CATALOG_APPROVED",
            description=f"Approved catalog course {entry.course_code} ({entry.course_title}).",
            actor=request.user,
            affected_model="CourseCatalog",
            affected_id=entry.id,
            request=request,
        )
        return Response(CourseCatalogSerializer(entry).data)


class CourseCatalogRejectView(APIView):
    permission_classes = [IsAdminUserRole]

    def post(self, request, pk):
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response({"error": "Rejection reason is required."}, status=status.HTTP_400_BAD_REQUEST)

        entry = get_object_or_404(CourseCatalog, id=pk)
        entry.approval_status = "REJECTED"
        entry.is_active = False
        entry.reviewed_by = request.user
        entry.reviewed_at = timezone.now()
        entry.rejection_reason = reason
        entry.save()

        if entry.submitted_by:
            Notification.objects.create(
                recipient=entry.submitted_by,
                title=f"Course Submission Rejected: {entry.course_code}",
                message=f"Your submission {entry.course_code} - {entry.course_title} was rejected. Reason: {reason}",
                notification_type="ANNOUNCEMENT",
                category="ACADEMIC",
                related_course_code=entry.course_code,
            )

        record_security_audit(
            action="CATALOG_REJECTED",
            description=f"Rejected catalog course {entry.course_code}. Reason: {reason}",
            actor=request.user,
            affected_model="CourseCatalog",
            affected_id=entry.id,
            request=request,
        )
        return Response(CourseCatalogSerializer(entry).data)


class CourseCatalogMergeView(APIView):
    permission_classes = [IsAdminUserRole]

    @transaction.atomic
    def post(self, request):
        source_id = request.data.get("source_id")
        target_id = request.data.get("target_id")
        if not source_id or not target_id or str(source_id) == str(target_id):
            return Response(
                {"error": "Provide distinct 'source_id' (duplicate) and 'target_id' (canonical)."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        source = get_object_or_404(CourseCatalog, id=source_id)
        target = get_object_or_404(CourseCatalog, id=target_id)

        Course.objects.filter(catalog_entry=source).update(
            catalog_entry=target,
            code=target.course_code,
            title=target.course_title,
            credit_hours=target.credits,
            level=target.level,
            department=target.department,
        )
        for link in ProgrammeCourse.objects.filter(course=source):
            if not ProgrammeCourse.objects.filter(
                programme=link.programme, course=target, level=link.level, semester=link.semester
            ).exists():
                link.course = target
                link.save(update_fields=["course"])
            else:
                link.delete()

        source_code = source.course_code
        source.delete()

        record_security_audit(
            action="CATALOG_MERGED",
            description=f"Merged duplicate catalog course {source_code} into {target.course_code}.",
            actor=request.user,
            affected_model="CourseCatalog",
            affected_id=target.id,
            request=request,
        )
        return Response({"detail": f"Merged {source_code} into {target.course_code}."})


class CourseCatalogUploadCSVView(APIView):
    permission_classes = [IsAdminUserRole]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response({"error": "CSV file is required under 'file'."}, status=status.HTTP_400_BAD_REQUEST)

        dry_run = str(request.data.get("dry_run", "")).lower() in ("true", "1")
        try:
            decoded = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return Response({"error": "File must be UTF-8 encoded CSV."}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(decoded))
        required_cols = {"course_code", "course_title", "credits", "level", "semester", "department"}
        if not reader.fieldnames or not required_cols.issubset({c.strip() for c in reader.fieldnames}):
            return Response(
                {
                    "error": "CSV must contain columns: course_code, course_title, credits, level, semester, department."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        summary = import_catalog_rows(list(reader), dry_run=dry_run)
        if not dry_run:
            record_security_audit(
                action="CATALOG_CSV_IMPORTED",
                description=(
                    f"Imported course catalog CSV: {summary['created']} created, "
                    f"{summary['updated']} updated, {len(summary['malformed'])} malformed, "
                    f"{len(summary['duplicates'])} duplicates."
                ),
                actor=request.user,
                affected_model="CourseCatalog",
                request=request,
            )
        return Response(summary, status=status.HTTP_200_OK)
