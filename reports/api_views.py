from django.db.models import Avg, Count, Sum, Q, F
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.views import APIView
from django.utils.dateparse import parse_date
from accounts.api_permissions import RoleBasedPermission, AcademicReportAccess, FinanceStaffAccess
from drf_spectacular.utils import extend_schema, OpenApiTypes


class ReportAccess(RoleBasedPermission):
    read_roles = ('registrar', 'finance')


class AttendanceReportRowSerializer(serializers.Serializer):
    course = serializers.CharField()
    title = serializers.CharField()
    lecturer = serializers.CharField()
    total_classes = serializers.IntegerField()
    attendance_rate = serializers.FloatField()


class DashboardReportAPIView(APIView):
    permission_classes = [ReportAccess]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from academics.models import Course, Department
        from finance.models import Currency, Invoice, Payment, PaymentRefund
        from staff.models import StaffProfile
        from students.models import Student

        gross_by_currency = {
            row['currency__code']: row['total'] or 0
            for row in Payment.objects.filter(status__in=['completed', 'refunded'])
            .values('currency__code').annotate(total=Sum('amount'))
        }
        refunds_by_currency = {
            row['payment__currency__code']: row['total'] or 0
            for row in PaymentRefund.objects.filter(status=PaymentRefund.Status.APPROVED)
            .values('payment__currency__code').annotate(total=Sum('amount'))
        }
        revenue_by_currency = [
            {
                'currency': code or 'unknown',
                'total': float(amount - refunds_by_currency.get(code, 0)),
            }
            for code, amount in gross_by_currency.items()
        ]
        default_currency = Currency.get_default()
        default_code = default_currency.code if default_currency else None
        total_revenue = gross_by_currency.get(default_code, 0) - refunds_by_currency.get(default_code, 0)
        return Response({
            'total_students': Student.objects.count(),
            'active_students': Student.objects.filter(status='active').count(),
            'total_courses': Course.objects.filter(is_active=True).count(),
            'total_departments': Department.objects.filter(is_active=True).count(),
            'total_staff': StaffProfile.objects.filter(is_active=True).count(),
            'total_revenue': float(total_revenue),
            'revenue_by_currency': revenue_by_currency,
            'pending_balance': float(
                Invoice.objects.filter(status__in=['pending', 'partial', 'overdue'])
                .aggregate(total=Sum('balance'))['total'] or 0
            ),
        })


class AcademicReportAPIView(APIView):
    permission_classes = [AcademicReportAccess]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from academics.models import StudentResult

        results = StudentResult.objects.filter(is_published=True)
        semester_id = request.query_params.get('semester')
        if semester_id:
            results = results.filter(course_allocation__semester_id=semester_id)
        total = results.count()
        passed = results.filter(grade_point__gte=1).count()
        student_gpas = list(
            results.values('student_id').annotate(
                points=Sum(F('grade_point') * F('course_allocation__course__credit_units')),
                credits=Sum('course_allocation__course__credit_units'),
            )
        )
        valid_gpas = [row['points'] / row['credits'] for row in student_gpas if row['credits']]
        average_student_gpa = sum(valid_gpas) / len(valid_gpas) if valid_gpas else 0
        return Response({
            'average_student_gpa': round(average_student_gpa, 2),
            'pass_count': passed,
            'fail_count': results.filter(grade_point__lt=1).count(),
            'total_results': total,
            'pass_rate': round(passed * 100 / total, 1) if total else 0,
            'grade_distribution': list(results.values('grade').annotate(count=Count('id')).order_by('grade')),
        })


