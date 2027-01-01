import base64
from io import BytesIO

import qrcode
from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone
from accounts.decorators import role_required, academic_read_required
from .models import Student, Enrollment, AdmissionApplication
from .forms import StudentEditForm, validate_profile_picture
from django.http import JsonResponse
from django.template.loader import render_to_string
from finance.models import FeeStructure
from academics.models import AcademicSession, Course, StudyYear, StudySemester, Department, Programme
from students.models import AcademicYearEnrollment


def make_student_qr_code_base64(student_id):
    qr_image = qrcode.make(student_id)
    qr_buffer = BytesIO()
    qr_image.save(qr_buffer, format='PNG')
    return base64.b64encode(qr_buffer.getvalue()).decode('ascii')


def user_can_view_student_profile(user, student):
    if user.is_superuser or user.role in ('admin', 'registrar', 'finance'):
        return True
    if user.is_student:
        return Student.objects.filter(user=user, pk=student.pk).exists()
    if user.is_department_head:
        department = Department.objects.filter(head_of_department=user).first()
        return bool(
            department and student.programme and
            student.programme.department_id == department.pk
        )
    if user.is_programme_coordinator:
        return bool(
            student.programme_id and
            Programme.objects.filter(coordinator=user, pk=student.programme_id).exists()
        )
    if user.is_faculty_dean:
        return bool(
            student.programme and student.programme.department and
            student.programme.department.faculty and
            student.programme.department.faculty.dean_id == user.pk
        )
    return False


@login_required
@role_required(['admin', 'registrar'])
def student_edit(request, pk):
    student = get_object_or_404(Student, pk=pk)
    
    if request.method == 'POST':
        form = StudentEditForm(request.POST, request.FILES, instance=student)
        if form.is_valid():
            # Save student info first
            student = form.save()
            
            # Handle fee selection and invoice creation
            selected_fees = request.POST.getlist('fees')
            if selected_fees:
                from finance.models import Invoice, InvoiceItem, StudentFee
                from academics.models import AcademicSession
                
                # Get current session
                current_session = AcademicSession.objects.filter(is_current=True).first()
                if not current_session:
                    current_session = AcademicSession.objects.order_by('-name').first()
                
                # Clear existing fee assignments for this student and session
                StudentFee.objects.filter(student=student, session=current_session).delete()
                
                # Create new fee assignments
                fee_structures = FeeStructure.objects.filter(id__in=selected_fees)
                total_amount = 0
                
                for fee_structure in fee_structures:
                    # Create fee assignment
                    StudentFee.objects.get_or_create(
                        student=student,
                        fee_structure=fee_structure,
                        session=current_session,
                        defaults={'is_active': True}
                    )
                    total_amount += fee_structure.amount
                
                # Create invoice if fees were selected
                if total_amount > 0:
                    # Check if invoice already exists for this student and session
                    existing_invoice = Invoice.objects.filter(
                        student=student, 
                        session=current_session,
                        status__in=['pending', 'partial']
                    ).first()
                    
                    if existing_invoice:
                        # Update existing invoice
                        existing_invoice.items.all().delete()
                        for fee_structure in fee_structures:
                            InvoiceItem.objects.create(
                                invoice=existing_invoice,
                                fee_structure=fee_structure,
                                description=fee_structure.name,
                                amount=fee_structure.amount
                            )
                        existing_invoice.total_amount = total_amount
                        existing_invoice.balance = total_amount - existing_invoice.amount_paid
                        existing_invoice.save()
                    else:
                        # Create new invoice
                        invoice = Invoice.objects.create(
                            student=student,
                            session=current_session,
                            semester=student.current_semester_number,
                            total_amount=total_amount,
                            balance=total_amount,
                            due_date=timezone.now() + timezone.timedelta(days=30),
                            created_by=request.user
                        )
                        
                        # Create invoice items
                        for fee_structure in fee_structures:
                            InvoiceItem.objects.create(
                                invoice=invoice,
                                fee_structure=fee_structure,
                                description=fee_structure.name,
                                amount=fee_structure.amount
                            )
            
            return JsonResponse({
                'success': True,
                'message': 'Student information updated successfully. Invoices created for selected fees.'
            })
        else:
            return JsonResponse({
                'success': False,
                'errors': form.errors.as_json()
            })
    
    form = StudentEditForm(instance=student)
    # Filter fee structures by student's programme or show all if no programme
    if student.programme:
        fee_structures = FeeStructure.objects.filter(
            Q(programmes=student.programme) | Q(programmes__isnull=True)
        )
    else:
        fee_structures = FeeStructure.objects.all()
    
    # Get assigned fee IDs for this student
    from finance.models import StudentFee
    from academics.models import AcademicSession
    current_session = AcademicSession.objects.filter(is_current=True).first()
    if not current_session:
        current_session = AcademicSession.objects.order_by('-name').first()
    
    assigned_fee_ids = StudentFee.objects.filter(
        student=student, 
        session=current_session
    ).values_list('fee_structure_id', flat=True)
    
    html = render_to_string('students/student_edit_form.html', {
        'form': form, 
        'student': student,
        'fee_structures': fee_structures,
        'assigned_fee_ids': assigned_fee_ids
    }, request=request)
    return JsonResponse({'html': html})


