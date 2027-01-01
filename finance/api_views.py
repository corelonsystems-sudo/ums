from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from .models import Invoice, Payment, PaymentRefund
from .serializers import InvoiceSerializer, PaymentSerializer, PaymentRefundSerializer
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db.models import Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from datetime import timedelta
from django.db import transaction
from accounts.api_permissions import FinanceRecordAccess, FinanceStaffAccess
from drf_spectacular.utils import extend_schema, OpenApiTypes


class InvoiceViewSet(viewsets.ModelViewSet):
    queryset = Invoice.objects.none()
    serializer_class = InvoiceSerializer
    permission_classes = [FinanceRecordAccess]
    filterset_fields = ['student', 'status', 'session']
    search_fields = ['invoice_number', 'student__student_id']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Invoice.objects.none()
        queryset = Invoice.objects.select_related('student', 'session')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'finance'):
            return queryset.all()
        return queryset.filter(student__user=self.request.user)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Payment.objects.none()
    serializer_class = PaymentSerializer
    permission_classes = [FinanceRecordAccess]
    filterset_fields = ['student', 'status', 'payment_method']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Payment.objects.none()
        queryset = Payment.objects.select_related('student', 'invoice')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'finance'):
            return queryset.all()
        return queryset.filter(student__user=self.request.user)


class PaymentRefundViewSet(viewsets.ModelViewSet):
    queryset = PaymentRefund.objects.none()
    serializer_class = PaymentRefundSerializer
    permission_classes = [FinanceRecordAccess]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return PaymentRefund.objects.none()
        queryset = PaymentRefund.objects.select_related('payment', 'requested_by', 'reviewed_by')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'finance'):
            return queryset
        return queryset.filter(payment__student__user=self.request.user)

    @transaction.atomic
    def perform_create(self, serializer):
        payment = Payment.objects.select_for_update().get(pk=serializer.validated_data['payment'].pk)
        key = serializer.validated_data.get('idempotency_key')
        existing = PaymentRefund.objects.filter(idempotency_key=key).first() if key else None
        if existing:
            if existing.payment_id != payment.pk:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({'idempotency_key': 'This key is already in use.'})
            self.existing_refund = existing
            serializer.instance = existing
            return
        if payment.status not in (Payment.Status.COMPLETED, Payment.Status.REFUNDED):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'payment': 'Only completed payments can be refunded.'})
        serializer.save(payment=payment, requested_by=self.request.user)

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        existing = getattr(self, 'existing_refund', None)
        if existing:
            return Response(self.get_serializer(existing).data, status=status.HTTP_200_OK)
        return response

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def approve(self, request, pk=None):
        refund = PaymentRefund.objects.select_for_update().get(pk=self.get_object().pk)
        if refund.status != PaymentRefund.Status.PENDING:
            return Response({'detail': 'Only pending refunds can be approved.'}, status=400)
        Payment.objects.select_for_update().get(pk=refund.payment_id)
        refund.status = PaymentRefund.Status.APPROVED
        refund.reviewed_by = request.user
        refund.reviewed_at = timezone.now()
        refund.save()
        return Response(self.get_serializer(refund).data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def reject(self, request, pk=None):
        refund = PaymentRefund.objects.select_for_update().get(pk=self.get_object().pk)
        if refund.status != PaymentRefund.Status.PENDING:
            return Response({'detail': 'Only pending refunds can be rejected.'}, status=400)
        refund.status = PaymentRefund.Status.REJECTED
        refund.reviewed_by = request.user
        refund.reviewed_at = timezone.now()
        refund.save()
        return Response(self.get_serializer(refund).data)


class FinanceStatsView(APIView):
    """Return monthly aggregates for payments and invoices for the last 12 months."""
    permission_classes = [FinanceStaffAccess]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, format=None):
        now = timezone.now()
        start = (now - timedelta(days=365)).replace(day=1)

        pay_qs = (
            Payment.objects.filter(status='completed', payment_date__gte=start)
            .annotate(month=TruncMonth('payment_date'))
            .values('month')
            .annotate(total=Sum('amount'))
            .order_by('month')
        )

        inv_qs = (
            Invoice.objects.filter(issued_date__gte=start)
            .annotate(month=TruncMonth('issued_date'))
            .values('month')
            .annotate(total=Sum('total_amount'))
            .order_by('month')
        )

        # normalize to YYYY-MM keys
        pay_map = {item['month'].strftime('%Y-%m'): float(item['total'] or 0) for item in pay_qs}
        inv_map = {item['month'].strftime('%Y-%m'): float(item['total'] or 0) for item in inv_qs}

        labels = []
        payments = []
        invoices = []

        cur = start
        while cur <= now:
            key = cur.strftime('%Y-%m')
            labels.append(cur.strftime('%b %Y'))
            payments.append(round(pay_map.get(key, 0.0), 2))
            invoices.append(round(inv_map.get(key, 0.0), 2))
            # increment month
            if cur.month == 12:
                cur = cur.replace(year=cur.year + 1, month=1)
            else:
                cur = cur.replace(month=cur.month + 1)

        return Response({'labels': labels, 'payments': payments, 'invoices': invoices})
