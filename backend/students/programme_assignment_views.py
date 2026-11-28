import csv
import io
from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsAdminUserRole
from accounts.security_service import record_security_audit
from academics.models import Programme
from students.models import StudentProfile, UniversityStudentRecord
from students.normalization import normalize_index_number


def _apply_programme_to_student_records(programme: Programme, index_numbers: list[str] = None, prefix: str = None) -> int:
    qs_rec = UniversityStudentRecord.objects.all()
    qs_prof = StudentProfile.objects.all()
    if prefix:
        norm_prefix = normalize_index_number(prefix)
        qs_rec = qs_rec.filter(index_number__istartswith=norm_prefix)
        qs_prof = qs_prof.filter(index_number__istartswith=norm_prefix)
    elif index_numbers is not None:
        qs_rec = qs_rec.filter(index_number__in=index_numbers)
        qs_prof = qs_prof.filter(index_number__in=index_numbers)

    dept = programme.department
    updated_rec = qs_rec.update(programme=programme, department=dept)
    updated_prof = qs_prof.update(programme=programme, department=dept)
    return max(updated_rec, updated_prof)


class AssignProgrammeByPrefixView(APIView):
    permission_classes = [IsAdminUserRole]

    @transaction.atomic
    def post(self, request):
        prefix = (request.data.get("prefix") or "").strip()
        programme_id = request.data.get("programme_id")
        if not prefix or not programme_id:
            return Response(
                {"error": "Both 'prefix' (e.g. PS/CSC) and 'programme_id' are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        programme = Programme.objects.select_related("department").filter(id=programme_id).first()
        if not programme:
            return Response({"error": "Programme not found."}, status=status.HTTP_404_NOT_FOUND)

        updated_count = _apply_programme_to_student_records(programme, prefix=prefix)
        record_security_audit(
            action="PROGRAMME_ASSIGNED",
            description=f"Assigned programme '{programme.name}' to index prefix '{prefix}' ({updated_count} records).",
            actor=request.user,
            affected_model="Programme",
            affected_id=programme.id,
            request=request,
        )
        return Response(
            {"detail": f"Assigned {programme.name} to {updated_count} student record(s) matching '{prefix}'."}
        )


class AssignProgrammeIndividualView(APIView):
    permission_classes = [IsAdminUserRole]

    @transaction.atomic
    def post(self, request):
        programme_id = request.data.get("programme_id")
        student_id = request.data.get("student_id")
        raw_index = (request.data.get("index_number") or "").strip()

        if not programme_id or (not student_id and not raw_index):
            return Response(
                {"error": "Provide 'programme_id' and either 'student_id' or 'index_number'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        programme = Programme.objects.select_related("department").filter(id=programme_id).first()
        if not programme:
            return Response({"error": "Programme not found."}, status=status.HTTP_404_NOT_FOUND)

        if student_id:
            user = User.objects.filter(id=student_id, role="STUDENT").first()
            if not user or not hasattr(user, "student_profile"):
                return Response({"error": "Student not found."}, status=status.HTTP_404_NOT_FOUND)
            idx = user.student_profile.index_number
        else:
            idx = normalize_index_number(raw_index)

        updated = _apply_programme_to_student_records(programme, index_numbers=[idx])
        if updated == 0:
            return Response({"error": f"No student or registry record found for {idx}."}, status=status.HTTP_404_NOT_FOUND)

        record_security_audit(
            action="PROGRAMME_ASSIGNED",
            description=f"Assigned programme '{programme.name}' to student {idx}.",
            actor=request.user,
            affected_model="StudentProfile",
            request=request,
        )
        return Response({"detail": f"Assigned {programme.name} to {idx}."})


class AssignProgrammeCSVUploadView(APIView):
    permission_classes = [IsAdminUserRole]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @transaction.atomic
    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response({"error": "CSV file required under 'file'."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            decoded = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return Response({"error": "File must be UTF-8 encoded CSV."}, status=status.HTTP_400_BAD_REQUEST)

        reader = csv.DictReader(io.StringIO(decoded))
        if not reader.fieldnames or not {"index_number", "programme"}.issubset({c.strip() for c in reader.fieldnames}):
            return Response(
                {"error": "CSV must contain columns: index_number, programme."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        assigned = 0
        unmatched = []
        for idx_num, row in enumerate(reader, start=2):
            raw_idx = (row.get("index_number") or "").strip()
            raw_prog = (row.get("programme") or "").strip()
            if not raw_idx or not raw_prog:
                unmatched.append({"row": idx_num, "reason": "Missing index_number or programme"})
                continue
            norm_idx = normalize_index_number(raw_idx)
            prog = Programme.objects.select_related("department").filter(
                Q(code__iexact=raw_prog) | Q(name__iexact=raw_prog) | Q(title__iexact=raw_prog)
            ).first()
            if not prog:
                unmatched.append({"row": idx_num, "index_number": norm_idx, "reason": f"Programme not found: {raw_prog}"})
                continue
            count = _apply_programme_to_student_records(prog, index_numbers=[norm_idx])
            if count == 0:
                unmatched.append({"row": idx_num, "index_number": norm_idx, "reason": "Student not found"})
                continue
            assigned += 1

        record_security_audit(
            action="PROGRAMME_ASSIGNED",
            description=f"Bulk programme CSV upload: {assigned} assigned, {len(unmatched)} unmatched.",
            actor=request.user,
            affected_model="Programme",
            request=request,
        )
        return Response({"assigned": assigned, "unmatched": unmatched}, status=status.HTTP_200_OK)