@login_required
@academic_read_required
def student_list(request):
    scoped_students = Student.objects.select_related('user', 'programme', 'current_year').all()
    if not request.user.is_superuser:
        if request.user.is_department_head:
            dept = Department.objects.filter(head_of_department=request.user).first()
            scoped_students = scoped_students.filter(programme__department=dept) if dept else scoped_students.none()
        elif request.user.is_programme_coordinator:
            programmes = Programme.objects.filter(coordinator=request.user)
            scoped_students = scoped_students.filter(programme__in=programmes)
        elif request.user.is_faculty_dean:
            scoped_students = scoped_students.filter(programme__department__faculty__dean=request.user)
        elif request.user.is_student:
            try:
                own_student = Student.objects.get(user=request.user)
                scoped_students = scoped_students.filter(pk=own_student.pk)
            except Student.DoesNotExist:
                scoped_students = scoped_students.none()

    today = timezone.localdate()
    summary = scoped_students.aggregate(
        total=Count('id'),
        boys=Count('id', filter=Q(user__gender='M')),
        girls=Count('id', filter=Q(user__gender='F')),
        new_this_month=Count('id', filter=Q(admission_date__year=today.year, admission_date__month=today.month)),
        graduated=Count('id', filter=Q(status=Student.Status.GRADUATED)),
        suspended=Count('id', filter=Q(status=Student.Status.SUSPENDED)),
        withdrawn=Count('id', filter=Q(status=Student.Status.WITHDRAWN)),
        active=Count('id', filter=Q(status=Student.Status.ACTIVE)),
        pending=Count('id', filter=Q(status=Student.Status.PENDING)),
        added_today=Count('id', filter=Q(created_at__date=today)),
    )
    recent_students = scoped_students.order_by('-created_at')[:5]
    students = scoped_students

    search = request.GET.get('search', '').strip()
    status_filter = request.GET.get('status', '')
    level_filter = request.GET.get('level', '')
    programme_filter = request.GET.get('programme', '')
    if search:
        students = students.filter(
            Q(student_id__icontains=search) |
            Q(user__first_name__icontains=search) |
            Q(user__last_name__icontains=search) |
            Q(user__email__icontains=search)
        )
    if status_filter in dict(Student.Status.choices):
        students = students.filter(status=status_filter)
    else:
        status_filter = ''
    if level_filter.isdigit():
        students = students.filter(current_year_id=level_filter)
    else:
        level_filter = ''
    if programme_filter.isdigit():
        students = students.filter(programme_id=programme_filter)
    else:
        programme_filter = ''

    per_page = request.GET.get('per_page', '7')
    if per_page not in {'7', '10', '25', '50', '100'}:
        per_page = '7'
    page_obj = Paginator(students.order_by('student_id'), int(per_page)).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    programmes = Programme.objects.filter(students__in=scoped_students).distinct().order_by('name')

    return render(request, 'students/student_list.html', {
        'students': page_obj.object_list,
        'page_obj': page_obj,
        'summary': summary,
        'recent_students': recent_students,
        'programmes': programmes,
        'study_years': StudyYear.objects.all().order_by('level'),
        'statuses': Student.Status.choices,
        'search': search,
        'status_filter': status_filter,
        'level_filter': level_filter,
        'programme_filter': programme_filter,
        'per_page': per_page,
        'query_params': query.urlencode(),
        'can_manage_students': request.user.is_superuser or request.user.role in ('admin', 'registrar'),
        'can_export_students': request.user.is_superuser or request.user.role == 'admin',
    })


