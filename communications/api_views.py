from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from django.db.models import Q
from accounts.api_permissions import AnnouncementAccess, AdminOnly
from .models import Announcement, Message, Notification, SMSLog
from .serializers import AnnouncementSerializer, MessageSerializer, NotificationSerializer, SMSLogSerializer


class AnnouncementViewSet(viewsets.ModelViewSet):
    queryset = Announcement.objects.none()
    serializer_class = AnnouncementSerializer
    permission_classes = [AnnouncementAccess]
    filterset_fields = ['target_audience', 'priority', 'is_published']
    search_fields = ['title', 'content']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Announcement.objects.none()
        queryset = Announcement.objects.select_related('author', 'target_department')
        if self.request.method in permissions.SAFE_METHODS:
            queryset = queryset.filter(
                is_published=True,
                publish_date__lte=timezone.now(),
            ).filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=timezone.now()))
        if self.request.method not in permissions.SAFE_METHODS and self.request.user.role == 'lecturer':
            return queryset.filter(author=self.request.user)
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'registrar'):
            return queryset.all()
        if self.request.user.role == 'student':
            from students.models import Student
            department_id = Student.objects.filter(user=self.request.user).values_list('programme__department_id', flat=True).first()
            return queryset.filter(
                Q(target_audience__in=['all', 'students']) |
                Q(target_audience='department', target_department_id=department_id)
            )
        if self.request.user.role == 'lecturer':
            from staff.models import StaffProfile
            department_id = StaffProfile.objects.filter(user=self.request.user).values_list('department_id', flat=True).first()
            return queryset.filter(
                Q(target_audience__in=['all', 'staff', 'lecturers']) |
                Q(target_audience='department', target_department_id=department_id)
            )
        return queryset.filter(target_audience__in=['all', 'staff'])

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


class MessageViewSet(viewsets.ModelViewSet):
    serializer_class = MessageSerializer
    http_method_names = ['get', 'post', 'head', 'options']
    filterset_fields = ['is_read']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Message.objects.none()
        user = self.request.user
        return Message.objects.filter(
            recipient=user
        ).select_related('sender', 'recipient')

    def perform_create(self, serializer):
        serializer.save(sender=self.request.user)

    @action(detail=True, methods=['post'], url_path='mark-read')
    def mark_read(self, request, pk=None):
        msg = self.get_object()
        msg.is_read = True
        msg.read_at = timezone.now()
        msg.save()
        return Response({'status': 'read'})


class NotificationViewSet(viewsets.ModelViewSet):
    serializer_class = NotificationSerializer
    filterset_fields = ['is_read', 'notification_type']
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Notification.objects.none()
        return Notification.objects.filter(user=self.request.user)

    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read(self, request):
        self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({'status': 'all marked read'})

    def create(self, request, *args, **kwargs):
        return Response({'detail': 'Notifications cannot be created by API users.'}, status=405)


class SMSLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = SMSLog.objects.all()
    serializer_class = SMSLogSerializer
    filterset_fields = ['status', 'category']
    permission_classes = [AdminOnly]

    @action(detail=True, methods=['post'], url_path='send')
    def send(self, request, pk=None):
        sms_log = self.get_object()
        if sms_log.status != SMSLog.Status.PENDING:
            return Response({'detail': 'Only pending SMS logs can be queued.'}, status=400)
        from .tasks import deliver_sms
        deliver_sms.delay(sms_log.pk)
        return Response({'status': 'queued'}, status=202)
