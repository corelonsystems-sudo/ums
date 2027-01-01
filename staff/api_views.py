from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from accounts.api_permissions import StaffProfileAccess, FinanceStaffAccess, LeaveRequestAccess, DocumentAccess
from .models import StaffProfile, Payroll, LeaveRequest, Document
from .serializers import StaffProfileSerializer, PayrollSerializer, LeaveRequestSerializer, DocumentSerializer


class StaffProfileViewSet(viewsets.ModelViewSet):
    queryset = StaffProfile.objects.none()
    serializer_class = StaffProfileSerializer
    permission_classes = [StaffProfileAccess]
    filterset_fields = ['staff_type', 'department', 'is_active']
    search_fields = ['staff_id', 'user__first_name', 'user__last_name']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return StaffProfile.objects.none()
        queryset = StaffProfile.objects.select_related('user', 'department')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset.all()
        return queryset.filter(user=self.request.user)


class PayrollViewSet(viewsets.ModelViewSet):
    queryset = Payroll.objects.select_related('staff__user').all()
    serializer_class = PayrollSerializer
    permission_classes = [FinanceStaffAccess]
    filterset_fields = ['staff', 'status']

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        payroll = self.get_object()
        if payroll.status != Payroll.Status.DRAFT:
            return Response({'error': 'Only draft payrolls can be approved.'}, status=400)
        payroll.status = Payroll.Status.APPROVED
        payroll.approved_by = request.user
        payroll.save()
        return Response({'status': 'approved'})

    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        payroll = self.get_object()
        if payroll.status != Payroll.Status.APPROVED:
            return Response({'error': 'Only approved payrolls can be marked as paid.'}, status=400)
        payroll.status = Payroll.Status.PAID
        payroll.payment_date = timezone.now().date()
        payroll.save()
        return Response({'status': 'paid'})


class LeaveRequestViewSet(viewsets.ModelViewSet):
    queryset = LeaveRequest.objects.none()
    serializer_class = LeaveRequestSerializer
    permission_classes = [LeaveRequestAccess]
    filterset_fields = ['staff', 'status', 'leave_type']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return LeaveRequest.objects.none()
        queryset = LeaveRequest.objects.select_related('staff__user', 'leave_type')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset.all()
        return queryset.filter(staff__user=self.request.user)

    def perform_create(self, serializer):
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            serializer.save()
            return
        serializer.save(staff=StaffProfile.objects.get(user=self.request.user))

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        leave = self.get_object()
        if leave.status != LeaveRequest.Status.PENDING:
            return Response({'error': 'Only pending leave requests can be approved.'}, status=400)
        leave.status = LeaveRequest.Status.APPROVED
        leave.reviewed_by = request.user
        leave.review_remarks = request.data.get('remarks', '')
        leave.reviewed_at = timezone.now()
        leave.save()
        return Response({'status': 'approved'})

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        leave = self.get_object()
        if leave.status != LeaveRequest.Status.PENDING:
            return Response({'error': 'Only pending leave requests can be rejected.'}, status=400)
        leave.status = LeaveRequest.Status.REJECTED
        leave.reviewed_by = request.user
        leave.review_remarks = request.data.get('remarks', '')
        leave.reviewed_at = timezone.now()
        leave.save()
        return Response({'status': 'rejected'})


class DocumentViewSet(viewsets.ModelViewSet):
    queryset = Document.objects.none()
    serializer_class = DocumentSerializer
    permission_classes = [DocumentAccess]
    filterset_fields = ['document_type', 'owner_type', 'is_verified']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Document.objects.none()
        queryset = Document.objects.all()
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset
        return queryset.filter(staff__user=self.request.user) | queryset.filter(student__user=self.request.user)