@login_required
def student_detail(request, pk):
    student = get_object_or_404(
        Student.objects.select_related('user', 'programme__department__faculty'),
        pk=pk
    )

    if not user_can_view_student_profile(request.user, student):
        messages.error(request, 'You do not have permission to view this profile.')
        return redirect('accounts:dashboard')

    from academics.models import StudentResult, Attendance
    from students.models import AcademicYearEnrollment
    from staff.models import Document

    results = (
        StudentResult.objects
        .filter(student=student)
        .select_related('course_allocation__course', 'course_allocation__semester')
        .order_by('-course_allocation__semester__id')
    )

    result_status_by_course_semester = {}
    ordered_results = sorted(list(results), key=lambda result: result.created_at, reverse=True)
    for result in ordered_results:
        allocation = result.course_allocation
        if not allocation or not allocation.course_id or not allocation.semester_id:
            continue
        key = (allocation.course_id, allocation.semester_id)
        if key in result_status_by_course_semester:
            continue
        if result.is_published:
            passed = result.grade_point >= 1
            status_label = 'Passed' if passed else 'Failed'
            status_class = 'bg-success' if passed else 'bg-danger'
        else:
            status_label = 'Pending'
            status_class = 'bg-secondary'
        result_status_by_course_semester[key] = {
            'status_label': status_label,
            'status_class': status_class,
            'grade': result.grade or '',
            'score': result.total_score,
        }

    enrollments = (
        Enrollment.objects
        .filter(student=student)
        .select_related(
            'course', 'semester',
            'academic_year_enrollment__academic_session',
            'academic_year_enrollment__year_of_study',
            'academic_year_enrollment__semester_number',
        )
        .order_by('-enrollment_date')
    )
    enrollment_groups = []
    enrollment_group_index = {}
    for course_enrollment in enrollments:
        year_enrollment = course_enrollment.academic_year_enrollment
        if year_enrollment:
            key = f'aye-{year_enrollment.pk}'
            if key not in enrollment_group_index:
                enrollment_group_index[key] = {
                    'dom_id': key,
                    'session_id': year_enrollment.academic_session_id,
                    'session_name': year_enrollment.academic_session.name if year_enrollment.academic_session else 'Academic session not specified',
                    'year_id': year_enrollment.year_of_study_id,
                    'year_label': year_enrollment.year_of_study.name if year_enrollment.year_of_study else 'Year not specified',
                    'year_level': year_enrollment.year_of_study.level if year_enrollment.year_of_study else None,
                    'semester_id': year_enrollment.semester_number_id,
                    'semester_label': year_enrollment.semester_number.name if year_enrollment.semester_number else str(course_enrollment.semester),
                    'status': year_enrollment.status,
                    'status_label': year_enrollment.get_status_display(),
                    'is_active': year_enrollment.status == AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
                    'courses': [],
                    'total_credits': 0,
                    'latest_date': year_enrollment.enrollment_date,
                    'fallback_year': False,
                }
        else:
            key = f'unassigned-{course_enrollment.semester_id}'
            if key not in enrollment_group_index:
                enrollment_group_index[key] = {
                    'dom_id': key,
                    'session_id': None,
                    'session_name': 'Academic session not specified',
                    'year_id': None,
                    'year_label': 'Year not specified',
                    'year_level': None,
                    'semester_id': course_enrollment.semester_id,
                    'semester_label': course_enrollment.semester.name if course_enrollment.semester else 'Semester not specified',
                    'status': 'active' if course_enrollment.is_active else 'completed',
                    'status_label': 'Active' if course_enrollment.is_active else 'Completed',
                    'is_active': course_enrollment.is_active,
                    'courses': [],
                    'total_credits': 0,
                    'latest_date': course_enrollment.enrollment_date,
                    'fallback_year': True,
                }
        group = enrollment_group_index[key]
        group['courses'].append(course_enrollment)
        group['total_credits'] += course_enrollment.course.credit_units or 0
        if course_enrollment.enrollment_date and (not group['latest_date'] or course_enrollment.enrollment_date > group['latest_date']):
            group['latest_date'] = course_enrollment.enrollment_date
        if not year_enrollment and course_enrollment.is_active:
            group['is_active'] = True
            group['status'] = 'active'
            group['status_label'] = 'Active'

    all_enrollment_groups = []
    for group in enrollment_group_index.values():
        if group['fallback_year']:
            course_years = {
                int(course_enrollment.course.level / 100)
                for course_enrollment in group['courses']
                if course_enrollment.course and course_enrollment.course.level
            }
            if len(course_years) == 1:
                group['year_label'] = f'Year {next(iter(course_years))}'

        passed_count = failed_count = pending_count = retake_count = 0
        for course_enrollment in group['courses']:
            result_info = result_status_by_course_semester.get(
                (course_enrollment.course_id, course_enrollment.semester_id),
                {'status_label': 'Pending', 'status_class': 'bg-secondary', 'grade': '', 'score': None},
            )
            course_enrollment.result_status_label = result_info['status_label']
            course_enrollment.result_status_class = result_info['status_class']
            course_enrollment.result_grade = result_info['grade']
            course_enrollment.result_score = result_info['score']
            if result_info['status_label'] == 'Passed':
                passed_count += 1
            elif result_info['status_label'] == 'Failed':
                failed_count += 1
            else:
                pending_count += 1
            if course_enrollment.is_retake:
                retake_count += 1

        group['passed_count'] = passed_count
        group['failed_count'] = failed_count
        group['pending_count'] = pending_count
        group['retake_count'] = retake_count
        group['course_count'] = len(group['courses'])
        group['available_courses'] = []

        if student.programme_id and group['session_id'] and group['year_id'] and group['semester_id']:
            eligible_courses = Course.objects.filter(
                programme=student.programme,
                semester_id=group['semester_id'],
                is_active=True,
            )
            if group['year_level']:
                level_courses = eligible_courses.filter(level=group['year_level'] * 100)
                if level_courses.exists():
                    eligible_courses = level_courses
            enrolled_course_ids = {course_enrollment.course_id for course_enrollment in group['courses']}
            group['available_courses'] = list(eligible_courses.exclude(pk__in=enrolled_course_ids).order_by('code'))

        all_enrollment_groups.append(group)

    all_enrollment_groups.sort(key=lambda group: group['latest_date'], reverse=True)
    enrollment_status_filter = request.GET.get('enrollment_status', 'all')
    valid_enrollment_statuses = {'all', *AcademicYearEnrollment.EnrollmentStatus.values}
    if enrollment_status_filter not in valid_enrollment_statuses:
        enrollment_status_filter = 'all'
    if enrollment_status_filter == 'all':
        enrollment_groups = all_enrollment_groups
    else:
        enrollment_groups = [group for group in all_enrollment_groups if group['status'] == enrollment_status_filter]

    has_active_enrollment_group = any(group['is_active'] for group in enrollment_groups)
    for index, group in enumerate(enrollment_groups):
        group['expanded'] = group['is_active'] or (not has_active_enrollment_group and index == 0)

    result_semester_filter = request.GET.get('result_semester', '').strip()
    transcript_results = results
    result_semester_label = ''
    if result_semester_filter.isdigit():
        transcript_results = results.filter(course_allocation__semester_id=int(result_semester_filter))
        result_semester = StudySemester.objects.filter(pk=int(result_semester_filter)).first()
        result_semester_label = result_semester.name if result_semester else ''
    else:
        result_semester_filter = ''

    published_results = results.filter(is_published=True)

    semester_options = []
    course_options = []
    grade_options = []
    seen_semesters = set()
    seen_courses = set()
    seen_grades = set()
    for result in published_results:
        semester = result.course_allocation.semester
        course = result.course_allocation.course
        if semester and semester.pk not in seen_semesters:
            seen_semesters.add(semester.pk)
            semester_options.append({'id': str(semester.pk), 'name': str(semester)})
        if course and course.pk not in seen_courses:
            seen_courses.add(course.pk)
            course_options.append({'id': str(course.pk), 'name': f'{course.code} — {course.title}'})
        if result.grade and result.grade not in seen_grades:
            seen_grades.add(result.grade)
            grade_options.append(result.grade)
    course_options.sort(key=lambda option: option['name'])
    grade_options.sort()

    performance_semester_filter = request.GET.get('semester', '').strip()
    performance_course_filter = request.GET.get('course', '').strip()
    performance_grade_filter = request.GET.get('grade', '').strip()
    valid_semester_ids = {option['id'] for option in semester_options}
    valid_course_ids = {option['id'] for option in course_options}
    if performance_semester_filter not in valid_semester_ids:
        performance_semester_filter = ''
    if performance_course_filter not in valid_course_ids:
        performance_course_filter = ''
    if performance_grade_filter not in grade_options:
        performance_grade_filter = ''

    filtered_performance_results = published_results
    if performance_semester_filter:
        filtered_performance_results = filtered_performance_results.filter(
            course_allocation__semester_id=performance_semester_filter
        )
    if performance_course_filter:
        filtered_performance_results = filtered_performance_results.filter(
            course_allocation__course_id=performance_course_filter
        )
    if performance_grade_filter:
        filtered_performance_results = filtered_performance_results.filter(
            grade=performance_grade_filter
        )

    performance_result_count = filtered_performance_results.count()
    performance_average = filtered_performance_results.aggregate(average=Avg('total_score'))['average'] or 0
    grade_distribution = list(
        filtered_performance_results.values('grade')
        .annotate(count=Count('id'))
        .order_by('-count', 'grade')
    )
    grade_total = sum(item['count'] for item in grade_distribution)
    for item in grade_distribution:
        item['label'] = item['grade'] or '—'
        item['percentage'] = round(item['count'] * 100 / grade_total) if grade_total else 0
    performance_results = filtered_performance_results[:8]
    score_band_distribution = [
        {'label': 'Excellent', 'range_label': '80-100', 'minimum': 80, 'count': 0, 'color': '#1e3a5f'},
        {'label': 'Very good', 'range_label': '75-79', 'minimum': 75, 'count': 0, 'color': '#2a5280'},
        {'label': 'Good', 'range_label': '70-74', 'minimum': 70, 'count': 0, 'color': '#2E7D32'},
        {'label': 'Credit', 'range_label': '65-69', 'minimum': 65, 'count': 0, 'color': '#0277BD'},
        {'label': 'Pass', 'range_label': '50-64', 'minimum': 50, 'count': 0, 'color': '#424242'},
        {'label': 'Weak pass', 'range_label': '45-49', 'minimum': 45, 'count': 0, 'color': '#F57C00'},
        {'label': 'Fail', 'range_label': '0-44', 'minimum': 0, 'count': 0, 'color': '#C62828'},
    ]
    for result in filtered_performance_results:
        if result.total_score is None:
            continue
        score = float(result.total_score)
        for band in score_band_distribution:
            if score >= band['minimum']:
                band['count'] += 1
                break
    year_enrollments = (
        AcademicYearEnrollment.objects
        .filter(student=student)
        .select_related('academic_session', 'semester')
        .order_by('-academic_session__name', 'year_of_study', 'semester_number')
    )
    attendance_records = Attendance.objects.filter(student=student)
    attendance_summary = attendance_records.aggregate(
        total=Count('id'),
        present=Count('id', filter=Q(is_present=True)),
        absent=Count('id', filter=Q(is_present=False)),
        late=Count('id', filter=Q(remarks__icontains='late')),
    )
    attendance_summary['rate'] = round(
        attendance_summary['present'] * 100 / attendance_summary['total']
    ) if attendance_summary['total'] else 0
    attendance = (
        attendance_records
        .select_related('course_allocation__course')
        .order_by('-date')[:50]
    )
    documents = (
        Document.objects
        .filter(student=student)
        .order_by('-uploaded_at')
    )

    try:
        from library.models import Borrowing
        borrowing_records = (
            Borrowing.objects
            .filter(borrower=student.user)
            .select_related('book')
            .order_by('-borrow_date')[:50]
        )
    except Exception:
        borrowing_records = []

    try:
        from hostel.models import RoomAllocation
        room_allocations = (
            RoomAllocation.objects
            .filter(student=student)
            .select_related('room__hostel', 'session')
            .order_by('-allocation_date')
        )
    except Exception:
        room_allocations = []

    # Finance
    try:
        from finance.models import Invoice, Payment
        invoices = Invoice.objects.filter(student=student).select_related('session').order_by('-issued_date')
        payments = Payment.objects.filter(invoice__student=student).order_by('-payment_date')[:10]
        total_billed = sum(inv.total_amount for inv in invoices)
        total_paid = sum(inv.amount_paid for inv in invoices)
        total_balance = sum(inv.balance for inv in invoices)
    except Exception:
        invoices, payments = [], []
        total_billed = total_paid = total_balance = 0


    cgpa = student.calculate_cgpa()
    graduation = student.check_graduation_eligibility()
    student_age = None
    if student.user.date_of_birth:
        today = timezone.localdate()
        dob = student.user.date_of_birth
        student_age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))

    whatsapp_number = ''.join(ch for ch in (student.user.phone_number or '') if ch.isdigit())
    whatsapp_link = f'https://wa.me/{whatsapp_number}' if whatsapp_number else ''

    valid_profile_tabs = {
        'overview', 'personal', 'enrollments', 'results', 'finance',
        'attendance', 'medical', 'library', 'hostel', 'documents', 'discipline',
        'activities',
    }
    active_tab = request.GET.get('tab', 'overview')
    if active_tab == 'guardians':
        active_tab = 'personal'
    if active_tab not in valid_profile_tabs:
        active_tab = 'overview'

    return render(request, 'students/student_detail.html', {
        'student': student,
        'enrollments': enrollments,
        'enrollment_groups': enrollment_groups,
        'enrollment_status_filter': enrollment_status_filter,
        'enrollment_status_choices': AcademicYearEnrollment.EnrollmentStatus.choices,
        'result_semester_filter': result_semester_filter,
        'result_semester_label': result_semester_label,
        'results': transcript_results,
        'performance_results': performance_results,
        'performance_result_count': performance_result_count,
        'performance_average': performance_average,
        'grade_distribution': grade_distribution,
        'score_band_distribution': score_band_distribution,
        'semester_options': semester_options,
        'course_options': course_options,
        'grade_options': grade_options,
        'performance_semester_filter': performance_semester_filter,
        'performance_course_filter': performance_course_filter,
        'performance_grade_filter': performance_grade_filter,
        'attendance_summary': attendance_summary,
        'year_enrollments': year_enrollments,
        'attendance': attendance,
        'documents': documents,
        'borrowing_records': borrowing_records,
        'room_allocations': room_allocations,
        'invoices': invoices,
        'payments': payments,
        'total_billed': total_billed,
        'total_paid': total_paid,
        'total_balance': total_balance,
        'cgpa': cgpa,
        'graduation': graduation,
        'student_qr_code': make_student_qr_code_base64(student.student_id),
        'student_age': student_age,
        'whatsapp_link': whatsapp_link,
        'active_tab': active_tab,
    })


