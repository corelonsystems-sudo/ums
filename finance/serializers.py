from rest_framework import serializers
from .models import Invoice, Payment, PaymentRefund, FeeStructure


class InvoiceSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.full_name', read_only=True)

    class Meta:
        model = Invoice
        fields = ['id', 'invoice_number', 'student', 'student_name', 'session',
                  'total_amount', 'amount_paid', 'balance', 'status', 'due_date']
        read_only_fields = ['invoice_number', 'student_name', 'amount_paid', 'balance', 'status']


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'receipt_number', 'invoice', 'student', 'amount',
                  'payment_method', 'reference_number', 'status', 'payment_date']
        read_only_fields = ['id', 'receipt_number', 'student', 'status', 'payment_date']


class PaymentRefundSerializer(serializers.ModelSerializer):
    idempotency_key = serializers.UUIDField(required=False, allow_null=True)

    class Meta:
        model = PaymentRefund
        fields = ['id', 'payment', 'amount', 'reason', 'idempotency_key', 'status',
                  'requested_by', 'reviewed_by', 'created_at', 'reviewed_at']
        read_only_fields = ['status', 'requested_by', 'reviewed_by', 'created_at', 'reviewed_at']
