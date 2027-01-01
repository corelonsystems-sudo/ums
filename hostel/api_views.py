from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from accounts.api_permissions import RoleBasedPermission
from .models import Hostel, Room, RoomAllocation, MaintenanceRequest
from .serializers import (
    HostelSerializer, RoomSerializer, RoomAllocationSerializer, MaintenanceRequestSerializer,
)


class HostelManagementAccess(RoleBasedPermission):
    write_roles = ('hostel_manager',)


class HostelStudentAccess(RoleBasedPermission):
    read_roles = ('hostel_manager', 'student')
    write_roles = ('hostel_manager',)


class HostelViewSet(viewsets.ModelViewSet):
    queryset = Hostel.objects.all()
    serializer_class = HostelSerializer
    permission_classes = [HostelManagementAccess]
    filterset_fields = ['hostel_type', 'is_active']
    search_fields = ['name', 'code']


class RoomViewSet(viewsets.ModelViewSet):
    queryset = Room.objects.select_related('hostel').all()
    serializer_class = RoomSerializer
    permission_classes = [HostelManagementAccess]
    filterset_fields = ['hostel', 'room_type', 'is_available', 'condition']
    search_fields = ['room_number', 'hostel__name']


class RoomAllocationViewSet(viewsets.ModelViewSet):
    queryset = RoomAllocation.objects.none()
    serializer_class = RoomAllocationSerializer
    http_method_names = ['get', 'post', 'head', 'options']
    permission_classes = [HostelStudentAccess]
    filterset_fields = ['session', 'is_active']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return RoomAllocation.objects.none()
        queryset = RoomAllocation.objects.select_related('student__user', 'room__hostel', 'session')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'hostel_manager'):
            return queryset.all()
        return queryset.filter(student__user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(allocated_by=self.request.user)

    @action(detail=True, methods=['post'])
    def deallocate(self, request, pk=None):
        allocation = self.get_object()
        if allocation.is_active:
            allocation.deallocate()
        return Response({'is_active': allocation.is_active})


class MaintenanceRequestViewSet(viewsets.ModelViewSet):
    queryset = MaintenanceRequest.objects.none()
    serializer_class = MaintenanceRequestSerializer
    permission_classes = [HostelStudentAccess]
    filterset_fields = ['priority', 'status', 'room']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return MaintenanceRequest.objects.none()
        queryset = MaintenanceRequest.objects.select_related('room__hostel', 'reported_by')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'hostel_manager'):
            return queryset.all()
        return queryset.filter(reported_by=self.request.user)

    def perform_create(self, serializer):
        serializer.save(reported_by=self.request.user)

    @action(detail=True, methods=['post'], url_path='set-status')
    def set_status(self, request, pk=None):
        maintenance = self.get_object()
        status_value = request.data.get('status')
        valid_statuses = {value for value, _ in MaintenanceRequest.Status.choices}
        if status_value not in valid_statuses:
            return Response({'status': ['Choose a valid maintenance status.']}, status=400)
        maintenance.status = status_value
        maintenance.resolved_date = (
            timezone.now() if status_value == MaintenanceRequest.Status.COMPLETED else None
        )
        maintenance.save(update_fields=['status', 'resolved_date'])
        return Response({'status': maintenance.status})