@login_required
def student_id_card(request, pk):
    student = get_object_or_404(
        Student.objects.select_related(
            'user', 'programme', 'current_year', 'current_semester_number', 'intake'
        ),
        pk=pk
    )
    if not user_can_view_student_profile(request.user, student):
        messages.error(request, 'You do not have permission to print this student ID card.')
        return redirect('accounts:dashboard')

    active_year_enrollment = (
        AcademicYearEnrollment.objects
        .filter(student=student, status=AcademicYearEnrollment.EnrollmentStatus.ACTIVE)
        .select_related('academic_session', 'year_of_study', 'semester_number')
        .first()
    )
    year_label = ''
    semester_label = ''
    session_label = ''
    if active_year_enrollment:
        year_label = active_year_enrollment.year_of_study.name if active_year_enrollment.year_of_study else ''
        semester_label = active_year_enrollment.semester_number.name if active_year_enrollment.semester_number else ''
        session_label = active_year_enrollment.academic_session.name if active_year_enrollment.academic_session else ''
    if not year_label and student.current_year:
        year_label = student.current_year.name
    if not semester_label and student.current_semester_number:
        semester_label = student.current_semester_number.name

    enrollment_label = ' · '.join(part for part in [year_label, semester_label] if part) or 'Not assigned'

    return render(request, 'students/student_id_card.html', {
        'student': student,
        'student_qr_code': make_student_qr_code_base64(student.student_id),
        'enrollment_label': enrollment_label,
        'session_label': session_label,
    })


