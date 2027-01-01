from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from accounts.api_permissions import AdminRegistrarWrite, AcademicRecordAccess
from staff.models import StaffProfile
from .models import Department, Course, AcademicSession, StudySemester, AcademicCalendarEvent, ExamType, ExamScore, StudentResult
from .serializers import (
    DepartmentSerializer, CourseSerializer, AcademicSessionSerializer,
    StudySemesterSerializer, AcademicCalendarEventSerializer,
    ExamTypeSerializer, ExamScoreSerializer, StudentResultSerializer
)


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [AdminRegistrarWrite]
    filterset_fields = ['faculty', 'is_active']
    search_fields = ['name', 'code']


class CourseViewSet(viewsets.ModelViewSet):
    queryset = Course.objects.all()
    serializer_class = CourseSerializer
    permission_classes = [AdminRegistrarWrite]
    filterset_fields = ['department', 'level', 'course_type', 'is_active']
    search_fields = ['code', 'title']


class AcademicSessionViewSet(viewsets.ModelViewSet):
    queryset = AcademicSession.objects.all()
    serializer_class = AcademicSessionSerializer
    permission_classes = [AdminRegistrarWrite]

    @action(detail=False, methods=['get'])
    def current(self, request):
        session = AcademicSession.objects.filter(is_current=True).first()
        if session:
            return Response(AcademicSessionSerializer(session).data)
        return Response({'detail': 'No current session set.'}, status=404)


class StudySemesterViewSet(viewsets.ModelViewSet):
    queryset = StudySemester.objects.all()
    serializer_class = StudySemesterSerializer
    permission_classes = [AdminRegistrarWrite]
    filterset_fields = ['number']


class AcademicCalendarEventViewSet(viewsets.ModelViewSet):
    queryset = AcademicCalendarEvent.objects.all()
    serializer_class = AcademicCalendarEventSerializer
    permission_classes = [AdminRegistrarWrite]
    filterset_fields = ['event_type', 'session', 'is_active']


class ExamTypeViewSet(viewsets.ModelViewSet):
    queryset = ExamType.objects.all()
    serializer_class = ExamTypeSerializer
    permission_classes = [AdminRegistrarWrite]
    filterset_fields = ['category', 'is_active']


class ExamScoreViewSet(viewsets.ModelViewSet):
    queryset = ExamScore.objects.none()
    serializer_class = ExamScoreSerializer
    permission_classes = [AcademicRecordAccess]
    filterset_fields = ['student', 'exam_type', 'course_allocation']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return ExamScore.objects.none()
        queryset = ExamScore.objects.select_related('student', 'exam_type', 'course_allocation')
        user = self.request.user
        if user.is_superuser or user.role in ('admin', 'registrar'):
            return queryset.all()
        if user.role == 'lecturer':
            return queryset.filter(course_allocation__lecturer__user=user)
        if user.role == 'department_head':
            return queryset.filter(course_allocation__course__department__head_of_department=user)
        if user.role == 'faculty_dean':
            return queryset.filter(course_allocation__course__department__faculty__dean=user)
        return queryset.none()

    def _validate_score_access(self, student, allocation):
        user = self.request.user
        if user.role == 'lecturer' and allocation.lecturer.user_id != user.id:
            raise PermissionDenied
        from students.models import Enrollment
        if not Enrollment.objects.filter(
            student=student,
            course=allocation.course,
            semester=allocation.semester,
            is_active=True,
        ).exists():
            raise ValidationError({'student': 'Student is not actively enrolled in this course allocation.'})

    def perform_create(self, serializer):
        self._validate_score_access(
            serializer.validated_data['student'],
            serializer.validated_data['course_allocation'],
        )
        serializer.save(recorded_by=self.request.user)

    def perform_update(self, serializer):
        score = serializer.instance
        self._validate_score_access(
            serializer.validated_data.get('student', score.student),
            serializer.validated_data.get('course_allocation', score.course_allocation),
        )
        serializer.save(recorded_by=self.request.user)