class FinancialReportAPIView(APIView):
    permission_classes = [FinanceStaffAccess]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from finance.models import Currency, Invoice, Payment, PaymentRefund
        from django.db.models.functions import TruncMonth

        invoices = Invoice.objects.all()
        payments = Payment.objects.filter(status__in=['completed', 'refunded'])
        refunds = PaymentRefund.objects.filter(status=PaymentRefund.Status.APPROVED)
        session_id = request.query_params.get('session')
        if session_id:
            invoices = invoices.filter(session_id=session_id)
            payments = payments.filter(invoice__session_id=session_id)
            refunds = refunds.filter(payment__invoice__session_id=session_id)
        billed = invoices.aggregate(total=Sum('total_amount'))['total'] or 0
        gross_by_currency = {
            row['currency__code']: row['total'] or 0
            for row in payments.values('currency__code').annotate(total=Sum('amount'))
        }
        refunds_by_currency = {
            row['payment__currency__code']: row['total'] or 0
            for row in refunds.values('payment__currency__code').annotate(total=Sum('amount'))
        }
        collected_by_currency = [
            {
                'currency': code or 'unknown',
                'total': float(amount - refunds_by_currency.get(code, 0)),
            }
            for code, amount in gross_by_currency.items()
        ]
        default_currency = Currency.get_default()
        default_code = default_currency.code if default_currency else None
        collected = gross_by_currency.get(default_code, 0) - refunds_by_currency.get(default_code, 0)
        monthly_gross = payments.filter(currency=default_currency).annotate(
            month=TruncMonth('payment_date')
        ).values('month').annotate(total=Sum('amount'))
        monthly_refunds = refunds.filter(
            payment__currency=default_currency,
            reviewed_at__isnull=False,
        ).annotate(month=TruncMonth('reviewed_at')).values('month').annotate(total=Sum('amount'))
        gross_by_month = {row['month']: row['total'] or 0 for row in monthly_gross}
        refunded_by_month = {row['month']: row['total'] or 0 for row in monthly_refunds}
        monthly = [
            {
                'month': month.strftime('%Y-%m'),
                'total': float(gross_by_month.get(month, 0) - refunded_by_month.get(month, 0)),
            }
            for month in sorted(set(gross_by_month) | set(refunded_by_month))
        ]
        return Response({
            'total_billed': float(billed),
            'total_collected': float(collected),
            'total_collected_by_currency': collected_by_currency,
            'currency': default_code or 'unknown',
            'total_outstanding': float(
                invoices.filter(status__in=['pending', 'partial', 'overdue'])
                .aggregate(total=Sum('balance'))['total'] or 0
            ),
            'collection_rate': round(float(collected) * 100 / float(billed), 1) if billed else 0,
            'monthly_collection': monthly,
        })


class AttendanceReportAPIView(APIView):
    permission_classes = [AcademicReportAccess]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        from academics.models import CourseAllocation

        start_date = request.query_params.get('date_from')
        end_date = request.query_params.get('date_to')
        start_date = parse_date(start_date) if start_date else None
        end_date = parse_date(end_date) if end_date else None
        if request.query_params.get('date_from') and not start_date:
            return Response({'detail': 'date_from must use YYYY-MM-DD.'}, status=400)
        if request.query_params.get('date_to') and not end_date:
            return Response({'detail': 'date_to must use YYYY-MM-DD.'}, status=400)
        if start_date and end_date and end_date < start_date:
            return Response({'detail': 'date_to must not be earlier than date_from.'}, status=400)

        attendance_filter = Q()
        if start_date:
            attendance_filter &= Q(attendances__date__gte=start_date)
        if end_date:
            attendance_filter &= Q(attendances__date__lte=end_date)
        allocations = CourseAllocation.objects.filter(
            semester__is_current=True
        ).select_related('course', 'lecturer').annotate(
            total=Count('attendances', filter=attendance_filter),
            present=Count(
                'attendances',
                filter=attendance_filter & Q(attendances__is_present=True),
            ),
        )
        data = []
        for allocation in allocations:
            data.append({
                'course': allocation.course.code,
                'title': allocation.course.title,
                'lecturer': str(allocation.lecturer),
                'total_classes': allocation.total,
                'attendance_rate': round(allocation.present * 100 / allocation.total, 1) if allocation.total else 0,
            })
        paginator = LimitOffsetPagination()
        paginator.default_limit = 100
        paginator.max_limit = 500
        return paginator.get_paginated_response(paginator.paginate_queryset(data, request))