@login_required
@role_required(['admin', 'registrar'])
def student_enroll_semester(request, pk):
    student = get_object_or_404(Student.objects.select_related('programme'), pk=pk)

    if request.method == 'POST':
        session_id = request.POST.get('academic_session')
        year_id = request.POST.get('year_of_study')
        semester_id = request.POST.get('semester_number')

        if not session_id or not year_id or not semester_id:
            return JsonResponse({'success': False, 'message': 'Please select session, year and semester.'})

        academic_session = get_object_or_404(AcademicSession, pk=session_id)
        year_of_study = get_object_or_404(StudyYear, pk=year_id)
        semester_number = get_object_or_404(StudySemester, pk=semester_id)

        if not student.programme:
            return JsonResponse({'success': False, 'message': 'Student does not have an assigned programme.'})

        course_level = year_of_study.level * 100
        courses = Course.objects.filter(
            programme=student.programme,
            semester=semester_number,
            level=course_level,
            is_active=True
        ).distinct()

        if not courses.exists():
            # Fallback to all courses for the programme and semester if level-specific courses are unavailable
            courses = Course.objects.filter(
                programme=student.programme,
                semester=semester_number,
                is_active=True
            ).distinct()

        selected_course_ids = []
        for raw_course_id in dict.fromkeys(request.POST.getlist('course_ids')):
            try:
                selected_course_ids.append(int(raw_course_id))
            except (TypeError, ValueError):
                return JsonResponse({'success': False, 'message': 'Invalid course selection.'}, status=400)
        if selected_course_ids:
            courses = courses.filter(pk__in=selected_course_ids)
            if courses.count() != len(selected_course_ids):
                return JsonResponse({'success': False, 'message': 'One or more selected courses are not available for this year and semester.'}, status=400)

        year_enrollment, created = AcademicYearEnrollment.objects.get_or_create(
            student=student,
            academic_session=academic_session,
            year_of_study=year_of_study,
            semester_number=semester_number,
            defaults={
                'status': AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
                'enrolled_by': request.user
            }
        )

        if not created and year_enrollment.status != AcademicYearEnrollment.EnrollmentStatus.ACTIVE:
            year_enrollment.status = AcademicYearEnrollment.EnrollmentStatus.ACTIVE
            year_enrollment.enrolled_by = request.user
            year_enrollment.save()
        else:
            year_enrollment.save()

        AcademicYearEnrollment.objects.filter(
            student=student,
            status=AcademicYearEnrollment.EnrollmentStatus.ACTIVE
        ).exclude(pk=year_enrollment.pk).update(status=AcademicYearEnrollment.EnrollmentStatus.COMPLETED)

        if student.current_year_id != year_of_study.id or student.current_semester_number_id != semester_number.id:
            student.current_year = year_of_study
            student.current_semester_number = semester_number
            student.save(update_fields=['current_year', 'current_semester_number'])

        created_count = 0
        for course in courses:
            enrollment, new = Enrollment.objects.get_or_create(
                student=student,
                course=course,
                semester=semester_number,
                defaults={
                    'academic_year_enrollment': year_enrollment,
                    'is_retake': False
                }
            )
            if not new and not enrollment.academic_year_enrollment_id:
                enrollment.academic_year_enrollment = year_enrollment
                enrollment.save(update_fields=['academic_year_enrollment'])
            if new:
                created_count += 1

        # Assign and invoice all mandatory semester-payable fees for this session and semester.
        from finance.models import FeeStructure, Invoice, InvoiceItem, StudentFee

        applicable_fees = FeeStructure.objects.filter(
            session=academic_session,
            is_mandatory=True
        )

        fee_items = []
        for fee in applicable_fees:
            if not fee.applies_to_student(student, semester=semester_number):
                continue

            if fee.frequency == FeeStructure.Frequency.PER_SEMESTER:
                fee_items.append(fee)
            elif fee.frequency == FeeStructure.Frequency.PER_YEAR:
                if semester_number.name.lower() in ['semester 1', 'sem 1', '1']:
                    fee_items.append(fee)
            elif fee.frequency == FeeStructure.Frequency.MONTHLY:
                fee_items.append(fee)
            elif fee.frequency == FeeStructure.Frequency.ONCE:
                already_billed = InvoiceItem.objects.filter(
                    fee_structure=fee,
                    invoice__student=student
                ).exists()
                if not already_billed:
                    fee_items.append(fee)
            elif fee.frequency == FeeStructure.Frequency.GRADUATION:
                if year_of_study.name.lower() in ['year 4', 'year 5', 'final', '4', '5']:
                    fee_items.append(fee)

        # Individual course additions to an existing enrollment must not rebill semester fees.
        if selected_course_ids:
            fee_items = []

        # Create fee assignments and invoice line items.
        if fee_items:
            for fee in fee_items:
                StudentFee.objects.get_or_create(
                    student=student,
                    fee_structure=fee,
                    session=academic_session,
                    defaults={'is_active': True}
                )

            total_fee_amount = sum(fee.amount for fee in fee_items)

            existing_invoice = Invoice.objects.filter(
                student=student,
                session=academic_session,
                semester=semester_number,
                status__in=[Invoice.Status.PENDING, Invoice.Status.PARTIALLY_PAID]
            ).first()

            if existing_invoice:
                existing_invoice.items.all().delete()
                for fee in fee_items:
                    InvoiceItem.objects.create(
                        invoice=existing_invoice,
                        fee_structure=fee,
                        description=f'{fee.name} ({fee.get_frequency_display()})',
                        amount=fee.amount
                    )
                existing_invoice.total_amount = total_fee_amount
                existing_invoice.balance = total_fee_amount - existing_invoice.amount_paid
                existing_invoice.save()
            else:
                invoice = Invoice.objects.create(
                    student=student,
                    session=academic_session,
                    semester=semester_number,
                    total_amount=total_fee_amount,
                    balance=total_fee_amount,
                    due_date=timezone.now() + timezone.timedelta(days=30),
                    created_by=request.user
                )
                for fee in fee_items:
                    InvoiceItem.objects.create(
                        invoice=invoice,
                        fee_structure=fee,
                        description=f'{fee.name} ({fee.get_frequency_display()})',
                        amount=fee.amount
                    )

        return JsonResponse({
            'success': True,
            'message': f'{created_count} course(s) enrolled successfully.',
            'refresh': True
        })

    sessions = AcademicSession.objects.all()
    years = StudyYear.objects.all()
    semesters = StudySemester.objects.all()
    active_year_enrollment = (
        AcademicYearEnrollment.objects
        .filter(student=student, status=AcademicYearEnrollment.EnrollmentStatus.ACTIVE)
        .select_related('academic_session', 'year_of_study', 'semester_number')
        .first()
    )
    if active_year_enrollment:
        current_enrollment_label = ' · '.join(
            part for part in [
                active_year_enrollment.year_of_study.name if active_year_enrollment.year_of_study else '',
                active_year_enrollment.semester_number.name if active_year_enrollment.semester_number else '',
                active_year_enrollment.academic_session.name if active_year_enrollment.academic_session else '',
            ] if part
        )
    elif student.current_year or student.current_semester_number:
        current_enrollment_label = ' · '.join(
            part for part in [
                student.current_year.name if student.current_year else '',
                student.current_semester_number.name if student.current_semester_number else '',
            ] if part
        )
    else:
        current_enrollment_label = 'No active enrollment'

    return render(request, 'students/student_enroll_semester_fragment.html', {
        'student': student,
        'sessions': sessions,
        'years': years,
        'semesters': semesters,
        'current_enrollment_label': current_enrollment_label,
    })


