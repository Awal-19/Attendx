from django.db.models import Q
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.permissions import IsAdminUserRole
from accounts.security_service import record_security_audit
from .models import College, SchoolFaculty, ProgrammeCourse
from .serializers import CollegeSerializer, SchoolFacultySerializer, ProgrammeCourseSerializer


class CollegeListCreateView(generics.ListCreateAPIView):
    serializer_class = CollegeSerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.AllowAny()]
        return [IsAdminUserRole()]

    def get_queryset(self):
        qs = College.objects.all()
        user = self.request.user
        include_inactive = (
            self.request.query_params.get("include_inactive", "").lower() in ("true", "1")
            and getattr(user, "is_authenticated", False)
            and getattr(user, "role", "") in ("ADMIN", "DEPT_ADMIN")
        )
        if not include_inactive:
            qs = qs.filter(is_active=True)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
        return qs

    def perform_create(self, serializer):
        obj = serializer.save()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Created college {obj.name}.",
            actor=self.request.user,
            affected_model="College",
            affected_id=obj.id,
            request=self.request,
        )


class CollegeDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = College.objects.all()
    serializer_class = CollegeSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.AllowAny()]
        return [IsAdminUserRole()]

    def perform_update(self, serializer):
        obj = serializer.save()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Updated college {obj.name} (active={obj.is_active}).",
            actor=self.request.user,
            affected_model="College",
            affected_id=obj.id,
            request=self.request,
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.schools_faculties.exists() or instance.departments.exists():
            return Response(
                {
                    "error": (
                        f"Cannot delete college '{instance.name}' because it has linked "
                        "schools/faculties or departments. Deactivate it instead."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        cid = instance.id
        cname = instance.name
        instance.delete()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Deleted college {cname}.",
            actor=request.user,
            affected_model="College",
            affected_id=cid,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolFacultyListCreateView(generics.ListCreateAPIView):
    serializer_class = SchoolFacultySerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.AllowAny()]
        return [IsAdminUserRole()]

    def get_queryset(self):
        qs = SchoolFaculty.objects.select_related("college").all()
        user = self.request.user
        include_inactive = (
            self.request.query_params.get("include_inactive", "").lower() in ("true", "1")
            and getattr(user, "is_authenticated", False)
            and getattr(user, "role", "") in ("ADMIN", "DEPT_ADMIN")
        )
        if not include_inactive:
            qs = qs.filter(is_active=True)
        college_id = (self.request.query_params.get("college") or "").strip()
        if college_id:
            qs = qs.filter(college_id=college_id)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(code__icontains=search))
        return qs

    def perform_create(self, serializer):
        obj = serializer.save()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Created school/faculty {obj.name}.",
            actor=self.request.user,
            affected_model="SchoolFaculty",
            affected_id=obj.id,
            request=self.request,
        )


class SchoolFacultyDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = SchoolFaculty.objects.select_related("college").all()
    serializer_class = SchoolFacultySerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.AllowAny()]
        return [IsAdminUserRole()]

    def perform_update(self, serializer):
        obj = serializer.save()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Updated school/faculty {obj.name} (active={obj.is_active}).",
            actor=self.request.user,
            affected_model="SchoolFaculty",
            affected_id=obj.id,
            request=self.request,
        )

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.departments.exists():
            return Response(
                {
                    "error": (
                        f"Cannot delete '{instance.name}' because it has linked departments. "
                        "Deactivate it instead."
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )
        sid = instance.id
        sname = instance.name
        instance.delete()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Deleted school/faculty {sname}.",
            actor=request.user,
            affected_model="SchoolFaculty",
            affected_id=sid,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProgrammeCourseListCreateView(generics.ListCreateAPIView):
    serializer_class = ProgrammeCourseSerializer
    pagination_class = None

    def get_permissions(self):
        if self.request.method == "GET":
            return [permissions.IsAuthenticated()]
        return [IsAdminUserRole()]

    def get_queryset(self):
        qs = ProgrammeCourse.objects.select_related("programme", "course").all()
        programme_id = (self.request.query_params.get("programme") or "").strip()
        if programme_id:
            qs = qs.filter(programme_id=programme_id)
        level = (self.request.query_params.get("level") or "").strip()
        if level:
            qs = qs.filter(level=level)
        return qs

    def perform_create(self, serializer):
        obj = serializer.save()
        record_security_audit(
            action="ACADEMIC_STRUCTURE_MODIFIED",
            description=f"Linked {obj.course.course_code} to {obj.programme.name} (L{obj.level} S{obj.semester}).",
            actor=self.request.user,
            affected_model="ProgrammeCourse",
            affected_id=obj.id,
            request=self.request,
        )


class ProgrammeCourseDetailView(generics.RetrieveDestroyAPIView):
    queryset = ProgrammeCourse.objects.all()
    serializer_class = ProgrammeCourseSerializer
    permission_classes = [IsAdminUserRole]

