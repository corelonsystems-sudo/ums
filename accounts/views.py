from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from accounts.decorators import role_required
from django.contrib import messages
from django.db.models import Count, Sum, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.apps import apps
from django.http import JsonResponse, FileResponse
from django.views.decorators.http import require_http_methods
from django.core import serializers as dj_serializers
from django.core.paginator import Paginator
from datetime import timedelta, datetime
import json
import os
from .forms import CustomLoginForm, UserRegistrationForm, UserProfileForm
from .models import User
from .decorators import role_required


def login_view(request):
    return redirect('two_factor:login')


@login_required
def logout_view(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('accounts:login')


@login_required
def dashboard_view(request):
    user = request.user
    context = {'user': user}

    # Always include a lightweight finance summary so the homepage can show overview data
    try:
        from finance.models import Payment, Invoice
        finance_summary = {
            'total_revenue': Payment.objects.filter(status='completed').aggregate(total=Sum('amount'))['total'] or 0,
            'pending_invoices': Invoice.objects.filter(status='pending').count(),
            'overdue_invoices': Invoice.objects.filter(status='overdue').count(),
            'total_outstanding': Invoice.objects.filter(status__in=['pending', 'partial', 'overdue']).aggregate(total=Sum('balance'))['total'] or 0,
        }
        context.update(finance_summary)
    except Exception:
        # silently ignore if finance app not available
        pass

    if user.is_admin or user.is_superuser:
        context.update(_get_admin_dashboard_context())
    elif user.is_student:
        context.update(_get_student_dashboard_context(user))
    elif user.is_lecturer:
        context.update(_get_lecturer_dashboard_context(user))
    elif user.is_finance_staff:
        context.update(_get_finance_dashboard_context())
    elif user.is_registrar:
        context.update(_get_registrar_dashboard_context())
    elif user.is_faculty_dean:
        context.update(_get_faculty_dean_dashboard_context(user))
    elif user.is_department_head:
        context.update(_get_department_head_dashboard_context(user))
    elif user.is_programme_coordinator:
        context.update(_get_programme_coordinator_dashboard_context(user))
    elif user.is_librarian:
        context.update(_get_librarian_dashboard_context())
    elif user.role == 'hostel_manager':
        context.update(_get_hostel_dashboard_context())

    return render(request, 'accounts/dashboard.html', context)


def _get_faculty_dean_dashboard_context(user):
    from students.models import Student
    from academics.models import Faculty, Department, Programme, Course

    faculty = Faculty.objects.filter(dean=user).first()
    if not faculty:
        return {
            'dashboard_type': 'faculty_dean',
            'faculty': None,
            'faculty_departments_count': 0,
            'faculty_programmes_count': 0,
            'faculty_students_count': 0,
            'faculty_courses_count': 0,
            'faculty_url': None,
            'faculty_programmes_list': [],
            'faculty_students_list': [],
            'faculty_courses_list': [],
        }

    departments = Department.objects.filter(faculty=faculty)
    programmes = Programme.objects.filter(department__faculty=faculty).select_related('department')
    faculty_students = Student.objects.filter(programme__department__faculty=faculty).select_related('user', 'programme')
    faculty_courses = Course.objects.filter(department__faculty=faculty).select_related('department')

    return {
        'dashboard_type': 'faculty_dean',
        'faculty': faculty,
        'faculty_departments_count': departments.count(),
        'faculty_programmes_count': programmes.count(),
        'faculty_students_count': faculty_students.count(),
        'faculty_courses_count': faculty_courses.count(),
        'faculty_url': faculty.pk,
        'faculty_programmes_list': programmes[:10],
        'faculty_students_list': faculty_students[:10],
        'faculty_courses_list': faculty_courses[:10],
    }


def _get_department_head_dashboard_context(user):
    from students.models import Student
    from academics.models import Department, Programme, Course

    department = Department.objects.filter(head_of_department=user).first()
    if not department:
        return {
            'dashboard_type': 'department_head',
            'department': None,
            'department_programmes_count': 0,
            'department_students_count': 0,
            'department_courses_count': 0,
            'department_url': None,
            'department_programmes_list': [],
            'department_students_list': [],
            'department_courses_list': [],
        }

    programmes = Programme.objects.filter(department=department).select_related('department')
    department_students = Student.objects.filter(programme__department=department).select_related('user', 'programme')
    department_courses = Course.objects.filter(department=department).select_related('department')

    return {
        'dashboard_type': 'department_head',
        'department': department,
        'department_programmes_count': programmes.count(),
        'department_students_count': department_students.count(),
        'department_courses_count': department_courses.count(),
        'department_url': department.pk,
        'department_programmes_list': programmes[:10],
        'department_students_list': department_students[:10],
        'department_courses_list': department_courses[:10],
    }


def _get_programme_coordinator_dashboard_context(user):
    from students.models import Student
    from academics.models import Programme, Course

    programmes = Programme.objects.filter(coordinator=user).select_related('department__faculty')
    programme_count = programmes.count()
    programme_students = Student.objects.filter(programme__in=programmes).select_related('user', 'programme')
    programme_courses = Course.objects.filter(programme__in=programmes).select_related('programme', 'department')
    primary_programme = programmes.first()

    return {
        'dashboard_type': 'programme_coordinator',
        'coordinator_programmes': programmes,
        'programme_count': programme_count,
        'programme_students_count': programme_students.count(),
        'programme_courses_count': programme_courses.distinct().count(),
        'primary_programme': primary_programme,
        'coordinator_programmes_list': programmes[:10],
        'programme_students_list': programme_students[:10],
        'programme_courses_list': programme_courses.distinct()[:10],
    }


def _get_admin_dashboard_context():
    from students.models import Student, AdmissionApplication, Enrollment, AcademicYearEnrollment
    from academics.models import Course, Department, AcademicSession, Faculty, Programme
    from staff.models import StaffProfile
    from finance.models import Payment, Invoice

    admin_trend_labels = []
    admin_registered_data = []
    admin_application_data = []
    admin_enrollment_data = []
    admin_gender_labels = []
    admin_gender_data = []
    admin_gender_total = 0
    admin_faculty_labels = []
    admin_faculty_data = []
    admin_study_year_labels = []
    admin_study_year_data = []

    try:
        today = timezone.localdate()
        total_students = Student.objects.filter(status='active').count()
        total_courses = Course.objects.filter(is_active=True).count()
        total_departments = Department.objects.count()
        total_staff = StaffProfile.objects.count()
        total_faculties = Faculty.objects.count()
        total_programmes = Programme.objects.count()
        pending_admissions = AdmissionApplication.objects.filter(status='pending').count()
        current_session = AcademicSession.objects.filter(is_current=True).first()
        total_revenue = Payment.objects.filter(status='completed').aggregate(
            total=Sum('amount'))['total'] or 0
        pending_invoices = Invoice.objects.filter(status='pending').count()
        new_students_today = Student.objects.filter(created_at__date=today).count()

        session_names = list(AcademicSession.objects.order_by('name').values_list('name', flat=True))
        admin_trend_labels = session_names[-5:]
        if admin_trend_labels:
            registered_rows = (
                AcademicYearEnrollment.objects.filter(academic_session__name__in=admin_trend_labels)
                .values('academic_session__name')
                .annotate(count=Count('student', distinct=True))
            )
            application_rows = (
                AdmissionApplication.objects.filter(session__name__in=admin_trend_labels)
                .values('session__name')
                .annotate(count=Count('id'))
            )
            enrollment_rows = (
                Enrollment.objects.filter(academic_year_enrollment__academic_session__name__in=admin_trend_labels)
                .values('academic_year_enrollment__academic_session__name')
                .annotate(count=Count('id'))
            )
            registered_map = {row['academic_session__name']: row['count'] for row in registered_rows}
            application_map = {row['session__name']: row['count'] for row in application_rows}
            enrollment_map = {row['academic_year_enrollment__academic_session__name']: row['count'] for row in enrollment_rows}
            for session_name in admin_trend_labels:
                admin_registered_data.append(registered_map.get(session_name, 0))
                admin_application_data.append(application_map.get(session_name, 0))
                admin_enrollment_data.append(enrollment_map.get(session_name, 0))

        gender_counts = {
            row['user__gender']: row['count']
            for row in Student.objects.values('user__gender').annotate(count=Count('id'))
        }
        admin_gender_labels = ['Male', 'Female']
        admin_gender_data = [gender_counts.get('M', 0), gender_counts.get('F', 0)]
        admin_gender_total = sum(admin_gender_data)

        faculty_rows = (
            Student.objects.filter(status=Student.Status.ACTIVE)
            .values('programme__department__faculty__name')
            .annotate(count=Count('id'))
            .order_by('-count')[:5]
        )
        admin_faculty_labels = [row['programme__department__faculty__name'] or 'Unassigned' for row in faculty_rows]
        admin_faculty_data = [row['count'] for row in faculty_rows]

        study_year_rows = (
            Student.objects.filter(status=Student.Status.ACTIVE)
            .values('current_year__name', 'current_year__level')
            .annotate(count=Count('id'))
        )
        ordered_study_year_rows = sorted(
            study_year_rows,
            key=lambda row: (row['current_year__level'] is None, row['current_year__level'] or 0, row['current_year__name'] or '')
        )
        admin_study_year_labels = [row['current_year__name'] or 'Unassigned' for row in ordered_study_year_rows]
        admin_study_year_data = [row['count'] for row in ordered_study_year_rows]
    except Exception:
        total_students = total_courses = total_departments = total_staff = 0
        total_faculties = total_programmes = pending_admissions = pending_invoices = 0
        total_revenue = new_students_today = 0
        current_session = None
    return {
        'dashboard_type': 'admin',
        'total_students': total_students,
        'total_courses': total_courses,
        'total_departments': total_departments,
        'total_staff': total_staff,
        'total_faculties': total_faculties,
        'total_programmes': total_programmes,
        'pending_admissions': pending_admissions,
        'current_session': current_session,
        'total_revenue': total_revenue,
        'pending_invoices': pending_invoices,
        'new_students_today': new_students_today,
        'admin_trend_labels': admin_trend_labels,
        'admin_registered_data': admin_registered_data,
        'admin_application_data': admin_application_data,
        'admin_enrollment_data': admin_enrollment_data,
        'admin_gender_labels': admin_gender_labels,
        'admin_gender_data': admin_gender_data,
        'admin_gender_total': admin_gender_total,
        'admin_faculty_labels': admin_faculty_labels,
        'admin_faculty_data': admin_faculty_data,
        'admin_study_year_labels': admin_study_year_labels,
        'admin_study_year_data': admin_study_year_data,
        'today': timezone.localdate(),
    }


def _get_student_dashboard_context(user):
    try:
        from students.models import Student, Enrollment
        from academics.models import StudentResult
        from finance.models import Invoice
        student = Student.objects.select_related('programme', 'current_year', 'current_semester_number').get(user=user)
        enrollments = Enrollment.objects.filter(student=student, is_active=True).select_related('course', 'semester')
        recent_results = StudentResult.objects.filter(
            student=student, is_published=True
        ).select_related('course_allocation__course').order_by('-id')[:5]
        total_owed = Invoice.objects.filter(student=student).aggregate(
            total=Sum('balance'))['total'] or 0
        cgpa = student.calculate_cgpa()
        return {
            'dashboard_type': 'student',
            'student': student,
            'enrollments': enrollments[:6],
            'enrollment_count': enrollments.count(),
            'recent_results': recent_results,
            'total_owed': total_owed,
            'cgpa': cgpa,
        }
    except Exception:
        return {'dashboard_type': 'student'}


def _get_lecturer_dashboard_context(user):
    try:
        from staff.models import StaffProfile
        from academics.models import CourseAllocation, Attendance
        from students.models import Enrollment
        staff = StaffProfile.objects.select_related('department').get(user=user)
        allocations = CourseAllocation.objects.filter(
            lecturer=staff, is_active=True
        ).select_related('course', 'semester')
        total_students = Enrollment.objects.filter(
            course__in=allocations.values('course'), is_active=True
        ).values('student').distinct().count()
        pending_attendance = Attendance.objects.filter(
            course_allocation__lecturer=staff
        ).count()
        return {
            'dashboard_type': 'lecturer',
            'staff': staff,
            'allocations': allocations,
            'course_count': allocations.count(),
            'total_students': total_students,
            'pending_attendance': pending_attendance,
        }
    except Exception:
        return {'dashboard_type': 'lecturer'}


def _get_finance_dashboard_context():
    try:
        from finance.models import Payment, Invoice, Scholarship
        total_revenue = Payment.objects.filter(status='completed').aggregate(
            total=Sum('amount'))['total'] or 0
        pending_invoices = Invoice.objects.filter(status='pending').count()
        overdue_invoices = Invoice.objects.filter(status='overdue').count()
        total_outstanding = Invoice.objects.filter(
            status__in=['pending', 'partial', 'overdue']
        ).aggregate(total=Sum('balance'))['total'] or 0
        recent_payments = Payment.objects.filter(
            status='completed'
        ).select_related('student__user').order_by('-payment_date')[:5]
        return {
            'dashboard_type': 'finance',
            'total_revenue': total_revenue,
            'pending_invoices': pending_invoices,
            'overdue_invoices': overdue_invoices,
            'total_outstanding': total_outstanding,
            'recent_payments': recent_payments,
        }
    except Exception:
        return {'dashboard_type': 'finance'}


def _get_registrar_dashboard_context():
    try:
        from students.models import Student, AdmissionApplication, AcademicYearEnrollment
        from academics.models import AcademicSession, Programme, Faculty, Department
        total_students = Student.objects.filter(status='active').count()
        pending_admissions = AdmissionApplication.objects.filter(status='pending').count()
        total_applications = AdmissionApplication.objects.count()
        current_session = AcademicSession.objects.filter(is_current=True).first()
        total_programmes = Programme.objects.count()
        total_faculties = Faculty.objects.count()
        total_departments = Department.objects.count()
        recent_applications = AdmissionApplication.objects.order_by('-created_at')[:5]
        new_students = Student.objects.filter(pk__isnull=False).select_related('user', 'programme').order_by('-id')[:5]
        # Monthly admissions (last 12 months)
        now = timezone.now()
        start = (now.replace(day=1) - timedelta(days=365)).replace(day=1)
        admissions_qs = (
            AdmissionApplication.objects.filter(created_at__gte=start)
            .annotate(month=TruncMonth('created_at'))
            .values('month')
            .annotate(count=Count('id'))
            .order_by('month')
        )
        adm_map = {item['month'].strftime('%Y-%m'): item['count'] for item in admissions_qs}
        labels = []
        adm_data = []
        cur = start
        while cur <= now:
            key = cur.strftime('%Y-%m')
            labels.append(cur.strftime('%b %Y'))
            adm_data.append(adm_map.get(key, 0))
            if cur.month == 12:
                cur = cur.replace(year=cur.year + 1, month=1)
            else:
                cur = cur.replace(month=cur.month + 1)

        # Programme distribution (current students per programme)
        prog_qs = (
            Student.objects.values('programme__name')
            .annotate(count=Count('id'))
            .order_by('-count')[:8]
        )
        prog_labels = [p['programme__name'] or 'Unknown' for p in prog_qs]
        prog_data = [p['count'] for p in prog_qs]

        # JSON for template-safe insertion
        labels_json = json.dumps(labels)
        adm_json = json.dumps(adm_data)
        prog_labels_json = json.dumps(prog_labels)
        prog_data_json = json.dumps(prog_data)
        return {
            'dashboard_type': 'registrar',
            'total_students': total_students,
            'pending_admissions': pending_admissions,
            'total_applications': total_applications,
            'current_session': current_session,
            'total_programmes': total_programmes,
            'total_faculties': total_faculties,
            'total_departments': total_departments,
            'registrar_month_labels': labels,
            'registrar_admissions': adm_data,
            'registrar_programmes_labels': prog_labels,
            'registrar_programmes_data': prog_data,
            'registrar_month_labels_json': labels_json,
            'registrar_admissions_json': adm_json,
            'registrar_programmes_labels_json': prog_labels_json,
            'registrar_programmes_data_json': prog_data_json,
            'recent_applications': recent_applications,
            'new_students': new_students,
        }
    except Exception:
        return {'dashboard_type': 'registrar'}


def _get_librarian_dashboard_context():
    try:
        from library.models import Book, Borrowing, LibraryFine
        total_books = Book.objects.count()
        available_books = Book.objects.filter(available_copies__gt=0).count()
        active_borrowings = Borrowing.objects.filter(status='borrowed').count()
        overdue_borrowings = Borrowing.objects.filter(status='overdue').count()
        pending_fines = LibraryFine.objects.filter(status='pending').aggregate(
            total=Sum('amount'))['total'] or 0
        recent_borrowings = Borrowing.objects.filter(
            status='borrowed'
        ).select_related('book', 'borrower').order_by('-borrow_date')[:6]
        return {
            'dashboard_type': 'librarian',
            'total_books': total_books,
            'available_books': available_books,
            'active_borrowings': active_borrowings,
            'overdue_borrowings': overdue_borrowings,
            'pending_fines': pending_fines,
            'recent_borrowings': recent_borrowings,
        }
    except Exception:
        return {'dashboard_type': 'librarian'}


def _get_hostel_dashboard_context():
    try:
        from hostel.models import Hostel, Room, RoomAllocation, MaintenanceRequest
        total_hostels = Hostel.objects.filter(is_active=True).count()
        total_rooms = Room.objects.count()
        occupied_rooms = RoomAllocation.objects.filter(is_active=True).count()
        available_rooms = Room.objects.filter(is_available=True).count()
        pending_maintenance = MaintenanceRequest.objects.filter(status='pending').count()
        recent_allocations = RoomAllocation.objects.filter(
            is_active=True
        ).select_related('student__user', 'room__hostel').order_by('-allocation_date')[:6]
        hostels = Hostel.objects.filter(is_active=True)
        return {
            'dashboard_type': 'hostel_manager',
            'total_hostels': total_hostels,
            'total_rooms': total_rooms,
            'occupied_rooms': occupied_rooms,
            'available_rooms': available_rooms,
            'pending_maintenance': pending_maintenance,
            'recent_allocations': recent_allocations,
            'hostels': hostels,
        }
    except Exception:
        return {'dashboard_type': 'hostel_manager'}


@login_required
def profile_view(request):
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated successfully.')
            return redirect('accounts:profile')
    else:
        form = UserProfileForm(instance=request.user)

    context = {'form': form}
    user = request.user

    if user.is_student:
        context.update(_get_student_profile_context(user))
    elif user.is_lecturer:
        context.update(_get_lecturer_profile_context(user))
    elif user.is_finance_staff:
        context.update(_get_finance_profile_context(user))
    elif user.is_registrar:
        context.update(_get_registrar_profile_context(user))
    elif user.is_librarian:
        context.update(_get_librarian_profile_context(user))
    elif user.role == 'hostel_manager':
        context.update(_get_hostel_profile_context(user))
    elif user.is_admin or user.is_superuser:
        context.update(_get_admin_profile_context())

    return render(request, 'accounts/profile.html', context)


def _get_student_profile_context(user):
    try:
        from students.models import Student, Enrollment
        from academics.models import StudentResult
        from finance.models import Invoice
        student = Student.objects.select_related(
            'programme', 'current_year', 'current_semester_number'
        ).get(user=user)
        enrollments = Enrollment.objects.filter(
            student=student, is_active=True
        ).select_related('course', 'semester')
        results = StudentResult.objects.filter(
            student=student, is_published=True
        ).select_related('course_allocation__course').order_by('-id')[:10]
        invoices = Invoice.objects.filter(student=student).select_related('session').order_by('-issued_date')[:5]
        total_billed = sum(inv.total_amount for inv in Invoice.objects.filter(student=student))
        total_paid = sum(inv.amount_paid for inv in Invoice.objects.filter(student=student))
        balance = total_billed - total_paid
        cgpa = student.calculate_cgpa()
        return {
            'profile_role': 'student',
            'student': student,
            'enrollments': enrollments,
            'results': results,
            'invoices': invoices,
            'total_billed': total_billed,
            'total_paid': total_paid,
            'balance': balance,
            'cgpa': cgpa,
        }
    except Exception:
        return {'profile_role': 'student'}


def _get_lecturer_profile_context(user):
    try:
        from staff.models import StaffProfile, StaffPerformance
        from academics.models import CourseAllocation
        staff = StaffProfile.objects.select_related('department', 'user').get(user=user)
        allocations = CourseAllocation.objects.filter(
            lecturer=staff
        ).select_related('course', 'semester').order_by('-id')[:10]
        performances = StaffPerformance.objects.filter(staff=staff).select_related('semester', 'evaluated_by').order_by('-created_at')[:5]
        return {
            'profile_role': 'lecturer',
            'staff': staff,
            'allocations': allocations,
            'performances': performances,
        }
    except Exception:
        return {'profile_role': 'lecturer'}


def _get_finance_profile_context(user):
    try:
        from finance.models import Invoice, Payment
        recent_invoices = Invoice.objects.filter(
            created_by=user
        ).select_related('student__user', 'session').order_by('-issued_date')[:8]
        recent_payments = Payment.objects.filter(
            processed_by=user
        ).select_related('student__user').order_by('-payment_date')[:8]
        total_processed = Payment.objects.filter(
            processed_by=user, status='completed'
        ).aggregate(total=Sum('amount'))['total'] or 0
        return {
            'profile_role': 'finance',
            'recent_invoices': recent_invoices,
            'recent_payments': recent_payments,
            'total_processed': total_processed,
        }
    except Exception:
        return {'profile_role': 'finance'}


def _get_registrar_profile_context(user):
    try:
        from students.models import AdmissionApplication
        reviewed = AdmissionApplication.objects.filter(
            reviewed_by=user
        ).order_by('-application_date')[:8]
        total_reviewed = AdmissionApplication.objects.filter(reviewed_by=user).count()
        return {
            'profile_role': 'registrar',
            'reviewed_applications': reviewed,
            'total_reviewed': total_reviewed,
        }
    except Exception:
        return {'profile_role': 'registrar'}


def _get_librarian_profile_context(user):
    try:
        from library.models import Borrowing, LibraryFine
        issued = Borrowing.objects.filter(
            issued_by=user
        ).select_related('book', 'borrower').order_by('-borrow_date')[:8]
        total_issued = Borrowing.objects.filter(issued_by=user).count()
        pending_fines = LibraryFine.objects.filter(status='pending').aggregate(
            total=Sum('amount'))['total'] or 0
        return {
            'profile_role': 'librarian',
            'issued_books': issued,
            'total_issued': total_issued,
            'pending_fines': pending_fines,
        }
    except Exception:
        return {'profile_role': 'librarian'}


def _get_hostel_profile_context(user):
    try:
        from hostel.models import Hostel, RoomAllocation, MaintenanceRequest
        managed_hostels = Hostel.objects.filter(warden=user)
        allocations = RoomAllocation.objects.filter(
            allocated_by=user, is_active=True
        ).select_related('student__user', 'room__hostel').order_by('-allocation_date')[:8]
        total_allocations = RoomAllocation.objects.filter(allocated_by=user).count()
        pending_maintenance = MaintenanceRequest.objects.filter(status='pending').count()
        return {
            'profile_role': 'hostel_manager',
            'managed_hostels': managed_hostels,
            'allocations': allocations,
            'total_allocations': total_allocations,
            'pending_maintenance': pending_maintenance,
        }
    except Exception:
        return {'profile_role': 'hostel_manager'}


def _get_admin_profile_context():
    try:
        from students.models import Student
        from staff.models import StaffProfile
        from accounts.models import User
        total_users = User.objects.count()
        total_students = Student.objects.filter(status='active').count()
        total_staff = StaffProfile.objects.count()
        recent_users = User.objects.order_by('-date_joined')[:8]
        return {
            'profile_role': 'admin',
            'total_users': total_users,
            'total_students': total_students,
            'total_staff': total_staff,
            'recent_users': recent_users,
        }
    except Exception:
        return {'profile_role': 'admin'}


@login_required
@role_required(['admin', 'registrar'])
def user_list_view(request):
    users = User.objects.all()
    search = request.GET.get('search', '').strip()
    role_filter = request.GET.get('role', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if search:
        users = users.filter(
            Q(username__icontains=search) |
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(email__icontains=search) |
            Q(phone_number__icontains=search)
        )
    if role_filter in dict(User.Role.choices):
        users = users.filter(role=role_filter)
    else:
        role_filter = ''
    if status_filter == 'active':
        users = users.filter(is_active=True)
    elif status_filter == 'inactive':
        users = users.filter(is_active=False)
    else:
        status_filter = ''

    today = timezone.localdate()
    month_start = today.replace(day=1)
    summary = {
        'total': User.objects.count(),
        'active': User.objects.filter(is_active=True).count(),
        'inactive': User.objects.filter(is_active=False).count(),
        'administrators': User.objects.filter(role=User.Role.ADMIN).count(),
        'student_accounts': User.objects.filter(role=User.Role.STUDENT).count(),
        'new_this_month': User.objects.filter(date_joined__date__gte=month_start).count(),
        'added_today': User.objects.filter(date_joined__date=today).count(),
    }

    per_page = request.GET.get('per_page', '7')
    if per_page not in {'7', '10', '25', '50', '100'}:
        per_page = '7'
    page_obj = Paginator(users.order_by('-date_joined'), int(per_page)).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    query.pop('per_page', None)

    return render(request, 'accounts/user_list.html', {
        'users': page_obj.object_list,
        'page_obj': page_obj,
        'roles': User.Role.choices,
        'summary': summary,
        'recent_users': User.objects.order_by('-date_joined')[:5],
        'search': search,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'per_page': per_page,
        'query_params': query.urlencode(),
        'can_manage_users': request.user.is_superuser or request.user.role == User.Role.ADMIN,
    })


@login_required
@role_required(['admin'])
def register_user_view(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f'User {user.username} created successfully.')
            return redirect('accounts:user_list')
    else:
        form = UserRegistrationForm()
    return render(request, 'accounts/register_user.html', {'form': form})


_QC_ACTION_ROLES = {
    'add_user':        ['admin'],
    'add_staff':       ['admin', 'registrar'],
    'new_admission':   ['admin', 'registrar'],
    'create_invoice':  ['admin', 'finance'],
    'record_payment':  ['admin', 'finance'],
    'issue_book':      ['admin', 'librarian'],
    'add_book':        ['admin', 'librarian'],
    'allocate_room':   ['admin', 'hostel_manager'],
    'add_maintenance': ['admin', 'hostel_manager', 'student'],
    'register_course': ['student'],
    'add_hostel':      ['admin', 'hostel_manager'],
    'add_room':        ['admin', 'hostel_manager'],
    'add_category':    ['admin', 'librarian'],
    'add_scholarship': ['admin', 'finance'],
}


@login_required
def _qcp_add_hostel(request):
    from hostel.models import Hostel
    name = request.POST.get('name','').strip()
    code = request.POST.get('code','').strip().upper()
    if not name or not code:
        return {'success': False, 'message': 'Name and code are required.'}
    if Hostel.objects.filter(code=code).exists():
        return {'success': False, 'message': f'A hostel with code {code} already exists.'}
    Hostel.objects.create(
        name=name, code=code,
        hostel_type=request.POST.get('hostel_type','mixed'),
        total_capacity=int(request.POST.get('total_capacity') or 0),
        address=request.POST.get('address','').strip(),
        warden_id=request.POST.get('warden') or None,
        amenities=request.POST.get('amenities','').strip(),
    )
    return {'success': True, 'message': f'Hostel "{name}" created.'}


def _qcp_add_room(request):
    from hostel.models import Hostel, Room
    hostel = Hostel.objects.filter(pk=request.POST.get('hostel')).first()
    number = request.POST.get('room_number','').strip()
    if not hostel or not number:
        return {'success': False, 'message': 'Hostel and room number are required.'}
    if Room.objects.filter(hostel=hostel, room_number=number).exists():
        return {'success': False, 'message': f'Room {number} already exists in {hostel.name}.'}
    Room.objects.create(
        hostel=hostel, room_number=number,
        floor=int(request.POST.get('floor') or 0),
        room_type=request.POST.get('room_type','single'),
        capacity=int(request.POST.get('capacity') or 1),
        price_per_semester=request.POST.get('price_per_semester') or 0,
        has_bathroom=bool(request.POST.get('has_bathroom')),
    )
    hostel.total_rooms = hostel.rooms.count() if hasattr(hostel, 'rooms') else hostel.total_rooms + 1
    hostel.save(update_fields=['total_rooms'])
    return {'success': True, 'message': f'Room {number} added to {hostel.name}.'}


def _qcp_add_category(request):
    from library.models import BookCategory
    name = request.POST.get('name','').strip()
    if not name:
        return {'success': False, 'message': 'Category name is required.'}
    if BookCategory.objects.filter(name__iexact=name).exists():
        return {'success': False, 'message': 'That category already exists.'}
    BookCategory.objects.create(name=name, description=request.POST.get('description','').strip())
    return {'success': True, 'message': f'Category "{name}" created.'}




# ── Generic management engine: edit modals + delete actions ──────────────────
def _qc_model(path):
    from django.apps import apps
    app, name = path.split('.')
    return apps.get_model(app, name)


_QC_EDIT_CONFIG = {
    'edit_book': {
        'title': 'Edit Book', 'model': 'library.Book', 'roles': ['admin', 'librarian'],
        'fields': [
            ('title', 'Title', 'text', None, True), ('author', 'Author', 'text', None, True),
            ('isbn', 'ISBN', 'text', None, True), ('publisher', 'Publisher', 'text', None, False),
            ('publication_year', 'Publication Year', 'number', None, False),
            ('total_copies', 'Total Copies', 'number', None, True),
            ('shelf_location', 'Shelf Location', 'text', None, False),
            ('category', 'Category', 'modelchoice', 'library.BookCategory', False),
            ('description', 'Description', 'textarea', None, False),
        ],
    },
    'edit_hostel': {
        'title': 'Edit Hostel', 'model': 'hostel.Hostel', 'roles': ['admin', 'hostel_manager'],
        'fields': [
            ('name', 'Name', 'text', None, True), ('code', 'Code', 'text', None, True),
            ('hostel_type', 'Type', 'modelchoice_field', None, True),
            ('total_capacity', 'Total Capacity', 'number', None, False),
            ('address', 'Address', 'textarea', None, False),
            ('amenities', 'Amenities', 'textarea', None, False),
            ('is_active', 'Active', 'checkbox', None, False),
        ],
    },
    'edit_room': {
        'title': 'Edit Room', 'model': 'hostel.Room', 'roles': ['admin', 'hostel_manager'],
        'fields': [
            ('room_number', 'Room Number', 'text', None, True),
            ('floor', 'Floor', 'number', None, False),
            ('room_type', 'Type', 'modelchoice_field', None, True),
            ('capacity', 'Capacity', 'number', None, True),
            ('price_per_semester', 'Price per Semester', 'number', None, False),
            ('condition', 'Condition', 'choice', [('good','Good'),('fair','Fair'),('needs_repair','Needs Repair')], True),
            ('is_available', 'Available', 'checkbox', None, False),
            ('has_bathroom', 'Private Bathroom', 'checkbox', None, False),
        ],
    },
    'edit_category': {
        'title': 'Edit Category', 'model': 'library.BookCategory', 'roles': ['admin', 'librarian'],
        'fields': [
            ('name', 'Name', 'text', None, True),
            ('description', 'Description', 'textarea', None, False),
        ],
    },
    'edit_scholarship': {
        'title': 'Edit Scholarship', 'model': 'finance.Scholarship', 'roles': ['admin', 'finance'],
        'fields': [
            ('name', 'Name', 'text', None, True),
            ('amount', 'Amount (UGX)', 'number', None, True),
            ('sponsor', 'Sponsor', 'text', None, False),
            ('session', 'Session', 'modelchoice', 'academics.AcademicSession', False),
            ('criteria', 'Criteria', 'textarea', None, False),
            ('is_active', 'Active', 'checkbox', None, False),
        ],
    },
    'edit_user': {
        'title': 'Edit User', 'model': 'accounts.User', 'roles': ['admin'],
        'fields': [
            ('first_name', 'First Name', 'text', None, True),
            ('last_name', 'Last Name', 'text', None, True),
            ('email', 'Email', 'text', None, True),
            ('phone_number', 'Phone', 'text', None, False),
            ('role', 'Role', 'modelchoice_field', None, True),
            ('is_active', 'Active', 'checkbox', None, False),
        ],
    },
}

_QC_DELETE_CONFIG = {
    'delete_book':     ('library.Book', ['admin', 'librarian'], 'library:book_list'),
    'delete_hostel':   ('hostel.Hostel', ['admin', 'hostel_manager'], 'hostel:dashboard'),
    'delete_room':     ('hostel.Room', ['admin', 'hostel_manager'], 'hostel:room_list'),
    'delete_category': ('library.BookCategory', ['admin', 'librarian'], 'library:book_list'),
    'delete_scholarship': ('finance.Scholarship', ['admin', 'finance'], 'finance:scholarship_list'),
}


def quick_edit_view(request, action, pk):
    """Generic edit modal: GET renders the pre-filled form, POST saves."""
    from django.http import JsonResponse, HttpResponse
    from django.template.loader import render_to_string
    cfg = _QC_EDIT_CONFIG.get(action)
    if cfg is None:
        return HttpResponse('Unknown action', status=404)
    user = request.user
    if not user.is_superuser and user.role not in cfg['roles']:
        return JsonResponse({'success': False, 'message': 'Access denied'}, status=403)
    obj = get_object_or_404(_qc_model(cfg['model']), pk=pk)

    if request.method == 'GET':
        fields = []
        for name, label, ftype, extra, required in cfg['fields']:
            f = {'name': name, 'label': label, 'type': ftype, 'required': required}
            if ftype == 'checkbox':
                f['checked'] = bool(getattr(obj, name))
            elif ftype == 'modelchoice':
                f['value'] = getattr(obj, name + '_id')
                f['options'] = _qc_model(extra).objects.all()
            elif ftype == 'modelchoice_field':
                f['value'] = getattr(obj, name)
                f['options'] = obj._meta.get_field(name).choices
            elif ftype == 'choice':
                f['value'] = getattr(obj, name)
                f['options'] = extra
            else:
                f['value'] = getattr(obj, name) or ''
            fields.append(f)
        html = render_to_string('accounts/quick_create/generic_edit.html', {
            'fields': fields, 'action_url': request.path,
        }, request=request)
        return HttpResponse(html)

    for name, label, ftype, extra, required in cfg['fields']:
        if ftype == 'checkbox':
            setattr(obj, name, bool(request.POST.get(name)))
        elif ftype == 'modelchoice':
            val = request.POST.get(name) or None
            setattr(obj, name + '_id', val)
        elif ftype in ('number',):
            val = request.POST.get(name)
            setattr(obj, name, int(val) if val not in (None, '') else None)
        else:
            setattr(obj, name, request.POST.get(name, '').strip())
    try:
        obj.save()
    except Exception as exc:
        return JsonResponse({'success': False, 'message': str(exc)[:200]})
    return JsonResponse({'success': True, 'message': cfg['title'].replace('Edit ', '') + ' updated.'})


def quick_delete_view(request, action, pk):
    """Generic delete: POST only, role-guarded."""
    from django.http import JsonResponse
    cfg = _QC_DELETE_CONFIG.get(action)
    if cfg is None:
        return JsonResponse({'success': False, 'message': 'Unknown action'}, status=404)
    model_path, roles, redirect_name = cfg
    user = request.user
    if not user.is_superuser and user.role not in roles:
        return JsonResponse({'success': False, 'message': 'Access denied'}, status=403)
    if request.method != 'POST':
        return JsonResponse({'success': False, 'message': 'POST required'}, status=405)
    obj = get_object_or_404(_qc_model(model_path), pk=pk)
    label = str(obj)
    try:
        obj.delete()
    except Exception as exc:
        return JsonResponse({'success': False, 'message': f'Cannot delete: {exc}'[:200]})
    from django.contrib import messages as dj_messages
    dj_messages.info(request, f'{label} deleted.')
    return JsonResponse({'success': True, 'message': f'{label} deleted.', 'redirect': reverse(redirect_name)})


def _qcp_add_scholarship(request):
    from finance.models import Scholarship
    name = request.POST.get('name','').strip()
    amount = request.POST.get('amount','').strip()
    student_id = request.POST.get('student')
    if not name or not amount or not student_id:
        return {'success': False, 'message': 'Name, amount, and student are required.'}
    Scholarship.objects.create(
        name=name, amount=amount, student_id=student_id,
        sponsor=request.POST.get('sponsor','').strip(),
        criteria=request.POST.get('criteria','').strip(),
        session_id=request.POST.get('session') or None,
    )
    return {'success': True, 'message': f'Scholarship "{name}" awarded.'}


def quick_create_view(request, action):
    from django.http import JsonResponse, HttpResponse
    from django.template.loader import render_to_string

    user = request.user
    allowed = _QC_ACTION_ROLES.get(action)
    if allowed is None:
        return HttpResponse('Unknown action', status=404)
    if not user.is_superuser and user.role not in allowed:
        return JsonResponse({'success': False, 'message': 'Access denied'}, status=403)

    if request.method == 'GET':
        ctx = _qc_get_context(action, user)
        html = render_to_string(f'accounts/quick_create/{action}.html', ctx, request=request)
        return HttpResponse(html)

    return JsonResponse(_qc_handle_post(action, request))


def _qc_get_context(action, user):
    ctx = {}
    try:
        if action == 'add_user':
            ctx['roles'] = User.Role.choices

        elif action == 'add_staff':
            from staff.forms import StaffCreateForm
            ctx['form'] = StaffCreateForm()

        elif action == 'new_admission':
            from academics.models import Programme, AcademicSession, Intake
            from finance.models import FeeStructure
            ctx['programmes'] = Programme.objects.select_related('department').all()
            ctx['sessions'] = AcademicSession.objects.all().order_by('-name')
            ctx['intakes'] = Intake.objects.all().order_by('-created_at')
            ctx['fee_structures'] = FeeStructure.objects.filter(is_mandatory=True).prefetch_related('programmes').all()

        elif action == 'create_invoice':
            from academics.models import AcademicSession, StudySemester
            from students.models import Student
            ctx['students'] = Student.objects.select_related('user').filter(
                status__in=['active', 'admitted']).order_by('student_id')
            ctx['sessions'] = AcademicSession.objects.all().order_by('-name')
            ctx['semesters'] = StudySemester.objects.all()

        elif action == 'record_payment':
            from students.models import Student
            from finance.models import Invoice
            ctx['students'] = Student.objects.select_related('user').filter(
                status__in=['active', 'admitted']).order_by('student_id')
            ctx['invoices'] = Invoice.objects.select_related('student__user').exclude(
                status='paid').order_by('-issued_date')[:200]
            ctx['methods'] = [
                ('cash', 'Cash'), ('bank_transfer', 'Bank Transfer'),
                ('card', 'Card Payment'), ('mobile_money', 'Mobile Money'), ('cheque', 'Cheque'),
            ]

        elif action == 'issue_book':
            from library.models import Book
            from accounts.models import User
            ctx['books'] = Book.objects.filter(available_copies__gt=0).order_by('title')
            ctx['users'] = User.objects.filter(is_active=True).order_by('first_name')

        elif action == 'add_room':
            from hostel.models import Hostel, Room
            ctx['hostels'] = Hostel.objects.filter(is_active=True).order_by('name')
            ctx['room_types'] = Room.RoomType.choices if hasattr(Room, 'RoomType') else []

        elif action == 'add_scholarship':
            from students.models import Student
            from academics.models import AcademicSession
            ctx['students'] = Student.objects.select_related('user').filter(status__in=['active','admitted']).order_by('student_id')
            ctx['sessions'] = AcademicSession.objects.all().order_by('-name')

        elif action == 'add_hostel':
            from accounts.models import User
            ctx['wardens'] = User.objects.filter(is_active=True, role__in=['admin','hostel_manager']).order_by('first_name')
            from hostel.models import Hostel
            ctx['hostel_types'] = Hostel.HostelType.choices

        elif action == 'add_book':
            from library.models import BookCategory
            ctx['categories'] = BookCategory.objects.all()

        elif action == 'allocate_room':
            from students.models import Student
            from hostel.models import Room
            ctx['students'] = Student.objects.select_related('user').filter(
                status='active').order_by('student_id')
            ctx['rooms'] = Room.objects.select_related('hostel').filter(
                is_available=True).order_by('hostel__name', 'room_number')

        elif action == 'add_maintenance':
            from hostel.models import Room
            ctx['rooms'] = Room.objects.select_related('hostel').all().order_by('hostel__name', 'room_number')
            ctx['priorities'] = [('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('urgent', 'Urgent')]

        elif action == 'register_course':
            from students.models import Student, Enrollment
            from academics.models import Course
            try:
                student = Student.objects.get(user=user)
                enrolled_ids = Enrollment.objects.filter(student=student, is_active=True).values_list('course_id', flat=True)
                if student.programme:
                    courses = Course.objects.filter(
                        programme=student.programme, is_active=True
                    ).exclude(id__in=enrolled_ids)
                else:
                    courses = Course.objects.filter(is_active=True).exclude(id__in=enrolled_ids)
                ctx['courses'] = courses
                ctx['student'] = student
            except Student.DoesNotExist:
                ctx['courses'] = []
    except Exception:
        pass
    return ctx


def _qc_handle_post(action, request):
    try:
        if action == 'add_user':
            return _qcp_add_user(request)
        elif action == 'add_staff':
            return _qcp_add_staff(request)
        elif action == 'new_admission':
            return _qcp_new_admission(request)
        elif action == 'create_invoice':
            return _qcp_create_invoice(request)
        elif action == 'record_payment':
            return _qcp_record_payment(request)
        elif action == 'issue_book':
            return _qcp_issue_book(request)
        elif action == 'add_book':
            return _qcp_add_book(request)
        elif action == 'allocate_room':
            return _qcp_allocate_room(request)
        elif action == 'add_maintenance':
            return _qcp_add_maintenance(request)
        elif action == 'add_hostel':
            return _qcp_add_hostel(request)
        elif action == 'add_room':
            return _qcp_add_room(request)
        elif action == 'add_category':
            return _qcp_add_category(request)
        elif action == 'add_scholarship':
            return _qcp_add_scholarship(request)
        elif action == 'register_course':
            return _qcp_register_course(request)
        return {'success': False, 'message': 'Unknown action'}
    except Exception as e:
        return {'success': False, 'message': str(e)}


def _qcp_add_staff(request):
    from staff.forms import StaffCreateForm
    from staff.models import StaffProfile

    form = StaffCreateForm(request.POST)
    if not form.is_valid():
        errors = []
        for field, field_errors in form.errors.items():
            if field in form.fields:
                label = form.fields[field].label or field.replace('_', ' ').title()
            else:
                label = field.replace('_', ' ').title()
            errors.append(f"{label}: {', '.join(field_errors)}")
        return {'success': False, 'message': '; '.join(errors) or 'Please correct the staff details.'}

    from django.db import transaction
    data = form.cleaned_data
    with transaction.atomic():
        user = User.objects.create(
            username=data['username'],
            email=data.get('email') or '',
            first_name=data['first_name'],
            last_name=data['last_name'],
            role='lecturer',
        )
        user.set_unusable_password()
        user.save()

        staff = StaffProfile.objects.create(
            user=user,
            staff_id=data['staff_id'],
            department=data.get('department'),
            staff_type=data.get('staff_type', 'academic'),
        )
    return {
        'success': True,
        'message': f'Staff member "{user.get_full_name() or user.username}" created.',
        'redirect': reverse('staff:staff_detail', args=[staff.pk]),
    }


def _qcp_add_user(request):
    from django.contrib.auth.hashers import make_password
    username = request.POST.get('username', '').strip()
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    role = request.POST.get('role', 'student')
    password = request.POST.get('password', '').strip()
    if not username or not password:
        return {'success': False, 'message': 'Username and password are required.'}
    if User.objects.filter(username=username).exists():
        return {'success': False, 'message': f'Username "{username}" already taken.'}
    user = User.objects.create(
        username=username, first_name=first_name, last_name=last_name,
        email=email, role=role, password=make_password(password),
    )
    return {'success': True, 'message': f'User "{user.username}" created.', 'redirect': '/accounts/users/'}


def _qcp_new_admission(request):
    from students.models import AdmissionApplication
    from academics.models import Programme, AcademicSession
    from finance.models import FeeStructure, StudentFee
    first_name = request.POST.get('first_name', '').strip()
    last_name = request.POST.get('last_name', '').strip()
    email = request.POST.get('email', '').strip()
    phone = request.POST.get('phone', '').strip()
    dob = request.POST.get('date_of_birth') or None
    gender = request.POST.get('gender', 'M')
    programme_id = request.POST.get('programme')
    session_id = request.POST.get('session')
    intake_id = request.POST.get('intake') or None
    selected_fee_ids = request.POST.getlist('fees')
    if not first_name or not last_name or not programme_id or not session_id:
        return {'success': False, 'message': 'Name, programme and session are required.'}
    programme = Programme.objects.get(pk=programme_id)
    session = AcademicSession.objects.get(pk=session_id)
    app = AdmissionApplication.objects.create(
        first_name=first_name, last_name=last_name, email=email, phone=phone,
        date_of_birth=dob or '2000-01-01', gender=gender,
        programme_applied=programme, session=session, intake_id=intake_id,
    )
    
    # Create student fee assignments if selected
    if selected_fee_ids:
        for fee_id in selected_fee_ids:
            try:
                fee = FeeStructure.objects.get(pk=fee_id)
                StudentFee.objects.create(
                    student=app,
                    fee_structure=fee,
                    session=session,
                    is_active=True,
                    notes=f'Assigned on admission'
                )
            except FeeStructure.DoesNotExist:
                pass
    
    return {'success': True, 'message': f'Admission application for {app.first_name} {app.last_name} submitted.',
            'redirect': '/students/admissions/'}


def _qcp_create_invoice(request):
    from students.models import Student
    from academics.models import AcademicSession
    from finance.models import Invoice, InvoiceItem
    student_id = request.POST.get('student')
    session_id = request.POST.get('session')
    semester_id = request.POST.get('semester') or None
    due_date = request.POST.get('due_date') or None
    description = request.POST.get('description', '').strip()
    amount = request.POST.get('amount', '0')
    if not student_id or not session_id or not description:
        return {'success': False, 'message': 'Student, session and at least one item required.'}
    student = Student.objects.get(pk=student_id)
    session = AcademicSession.objects.get(pk=session_id)
    invoice = Invoice.objects.create(
        student=student, session=session, semester_id=semester_id,
        total_amount=float(amount), due_date=due_date, created_by=request.user,
    )
    InvoiceItem.objects.create(invoice=invoice, description=description, amount=float(amount))
    return {'success': True, 'message': f'Invoice {invoice.invoice_number} created.',
            'redirect': f'/finance/invoices/{invoice.pk}/'}


def _qcp_record_payment(request):
    from finance.models import Invoice, Payment
    invoice_id = request.POST.get('invoice')
    amount = request.POST.get('amount', '0')
    method = request.POST.get('payment_method', 'cash')
    reference = request.POST.get('reference_number', '')
    notes = request.POST.get('notes', '')
    if not invoice_id or not amount:
        return {'success': False, 'message': 'Invoice and amount are required.'}
    invoice = Invoice.objects.select_related('student').get(pk=invoice_id)
    payment = Payment.objects.create(
        invoice=invoice, student=invoice.student, amount=float(amount),
        payment_method=method, reference_number=reference, notes=notes,
        status='completed', processed_by=request.user,
    )
    return {'success': True, 'message': f'Payment {payment.receipt_number} recorded.',
            'redirect': f'/finance/invoices/{invoice.pk}/'}


def _qcp_issue_book(request):
    from library.models import Book, Borrowing
    book_id = request.POST.get('book')
    user_id = request.POST.get('borrower')
    due_date = request.POST.get('due_date')
    if not book_id or not user_id or not due_date:
        return {'success': False, 'message': 'Book, borrower and due date are required.'}
    book = Book.objects.get(pk=book_id)
    borrower = User.objects.get(pk=user_id)
    if book.available_copies <= 0:
        return {'success': False, 'message': 'No copies available for this book.'}
    Borrowing.objects.create(book=book, borrower=borrower, due_date=due_date, issued_by=request.user)
    return {'success': True, 'message': f'"{book.title}" issued to {borrower.get_full_name()}.',
            'redirect': '/library/borrowings/'}


def _qcp_add_book(request):
    from library.models import Book, BookCategory
    title = request.POST.get('title', '').strip()
    author = request.POST.get('author', '').strip()
    isbn = request.POST.get('isbn', '').strip()
    cat_id = request.POST.get('category') or None
    copies = int(request.POST.get('total_copies', 1) or 1)
    publisher = request.POST.get('publisher', '')
    pub_year = request.POST.get('publication_year') or None
    if not title or not author or not isbn:
        return {'success': False, 'message': 'Title, author and ISBN are required.'}
    if Book.objects.filter(isbn=isbn).exists():
        return {'success': False, 'message': f'A book with ISBN "{isbn}" already exists.'}
    book = Book.objects.create(
        title=title, author=author, isbn=isbn, category_id=cat_id,
        total_copies=copies, available_copies=copies,
        publisher=publisher, publication_year=pub_year,
    )
    return {'success': True, 'message': f'Book "{book.title}" added to catalog.',
            'redirect': '/library/'}


def _qcp_allocate_room(request):
    from students.models import Student
    from hostel.models import Room, RoomAllocation
    from academics.models import AcademicSession
    student_id = request.POST.get('student')
    room_id = request.POST.get('room')
    if not student_id or not room_id:
        return {'success': False, 'message': 'Student and room are required.'}
    student = Student.objects.get(pk=student_id)
    room = Room.objects.get(pk=room_id)
    if room.is_full:
        return {'success': False, 'message': f'Room {room.room_number} is at full capacity.'}
    session = AcademicSession.objects.filter(is_current=True).first()
    RoomAllocation.objects.create(student=student, room=room, session=session, allocated_by=request.user)
    return {'success': True, 'message': f'Room {room.room_number} allocated to {student.user.get_full_name()}.',
            'redirect': '/hostel/'}


def _qcp_add_maintenance(request):
    from hostel.models import Room, MaintenanceRequest
    room_id = request.POST.get('room')
    title = request.POST.get('title', '').strip()
    description = request.POST.get('description', '').strip()
    priority = request.POST.get('priority', 'medium')
    if not room_id or not title:
        return {'success': False, 'message': 'Room and title are required.'}
    room = Room.objects.get(pk=room_id)
    MaintenanceRequest.objects.create(
        room=room, issue=title, description=description,
        priority=priority, reported_by=request.user,
    )
    return {'success': True, 'message': f'Maintenance request "{title}" submitted.',
            'redirect': '/hostel/maintenance/'}


def _qcp_register_course(request):
    from students.models import AcademicYearEnrollment, Student, Enrollment
    from academics.models import AcademicSession, Course, StudySemester, StudyYear
    course_ids = request.POST.getlist('courses')
    semester_id = request.POST.get('semester') or None
    if not course_ids:
        return {'success': False, 'message': 'Select at least one course.'}
    try:
        student = Student.objects.get(user=request.user)
    except Student.DoesNotExist:
        return {'success': False, 'message': 'Student profile not found.'}
    semester = StudySemester.objects.get(pk=semester_id) if semester_id else student.current_semester_number
    if not semester:
        return {'success': False, 'message': 'Select a semester before registering courses.'}

    selected_courses = list(Course.objects.filter(pk__in=course_ids))
    active_year_enrollment = AcademicYearEnrollment.objects.filter(
        student=student,
        status=AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
    ).first()
    year_enrollment = active_year_enrollment if active_year_enrollment and active_year_enrollment.semester_number_id == semester.id else None
    if not year_enrollment:
        current_session = AcademicSession.objects.filter(is_current=True).first()
        year_of_study = student.current_year
        if not year_of_study and selected_courses and selected_courses[0].level:
            year_of_study = StudyYear.objects.filter(level=max(1, int(selected_courses[0].level / 100))).first()
        if current_session and year_of_study:
            year_enrollment, _created_year_enrollment = AcademicYearEnrollment.objects.get_or_create(
                student=student,
                academic_session=current_session,
                year_of_study=year_of_study,
                semester_number=semester,
                defaults={
                    'status': AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
                    'enrolled_by': request.user,
                },
            )
            if year_enrollment.status != AcademicYearEnrollment.EnrollmentStatus.ACTIVE:
                year_enrollment.status = AcademicYearEnrollment.EnrollmentStatus.ACTIVE
                year_enrollment.enrolled_by = request.user
                year_enrollment.save()
    if not year_enrollment:
        year_enrollment = AcademicYearEnrollment.objects.filter(
            student=student,
            semester_number=semester,
        ).order_by('-enrollment_date').first()

    courses_by_id = {str(course.pk): course for course in selected_courses}
    created = 0
    for cid in course_ids:
        course = courses_by_id.get(str(cid)) or Course.objects.get(pk=cid)
        enrollment, new = Enrollment.objects.get_or_create(
            student=student,
            course=course,
            semester=semester,
            defaults={
                'academic_year_enrollment': year_enrollment,
                'is_active': True,
            },
        )
        if not new and year_enrollment and not enrollment.academic_year_enrollment_id:
            enrollment.academic_year_enrollment = year_enrollment
            enrollment.save(update_fields=['academic_year_enrollment'])
        if new:
            created += 1
    return {'success': True, 'message': f'{created} course(s) registered successfully.',
            'redirect': '/students/my-courses/'}


# ───────────────────────────────────────── DATABASE EXPORT/IMPORT ─────────────────────────────────────

@login_required
def db_management_view(request):
    """Database export/import management page."""
    if not (request.user.is_superuser or request.user.is_admin):
        return redirect('accounts:dashboard')
    return render(request, 'accounts/db_management.html')
def export_database_api(request):
    """Export database to JSON and return for download."""
    if not (request.user.is_superuser or request.user.is_admin):
        return JsonResponse({'success': False, 'message': 'Permission denied'}, status=403)
    
    try:
        # Serialize all app data
        all_data = []
        for model in apps.get_models():
            if model._meta.app_label in ['contenttypes', 'auth', 'sessions']:
                continue
            queryset = model.objects.all()
            if queryset.exists():
                serialized = dj_serializers.serialize('json', queryset)
                all_data.extend(json.loads(serialized))
        
        # Create backup directory if not exists
        backups_dir = 'media/backups'
        if not os.path.exists(backups_dir):
            os.makedirs(backups_dir)
        
        # Write to file
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'db_export_{timestamp}.json'
        filepath = os.path.join(backups_dir, filename)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(all_data, f, indent=2, default=str)
        
        return FileResponse(
            open(filepath, 'rb'),
            as_attachment=True,
            filename=filename,
            content_type='application/json'
        )
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'Export failed: {str(e)}'}, status=500)


@login_required
@require_http_methods(['POST'])
def import_database_api(request):
    """Import database from uploaded JSON file."""
    if not (request.user.is_superuser or request.user.is_admin):
        return JsonResponse({'success': False, 'message': 'Permission denied'}, status=403)
    
    try:
        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return JsonResponse({'success': False, 'message': 'No file provided'}, status=400)
        
        # Read and parse JSON
        file_content = uploaded_file.read().decode('utf-8')
        data = json.loads(file_content)
        
        if not isinstance(data, list):
            return JsonResponse({'success': False, 'message': 'Invalid JSON format'}, status=400)
        
        # Deserialize and save data
        imported_count = 0
        errors = []
        for item in data:
            try:
                for obj in dj_serializers.deserialize('json', json.dumps([item])):
                    obj.save()
                    imported_count += 1
            except Exception as e:
                errors.append(str(e))
        
        message = f'Imported {imported_count} records'
        if errors:
            message += f' ({len(errors)} errors)'
        
        return JsonResponse({'success': True, 'message': message, 'imported': imported_count, 'errors': errors[:5]})
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'message': 'Invalid JSON file'}, status=400)
    except Exception as e:
        return JsonResponse({'success': False, 'message': f'Import failed: {str(e)}'}, status=500)