class StudentResultViewSet(viewsets.ModelViewSet):
    queryset = StudentResult.objects.none()
    serializer_class = StudentResultSerializer
    permission_classes = [AcademicRecordAccess]
    filterset_fields = ['student', 'approval_status', 'is_published', 'is_resit']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return StudentResult.objects.none()
        queryset = StudentResult.objects.select_related('student', 'course_allocation__course')
        user = self.request.user
        if user.is_superuser or user.role in ('admin', 'registrar'):
            return queryset.all()
        if user.role == 'lecturer':
            return queryset.filter(course_allocation__lecturer__user=user)
        if user.role == 'student':
            return queryset.filter(student__user=user, is_published=True)
        if user.role == 'department_head':
            return queryset.filter(course_allocation__course__department__head_of_department=user)
        if user.role == 'faculty_dean':
            return queryset.filter(course_allocation__course__department__faculty__dean=user)
        return queryset.none()

    def _validate_result_access(self, student, allocation):
        user = self.request.user
        if user.role == 'lecturer' and allocation.lecturer.user_id != user.id:
            raise PermissionDenied
        from students.models import Enrollment
        if not Enrollment.objects.filter(
            student=student,
            course=allocation.course,
            semester=allocation.semester,
            is_active=True,
        ).exists():
            raise ValidationError({'student': 'Student is not actively enrolled in this course allocation.'})

    def perform_create(self, serializer):
        self._validate_result_access(
            serializer.validated_data['student'],
            serializer.validated_data['course_allocation'],
        )
        result = serializer.save(recorded_by=self.request.user)
        result.calculate_grade()

    def perform_update(self, serializer):
        result = serializer.instance
        self._validate_result_access(
            serializer.validated_data.get('student', result.student),
            serializer.validated_data.get('course_allocation', result.course_allocation),
        )
        result = serializer.save(recorded_by=self.request.user)
        result.calculate_grade()

    def get_permissions(self):
        action_roles = {
            'approve_hod': ('department_head',),
            'approve_registrar': ('registrar',),
            'publish': ('registrar',),
            'reject': ('registrar', 'department_head'),
        }
        if self.action in action_roles:
            permission = type(
                'ActionRolePermission',
                (AcademicRecordAccess,),
                {'write_roles': action_roles[self.action]},
            )
            return [permission()]
        return super().get_permissions()

    @action(detail=True, methods=['post'], url_path='submit')
    def submit(self, request, pk=None):
        result = self.get_object()
        if result.approval_status not in (StudentResult.ApprovalStatus.DRAFT, StudentResult.ApprovalStatus.REJECTED):
            return Response({'detail': 'Only draft or rejected results can be submitted.'}, status=400)
        result.approval_status = StudentResult.ApprovalStatus.SUBMITTED
        result.save()
        return Response({'status': 'submitted'})

    @action(detail=True, methods=['post'], url_path='approve-hod')
    def approve_hod(self, request, pk=None):
        result = self.get_object()
        if result.approval_status != StudentResult.ApprovalStatus.SUBMITTED:
            return Response({'detail': 'Only submitted results can be approved by the HOD.'}, status=400)
        result.approval_status = StudentResult.ApprovalStatus.HOD_APPROVED
        result.approved_by_hod = request.user
        result.hod_approved_at = timezone.now()
        result.save()
        return Response({'status': 'hod_approved'})

    @action(detail=True, methods=['post'], url_path='approve-registrar')
    def approve_registrar(self, request, pk=None):
        result = self.get_object()
        if result.approval_status != StudentResult.ApprovalStatus.HOD_APPROVED:
            return Response({'detail': 'HOD approval is required before registrar approval.'}, status=400)
        result.approval_status = StudentResult.ApprovalStatus.REGISTRAR_APPROVED
        result.approved_by_registrar = request.user
        result.registrar_approved_at = timezone.now()
        result.save()
        return Response({'status': 'registrar_approved'})

    @action(detail=True, methods=['post'], url_path='publish')
    def publish(self, request, pk=None):
        result = self.get_object()
        if result.approval_status != StudentResult.ApprovalStatus.REGISTRAR_APPROVED:
            return Response({'detail': 'Registrar approval is required before publishing.'}, status=400)
        result.approval_status = StudentResult.ApprovalStatus.PUBLISHED
        result.is_published = True
        result.published_at = timezone.now()
        result.save()
        return Response({'status': 'published'})

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        result = self.get_object()
        if result.approval_status not in (
            StudentResult.ApprovalStatus.SUBMITTED,
            StudentResult.ApprovalStatus.HOD_APPROVED,
        ):
            return Response({'detail': 'Only submitted or HOD-approved results can be rejected.'}, status=400)
        result.approval_status = StudentResult.ApprovalStatus.REJECTED
        result.rejection_reason = request.data.get('reason', '')
        result.save()
        return Response({'status': 'rejected'})
