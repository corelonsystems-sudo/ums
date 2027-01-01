from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from accounts.api_permissions import StudentRecordAccess
from .models import Student, AcademicYearEnrollment, Enrollment
from .serializers import StudentSerializer, AcademicYearEnrollmentSerializer, EnrollmentSerializer


class StudentViewSet(viewsets.ModelViewSet):
    queryset = Student.objects.none()
    serializer_class = StudentSerializer
    permission_classes = [StudentRecordAccess]
    filterset_fields = ['status', 'current_year', 'current_semester_number', 'programme']
    search_fields = ['student_id', 'user__first_name', 'user__last_name']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Student.objects.none()
        queryset = Student.objects.select_related('user', 'programme')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar', 'finance'):
            return queryset.all()
        return queryset.filter(user=self.request.user)

    @action(detail=True, methods=['get'], url_path='graduation-eligibility')
    def graduation_eligibility(self, request, pk=None):
        student = self.get_object()
        return Response(student.check_graduation_eligibility())

    @action(detail=True, methods=['get'])
    def transcript(self, request, pk=None):
        student = self.get_object()
        from academics.models import StudentResult
        results = StudentResult.objects.filter(
            student=student, is_published=True
        ).select_related('course_allocation__course', 'course_allocation__semester')
        data = {
            'student': StudentSerializer(student).data,
            'cgpa': student.calculate_cgpa(),
            'results': [
                {
                    'course': r.course_allocation.course.code,
                    'title': r.course_allocation.course.title,
                    'credits': r.course_allocation.course.credit_units,
                    'grade': r.grade,
                    'grade_point': float(r.grade_point),
                    'semester': str(r.course_allocation.semester),
                }
                for r in results
            ]
        }
        return Response(data)


class AcademicYearEnrollmentViewSet(viewsets.ModelViewSet):
    queryset = AcademicYearEnrollment.objects.none()
    serializer_class = AcademicYearEnrollmentSerializer
    permission_classes = [StudentRecordAccess]
    filterset_fields = ['student', 'academic_session', 'year_of_study', 'semester_number', 'status']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return AcademicYearEnrollment.objects.none()
        queryset = AcademicYearEnrollment.objects.select_related('student', 'academic_session')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset.all()
        return queryset.filter(student__user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(enrolled_by=self.request.user)


class EnrollmentViewSet(viewsets.ModelViewSet):
    queryset = Enrollment.objects.none()
    serializer_class = EnrollmentSerializer
    permission_classes = [StudentRecordAccess]
    filterset_fields = ['student', 'semester', 'is_active']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Enrollment.objects.none()
        queryset = Enrollment.objects.select_related('student', 'course', 'semester')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset.all()
        return queryset.filter(student__user=self.request.user)