@login_required
@role_required(['admin'])
def reset_user_password(request, pk):
    from django.http import JsonResponse, HttpResponse
    from django.template.loader import render_to_string
    target = get_object_or_404(User, pk=pk)
    if request.method == 'GET':
        html = render_to_string('accounts/quick_create/reset_password.html', {'target': target}, request=request)
        return HttpResponse(html)
    pw1 = request.POST.get('password', '')
    pw2 = request.POST.get('confirm_password', '')
    if len(pw1) < 8:
        return JsonResponse({'success': False, 'message': 'Password must be at least 8 characters.'})
    if pw1 != pw2:
        return JsonResponse({'success': False, 'message': 'Passwords do not match.'})
    target.set_password(pw1)
    target.save()
    return JsonResponse({'success': True, 'message': f'Password reset for {target.get_full_name() or target.username}.'})


@login_required
@role_required(['admin'])
def audit_log_view(request):
    from accounts.models import AuditLog
    from ums_core.pagination import paginate_list
    logs = AuditLog.objects.select_related('user').all().order_by('-timestamp')
    search = request.GET.get('search', '').strip()
    if search:
        logs = logs.filter(Q(action__icontains=search) | Q(model_name__icontains=search) | Q(user__username__icontains=search))
    page_obj, per_page, query_params = paginate_list(request, logs)
    return render(request, 'accounts/audit_log.html', {
        'logs': page_obj, 'page_obj': page_obj, 'per_page': per_page,
        'query_params': query_params, 'search': search,
        'directory_stats': [
            {'label': 'Log Entries', 'value': logs.count(), 'icon': 'bi-journal-text', 'color': 'stat-blue', 'note': 'In current filter'},
        ],
    })
