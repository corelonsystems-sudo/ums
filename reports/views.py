from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Sum, Avg, Q, F
from django.http import HttpResponse
from accounts.decorators import role_required


@login_required
@role_required(['admin', 'registrar', 'finance'])
def reports_dashboard(request):
    from students.models import Student
    from academics.models import Course, Department
    from finance.models import Currency, Payment, Invoice
    from staff.models import StaffProfile

    context = {
        'total_students': Student.objects.count(),
        'active_students': Student.objects.filter(status='active').count(),
        'total_courses': Course.objects.filter(is_active=True).count(),
        'total_departments': Department.objects.filter(is_active=True).count(),
        'total_staff': StaffProfile.objects.filter(is_active=True).count(),
        'total_revenue': Payment.objects.filter(
            status='completed',
            currency=Currency.get_default(),
        ).aggregate(total=Sum('amount'))['total'] or 0,
        'pending_payments': Invoice.objects.filter(
            status__in=['pending', 'partial']).aggregate(
            total=Sum('balance'))['total'] or 0,
    }

    # Student distribution by year and semester
    level_distribution = Student.objects.filter(status='active').values(
        'current_year', 'current_semester_number').annotate(count=Count('id')).order_by('current_year', 'current_semester_number')
    context['level_distribution'] = list(level_distribution)

    # Department-wise student count
    dept_students = Student.objects.filter(status='active').values(
        'programme__department__name').annotate(count=Count('id'))
    context['dept_students'] = list(dept_students)

    return render(request, 'reports/dashboard.html', context)


@login_required
@role_required(['admin', 'finance'])
def financial_report(request):
    from finance.models import Currency, Payment, PaymentRefund, Invoice
    from academics.models import AcademicSession

    session_id = request.GET.get('session')
    sessions = AcademicSession.objects.all()

    payments = Payment.objects.filter(status__in=['completed', 'refunded'])
    refunds = PaymentRefund.objects.filter(status=PaymentRefund.Status.APPROVED)
    invoices = Invoice.objects.all()

    if session_id:
        invoices = invoices.filter(session_id=session_id)
        payments = payments.filter(invoice__session_id=session_id)
        refunds = refunds.filter(payment__invoice__session_id=session_id)

    total_billed = invoices.aggregate(total=Sum('total_amount'))['total'] or 0
    gross_by_currency = {
        row['currency__code']: row['total'] or 0
        for row in payments.values('currency__code').annotate(total=Sum('amount'))
    }
    refunded_by_currency = {
        row['payment__currency__code']: row['total'] or 0
        for row in refunds.values('payment__currency__code').annotate(total=Sum('amount'))
    }
    collection_by_currency = [
        {
            'currency': currency or 'unknown',
            'total': amount - refunded_by_currency.get(currency, 0),
        }
        for currency, amount in gross_by_currency.items()
    ]
    default_currency = Currency.get_default()
    currency_code = default_currency.code if default_currency else None
    total_collected = gross_by_currency.get(currency_code, 0) - refunded_by_currency.get(currency_code, 0)
    total_outstanding = invoices.filter(
        status__in=['pending', 'partial', 'overdue']
    ).aggregate(total=Sum('balance'))['total'] or 0

    # Monthly collection trend
    from django.db.models.functions import TruncMonth
    monthly_gross = payments.filter(currency=default_currency).annotate(
        month=TruncMonth('payment_date')
    ).values('month').annotate(total=Sum('amount'))
    monthly_refunds = refunds.filter(
        payment__currency=default_currency,
        reviewed_at__isnull=False,
    ).annotate(month=TruncMonth('reviewed_at')).values('month').annotate(total=Sum('amount'))
    gross_by_month = {row['month']: row['total'] or 0 for row in monthly_gross}
    refunds_by_month = {row['month']: row['total'] or 0 for row in monthly_refunds}
    monthly_collection = [
        {
            'month': month.strftime('%Y-%m'),
            'total': gross_by_month.get(month, 0) - refunds_by_month.get(month, 0),
        }
        for month in sorted(set(gross_by_month) | set(refunds_by_month))
    ]

    return render(request, 'reports/financial.html', {
        'sessions': sessions,
        'total_billed': total_billed,
        'total_collected': total_collected,
        'collection_by_currency': collection_by_currency,
        'currency_code': currency_code or 'default currency',
        'total_outstanding': total_outstanding,
        'collection_rate': round((total_collected / total_billed * 100), 1) if total_billed > 0 else 0,
        'monthly_collection': monthly_collection,
    })