@login_required
def my_courses(request):
    """Student's enrolled courses view."""
    try:
        student = Student.objects.get(user=request.user)
        enrollments = Enrollment.objects.filter(
            student=student
        ).select_related('course', 'semester')
        current_semester = student.current_semester_number
        current_enrollments = enrollments.filter(semester=current_semester) if current_semester else enrollments
    except Student.DoesNotExist:
        student = None
        enrollments = Enrollment.objects.none()
        current_enrollments = Enrollment.objects.none()
        current_semester = None

    return render(request, 'students/my_courses.html', {
        'student': student,
        'enrollments': enrollments,
        'current_enrollments': current_enrollments,
        'current_semester': current_semester,
    })


@login_required
def my_results(request):
    """Student's academic results and transcript."""
    try:
        student = Student.objects.get(user=request.user)
        from academics.models import StudentResult
        results = StudentResult.objects.filter(
            student=student, is_published=True
        ).select_related('course_allocation__course', 'course_allocation__semester')
        cgpa = student.calculate_cgpa()
    except Student.DoesNotExist:
        student = None
        results = []
        cgpa = 0

    return render(request, 'students/my_results.html', {
        'student': student,
        'results': results,
        'cgpa': cgpa,
    })


@login_required
def course_registration(request):
    """Course registration for students."""
    from django.http import JsonResponse
    try:
        student = Student.objects.get(user=request.user)
    except Student.DoesNotExist:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'message': 'Student profile not found.'})
        messages.error(request, 'Student profile not found.')
        return redirect('accounts:dashboard')

    from academics.models import Course, StudySemester, StudentResult
    current_semester = student.current_semester_number

    available_courses = Course.objects.filter(
        programme__in=[student.programme],
        is_active=True
    ) if student.programme else Course.objects.none()
    enrolled_ids = Enrollment.objects.filter(
        student=student, semester=current_semester
    ).values_list('course_id', flat=True) if current_semester else []
    
    # Find courses the student has failed (grade_point < 1.0) - eligible for retake
    failed_course_ids = StudentResult.objects.filter(
        student=student, is_published=True, grade_point__lt=1.0
    ).values_list('course_allocation__course_id', flat=True)

    if request.method == 'POST':
        action = request.POST.get('action')
        course_ids = request.POST.getlist('courses')
        retake_ids = request.POST.getlist('retakes')
        sem_id = request.POST.get('semester')
        if not sem_id:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'message': 'Please select a semester.'})
            messages.error(request, 'Please select a semester.')
        else:
            sem = get_object_or_404(StudySemester, pk=sem_id)
            programme_courses = Course.objects.filter(
                programme=student.programme,
                is_active=True,
                semester=sem,
            ) if student.programme else Course.objects.none()
            failed_ids = set(failed_course_ids)
            passed_course_ids = set(StudentResult.objects.filter(
                student=student,
                is_published=True,
                grade_point__gte=1.0,
            ).values_list('course_allocation__course_id', flat=True))

            active_year_enrollment = AcademicYearEnrollment.objects.filter(
                student=student,
                status=AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
            ).first()
            year_enrollment = None
            if active_year_enrollment and active_year_enrollment.semester_number_id == sem.id:
                year_enrollment = active_year_enrollment
            else:
                current_session = AcademicSession.objects.filter(is_current=True).first()
                year_of_study = student.current_year
                if not year_of_study:
                    first_course = programme_courses.first()
                    if first_course and first_course.level:
                        year_of_study = StudyYear.objects.filter(level=max(1, int(first_course.level / 100))).first()
                if current_session and year_of_study:
                    year_enrollment, _year_enrollment_created = AcademicYearEnrollment.objects.get_or_create(
                        student=student,
                        academic_session=current_session,
                        year_of_study=year_of_study,
                        semester_number=sem,
                        defaults={
                            'status': AcademicYearEnrollment.EnrollmentStatus.ACTIVE,
                            'enrolled_by': request.user,
                        }
                    )
                    if year_enrollment.status != AcademicYearEnrollment.EnrollmentStatus.ACTIVE:
                        year_enrollment.status = AcademicYearEnrollment.EnrollmentStatus.ACTIVE
                        year_enrollment.enrolled_by = request.user
                        year_enrollment.save()
                if not year_enrollment:
                    year_enrollment = AcademicYearEnrollment.objects.filter(
                        student=student,
                        semester_number=sem,
                    ).order_by('-enrollment_date').first()
            if action == 'enroll_semester':
                semester_courses = programme_courses
                error = _course_registration_error(
                    student, semester_courses, sem, passed_course_ids, failed_ids
                )
                if error:
                    return JsonResponse({'success': False, 'message': error}, status=400)
                created = 0
                for course in semester_courses:
                    enrollment, new = Enrollment.objects.get_or_create(
                        student=student,
                        course=course,
                        semester=sem,
                        defaults={
                            'academic_year_enrollment': year_enrollment,
                            'is_retake': course.id in failed_course_ids,
                        }
                    )
                    if not new and year_enrollment and not enrollment.academic_year_enrollment_id:
                        enrollment.academic_year_enrollment = year_enrollment
                        enrollment.save(update_fields=['academic_year_enrollment'])
                    if new:
                        created += 1
                message = f'{created} semester course(s) enrolled successfully.'
            else:
                if not course_ids:
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return JsonResponse({'success': False, 'message': 'Select at least one course.'})
                    messages.error(request, 'Select at least one course.')
                    return redirect('students:course_registration')
                course_ids = list(dict.fromkeys(course_ids))
                selected_courses = list(programme_courses.filter(pk__in=course_ids))
                if len(selected_courses) != len(course_ids):
                    return JsonResponse({'success': False, 'message': 'One or more selected courses are not available for this programme and semester.'}, status=400)
                if not set(retake_ids).issubset(set(course_ids)) or not set(retake_ids).issubset({str(pk) for pk in failed_ids}):
                    return JsonResponse({'success': False, 'message': 'Only previously failed courses can be marked as retakes.'}, status=400)
                error = _course_registration_error(
                    student, selected_courses, sem, passed_course_ids, failed_ids
                )
                if error:
                    return JsonResponse({'success': False, 'message': error}, status=400)
                created = 0
                for course_id in course_ids:
                    is_retake = str(course_id) in retake_ids
                    enrollment, new = Enrollment.objects.get_or_create(
                        student=student,
                        course_id=course_id,
                        semester=sem,
                        defaults={
                            'academic_year_enrollment': year_enrollment,
                            'is_retake': is_retake,
                        }
                    )
                    if not new and year_enrollment and not enrollment.academic_year_enrollment_id:
                        enrollment.academic_year_enrollment = year_enrollment
                        enrollment.save(update_fields=['academic_year_enrollment'])
                    if new:
                        created += 1
                message = f'{created} course(s) registered successfully.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': True,
                    'message': message,
                    'redirect': '/students/my-courses/'
                })
            messages.success(request, message)
            return redirect('students:my_courses')

    semesters = StudySemester.objects.all()

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render(request, 'students/course_registration_fragment.html', {
            'student': student,
            'available_courses': available_courses,
            'enrolled_ids': list(enrolled_ids),
            'failed_course_ids': list(failed_course_ids),
            'semester': current_semester,
            'semesters': semesters,
        })

    return render(request, 'students/course_registration.html', {
        'student': student,
        'available_courses': available_courses,
        'enrolled_ids': list(enrolled_ids),
        'failed_course_ids': list(failed_course_ids),
        'semester': current_semester,
        'semesters': semesters,
    })