@login_required
@role_required(['admin', 'registrar'])
def academic_report(request):
    from academics.models import StudentResult, StudySemester
    from students.models import Student

    semester_id = request.GET.get('semester')
    semesters = StudySemester.objects.all()

    results = StudentResult.objects.filter(is_published=True)
    if semester_id:
        results = results.filter(course_allocation__semester_id=semester_id)

    student_gpas = list(
        results.values('student_id').annotate(
            points=Sum(F('grade_point') * F('course_allocation__course__credit_units')),
            credits=Sum('course_allocation__course__credit_units'),
        )
    )
    valid_gpas = [
        row['points'] / row['credits']
        for row in student_gpas
        if row['credits']
    ]
    avg_gpa = sum(valid_gpas) / len(valid_gpas) if valid_gpas else 0
    pass_count = results.filter(grade_point__gte=1.0).count()
    fail_count = results.filter(grade_point__lt=1.0).count()
    total_results = results.count()

    grade_distribution = results.values('grade').annotate(count=Count('id')).order_by('grade')

    return render(request, 'reports/academic.html', {
        'semesters': semesters,
        'avg_gpa': round(avg_gpa, 2),
        'pass_count': pass_count,
        'fail_count': fail_count,
        'total_results': total_results,
        'pass_rate': round((pass_count / total_results * 100), 1) if total_results > 0 else 0,
        'grade_distribution': list(grade_distribution),
    })


@login_required
@role_required(['admin', 'registrar'])
def attendance_report(request):
    from academics.models import Attendance, CourseAllocation

    allocations = CourseAllocation.objects.filter(
        semester__is_current=True
    ).select_related('course', 'lecturer').annotate(
        total=Count('attendances'),
        present=Count('attendances', filter=Q(attendances__is_present=True)),
    )

    attendance_stats = []
    for alloc in allocations:
        total = alloc.total
        present = alloc.present
        rate = round((present / total * 100), 1) if total > 0 else 0
        attendance_stats.append({
            'course': alloc.course.code,
            'title': alloc.course.title,
            'lecturer': str(alloc.lecturer),
            'total_classes': total,
            'avg_attendance': rate,
        })

    return render(request, 'reports/attendance.html', {
        'attendance_stats': attendance_stats,
    })


@login_required
@role_required(['admin'])
def export_students_excel(request):
    """Export student data as CSV (opens in Excel, no extra dependencies)."""
    import csv
    from students.models import Student

    students = Student.objects.select_related('user', 'programme').order_by('pk')
    status = request.GET.get('status')
    programme_id = request.GET.get('programme')
    if status in dict(Student.Status.choices):
        students = students.filter(status=status)
    if programme_id and programme_id.isdigit():
        students = students.filter(programme_id=programme_id)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename=students_report.csv'
    response.write('﻿')
    writer = csv.writer(response)
    writer.writerow(['Student ID', 'Name', 'Programme', 'Level', 'Status', 'Email', 'Phone'])
    for student in students.iterator(chunk_size=1000):
        writer.writerow([
            student.student_id,
            student.full_name,
            str(student.programme) if student.programme else '',
            student.level_display,
            student.get_status_display(),
            student.user.email,
            student.user.phone_number,
        ])
    return response