def _course_registration_error(student, courses, semester, passed_course_ids, failed_course_ids):
    courses = list(courses)
    for course in courses:
        unmet = course.prerequisites.exclude(pk__in=passed_course_ids)
        if unmet.exists():
            return f'Complete prerequisite courses for {course.code} before registering.'
        enrolled_count = Enrollment.objects.filter(course=course, semester=semester, is_active=True).count()
        already_enrolled = Enrollment.objects.filter(
            student=student, course=course, semester=semester, is_active=True
        ).exists()
        if not already_enrolled and enrolled_count >= course.max_students:
            return f'{course.code} has reached its enrollment capacity.'
    current_credits = Enrollment.objects.filter(
        student=student,
        semester=semester,
        is_active=True,
    ).aggregate(total=Sum('course__credit_units'))['total'] or 0
    requested_credits = sum(
        course.credit_units
        for course in courses
        if not Enrollment.objects.filter(
            student=student,
            course=course,
            semester=semester,
            is_active=True,
        ).exists()
    )
    if current_credits + requested_credits > settings.MAX_CREDITS_PER_SEMESTER:
        return f'Registration exceeds the {settings.MAX_CREDITS_PER_SEMESTER}-credit semester limit.'
    return None


@login_required
@role_required(['admin', 'registrar'])
def admission_list(request):
    applications = AdmissionApplication.objects.select_related('programme_applied', 'session').all()
    status_filter = request.GET.get('status')
    search = request.GET.get('search', '').strip()
    if status_filter:
        applications = applications.filter(status=status_filter)
    if search:
        applications = applications.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(email__icontains=search)
        )
    from ums_core.pagination import paginate_list
    page_obj, per_page, query_params = paginate_list(request, applications)
    return render(request, 'students/admission_list.html', {
        'applications': page_obj,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'statuses': AdmissionApplication.Status.choices,
        'search': search,
        'status_filter': status_filter,
        'directory_stats': [
            {'label': 'Applications', 'value': applications.count(), 'icon': 'bi-file-earmark-text', 'color': 'stat-blue', 'note': 'In current filter'},
            {'label': 'Submitted', 'value': applications.filter(status='submitted').count(), 'icon': 'bi-inbox', 'color': 'stat-purple', 'note': 'Awaiting review'},
            {'label': 'Accepted', 'value': applications.filter(status='accepted').count(), 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Admitted'},
            {'label': 'Rejected', 'value': applications.filter(status='rejected').count(), 'icon': 'bi-x-circle', 'color': 'stat-pink', 'note': 'Not admitted'},
            {'label': 'Waitlisted', 'value': applications.filter(status='waitlisted').count(), 'icon': 'bi-hourglass-split', 'color': 'stat-orange', 'note': 'On hold'},
        ],
        'recent_items': AdmissionApplication.objects.order_by('-pk')[:5],
    })


@login_required
@role_required(['admin', 'registrar'])
def admission_review(request, pk):
    application = get_object_or_404(AdmissionApplication, pk=pk)
    if request.method == 'POST':
        from django.utils import timezone
        action = request.POST.get('action')
        application.reviewed_by = request.user
        application.remarks = request.POST.get('remarks', application.remarks)
        if action == 'accept':
            application.status = AdmissionApplication.Status.ACCEPTED
            application.decision_date = timezone.now()
            messages.success(request, 'Application accepted.')
        elif action == 'reject':
            application.status = AdmissionApplication.Status.REJECTED
            application.decision_date = timezone.now()
            messages.info(request, 'Application rejected.')
        elif action == 'under_review':
            application.status = AdmissionApplication.Status.UNDER_REVIEW
            messages.info(request, 'Application marked as under review.')
        elif action == 'waitlist':
            application.status = AdmissionApplication.Status.WAITLISTED
            application.decision_date = timezone.now()
            messages.info(request, 'Application waitlisted.')
        application.save()
        return redirect('students:admission_review', pk=application.pk)

    return render(request, 'students/admission_review.html', {'application': application})


from django.contrib.auth import get_user_model
from academics.models import Programme, StudyYear, StudySemester, Intake

User = get_user_model()


@login_required
@role_required(['admin', 'registrar'])
def student_create(request):
    """Create a new student with user account."""
    programmes = Programme.objects.filter(is_active=True)
    study_years = StudyYear.objects.all()
    study_semesters = StudySemester.objects.all()
    intakes = Intake.objects.all()

    if request.method == 'POST':
        # User fields
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        email = request.POST.get('email')
        phone = request.POST.get('phone', '') or ''

        # Student fields
        student_id = request.POST.get('student_id')
        programme_id = request.POST.get('programme')
        current_year_id = request.POST.get('current_year')
        current_semester_id = request.POST.get('current_semester')
        intake_id = request.POST.get('intake')
        status = request.POST.get('status', 'active')
        profile_picture = request.FILES.get('profile_picture')

        errors = {}
        if profile_picture:
            try:
                validate_profile_picture(profile_picture)
            except ValidationError as exc:
                errors['profile_picture'] = exc.messages

        # Validation
        if not first_name:
            errors['first_name'] = ['First name is required.']
        if not last_name:
            errors['last_name'] = ['Last name is required.']
        if not email:
            errors['email'] = ['Email is required.']
        if not student_id:
            errors['student_id'] = ['Student ID is required.']
        elif Student.objects.filter(student_id=student_id).exists():
            errors['student_id'] = ['Student ID already exists.']

        if User.objects.filter(email=email).exists():
            errors['email'] = ['Email already registered.']

        if errors:
            return JsonResponse({'success': False, 'errors': errors})

        try:
            username = email.split('@')[0] + str(User.objects.count() + 1)
            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=phone or '',
                    role='student',
                    password=student_id,
                    profile_picture=profile_picture
                )
                student = Student.objects.create(
                    user=user,
                    student_id=student_id,
                    programme_id=programme_id or None,
                    current_year_id=current_year_id or None,
                    current_semester_number_id=current_semester_id or None,
                    intake_id=intake_id or None,
                    status=status
                )

            return JsonResponse({
                'success': True,
                'message': f'Student {student_id} created successfully.',
                'student_id': student.id,
                'student_number': student.student_id,
            })

        except Exception as e:
            return JsonResponse({'success': False, 'errors': {'__all__': [str(e)]}})

    context = {
        'programmes': programmes,
        'study_years': study_years,
        'study_semesters': study_semesters,
        'intakes': intakes,
    }
    if request.GET.get('fragment') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        html = render_to_string('students/student_create_form.html', context, request=request)
        return JsonResponse({'html': html})
    return render(request, 'students/student_create.html', context)
