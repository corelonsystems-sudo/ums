import base64
from decimal import Decimal
from io import BytesIO

import qrcode
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from accounts.decorators import role_required
from .models import StaffProfile, StaffPerformance
from ums_core.pagination import paginate_list
from django.http import JsonResponse
from django.contrib.auth import get_user_model
from .forms import StaffCreateForm
from django.template.loader import render_to_string
from django.db.models import Q, Count, Avg


def make_staff_qr_code_base64(staff_id):
    qr_image = qrcode.make(staff_id)
    qr_buffer = BytesIO()
    qr_image.save(qr_buffer, format='PNG')
    return base64.b64encode(qr_buffer.getvalue()).decode('ascii')

User = get_user_model()


@login_required
@role_required(['admin', 'registrar'])
def staff_list(request):
    staff = StaffProfile.objects.select_related('user', 'department').all()
    if request.user.is_department_head:
        from academics.models import Department
        dept = Department.objects.filter(head_of_department=request.user).first()
        staff = staff.filter(department=dept) if dept else staff.none()

    scoped_staff = staff
    search = request.GET.get('search', '').strip()
    dept_filter = request.GET.get('department')
    type_filter = request.GET.get('staff_type')
    if search:
        staff = staff.filter(
            Q(staff_id__icontains=search) |
            Q(user__first_name__icontains=search) |
            Q(user__last_name__icontains=search) |
            Q(user__email__icontains=search)
        )
    if dept_filter:
        staff = staff.filter(department_id=dept_filter)
    if type_filter:
        staff = staff.filter(staff_type=type_filter)

    from academics.models import Department
    departments = Department.objects.all()
    summary = scoped_staff.aggregate(
        total=Count('id'),
        active=Count('id', filter=Q(is_active=True)),
        academic=Count('id', filter=Q(staff_type='academic')),
        non_academic=Count('id', filter=Q(staff_type='non_academic')),
        administrative=Count('id', filter=Q(staff_type='administrative')),
    )
    summary['departments'] = scoped_staff.exclude(department__isnull=True).values('department').distinct().count()
    page_obj, per_page, query_params = paginate_list(request, staff.order_by('staff_id'))
    return render(request, 'staff/staff_list.html', {
        'staff_members': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'departments': departments,
        'staff_types': StaffProfile.StaffType.choices,
        'summary': summary,
        'recent_staff': scoped_staff.order_by('-created_at')[:5],
        'search': search,
        'department_filter': dept_filter or '',
        'type_filter': type_filter or '',
    })


@login_required
def staff_detail(request, pk):
    staff_member = get_object_or_404(StaffProfile.objects.select_related('user', 'department'), pk=pk)
    if request.user.is_department_head:
        from academics.models import Department
        dept = Department.objects.filter(head_of_department=request.user).first()
        if not dept or staff_member.department != dept:
            messages.error(request, 'You do not have permission to view this staff member.')
            return redirect('accounts:dashboard')

    from academics.models import CourseAllocation, StudySemester

    allocations = CourseAllocation.objects.filter(
        lecturer=staff_member
    ).select_related('course', 'semester').order_by('semester__number', 'course__code')

    allocation_semester_filter = request.GET.get('semester', '').strip()
    allocation_status_filter = request.GET.get('allocation_status', 'all').strip() or 'all'
    if allocation_status_filter not in {'all', 'active', 'past'}:
        allocation_status_filter = 'all'

    filtered_allocations = allocations
    if allocation_semester_filter.isdigit():
        filtered_allocations = filtered_allocations.filter(semester_id=int(allocation_semester_filter))
    else:
        allocation_semester_filter = ''
    if allocation_status_filter == 'active':
        filtered_allocations = filtered_allocations.filter(is_active=True)
    elif allocation_status_filter == 'past':
        filtered_allocations = filtered_allocations.filter(is_active=False)

    active_allocations = allocations.filter(is_active=True)
    active_course_count = active_allocations.values('course_id').distinct().count()
    active_credit_units = sum(allocation.course.credit_units for allocation in active_allocations)

    semester_options = StudySemester.objects.filter(
        allocations__lecturer=staff_member
    ).distinct().order_by('number')

    grouped_allocations = {}
    for allocation in allocations:
        semester = allocation.semester
        group = grouped_allocations.setdefault(semester.pk, {
            'semester': semester,
            'dom_id': f'allocation-group-{semester.pk}',
            'allocations': [],
            'course_count': 0,
            'total_credits': 0,
            'active_count': 0,
            'past_count': 0,
            'is_current': semester.is_current,
            'expanded': False,
        })
        group['allocations'].append(allocation)
        group['course_count'] += 1
        group['total_credits'] += allocation.course.credit_units
        if allocation.is_active:
            group['active_count'] += 1
        else:
            group['past_count'] += 1

    allocation_groups = sorted(
        grouped_allocations.values(),
        key=lambda group: (not group['is_current'], -group['semester'].number),
    )
    expanded_group = next((group for group in allocation_groups if group['is_current']), None)
    if expanded_group is None and allocation_groups:
        expanded_group = allocation_groups[0]
    if expanded_group:
        expanded_group['expanded'] = True

    performances = StaffPerformance.objects.filter(staff=staff_member).select_related('semester')
    performance_average = performances.aggregate(average=Avg('overall_rating'))['average'] or 0

    payrolls = list(staff_member.payrolls.order_by('-month'))
    for payroll in payrolls:
        payroll.total_allowances = (
            payroll.housing_allowance + payroll.transport_allowance + payroll.other_allowances
        )
        payroll.total_deductions = (
            payroll.tax_deduction + payroll.nssf_deduction + payroll.other_deductions
        )
    total_net_pay = sum(
        (payroll.net_pay for payroll in payrolls if payroll.status == 'paid'),
        Decimal('0'),
    )
    latest_payroll = payrolls[0] if payrolls else None

    leave_requests = list(staff_member.leave_requests.select_related('leave_type').order_by('-applied_at'))
    pending_leave_count = sum(1 for leave in leave_requests if leave.status == 'pending')
    approved_leave_count = sum(1 for leave in leave_requests if leave.status == 'approved')
    approved_leave_days = sum(leave.days_requested for leave in leave_requests if leave.status == 'approved')

    documents = staff_member.documents.filter(owner_type='staff')

    whatsapp_number = ''.join(ch for ch in (staff_member.user.phone_number or '') if ch.isdigit())
    whatsapp_link = f'https://wa.me/{whatsapp_number}' if whatsapp_number else ''

    valid_profile_tabs = {'overview', 'personal', 'courses', 'performance', 'payroll', 'leave', 'documents'}
    active_tab = request.GET.get('tab', 'overview')
    if active_tab not in valid_profile_tabs:
        active_tab = 'overview'

    return render(request, 'staff/staff_detail.html', {
        'staff_member': staff_member,
        'allocations': allocations,
        'overview_allocations': filtered_allocations[:6],
        'filtered_allocations_count': filtered_allocations.count(),
        'allocation_groups': allocation_groups,
        'semester_options': semester_options,
        'allocation_semester_filter': allocation_semester_filter,
        'allocation_status_filter': allocation_status_filter,
        'active_course_count': active_course_count,
        'active_credit_units': active_credit_units,
        'performances': performances,
        'performance_average': performance_average,
        'payrolls': payrolls,
        'payroll_record_count': len(payrolls),
        'total_net_pay': total_net_pay,
        'latest_payroll': latest_payroll,
        'leave_requests': leave_requests,
        'leave_record_count': len(leave_requests),
        'pending_leave_count': pending_leave_count,
        'approved_leave_count': approved_leave_count,
        'approved_leave_days': approved_leave_days,
        'documents': documents,
        'staff_qr_code': make_staff_qr_code_base64(staff_member.staff_id),
        'whatsapp_link': whatsapp_link,
        'active_tab': active_tab,
    })


@login_required
def staff_id_card(request, pk):
    staff_member = get_object_or_404(StaffProfile.objects.select_related('user', 'department'), pk=pk)
    if request.user.is_department_head:
        from academics.models import Department
        dept = Department.objects.filter(head_of_department=request.user).first()
        if not dept or staff_member.department != dept:
            messages.error(request, 'You do not have permission to view this staff member.')
            return redirect('accounts:dashboard')
    return render(request, 'staff/staff_id_card.html', {
        'staff_member': staff_member,
        'staff_qr_code': make_staff_qr_code_base64(staff_member.staff_id),
    })


@login_required
def my_courses(request):
    """Lecturer's allocated courses."""
    try:
        staff = StaffProfile.objects.get(user=request.user)
        from academics.models import CourseAllocation
        allocations = CourseAllocation.objects.filter(
            lecturer=staff, is_active=True
        ).select_related('course', 'semester')
        current_allocations = allocations
    except StaffProfile.DoesNotExist:
        staff = None
        allocations = []
        current_allocations = []

    return render(request, 'staff/my_courses.html', {
        'staff': staff,
        'allocations': allocations,
        'current_allocations': current_allocations,
    })


@login_required
def my_payroll(request):
    staff = get_object_or_404(StaffProfile, user=request.user, is_active=True)
    payrolls = staff.payrolls.order_by('-month')
    return render(request, 'staff/my_payroll.html', {'staff': staff, 'payrolls': payrolls})


@login_required
def my_leave(request):
    staff = get_object_or_404(StaffProfile, user=request.user, is_active=True)
    leave_requests = staff.leave_requests.select_related('leave_type').order_by('-applied_at')
    return render(request, 'staff/my_leave.html', {'staff': staff, 'leave_requests': leave_requests})


@login_required
@role_required(['admin'])
def workload_overview(request):
    """Overview of staff workload distribution."""
    staff_members = StaffProfile.objects.filter(
        staff_type='academic', is_active=True
    ).select_related('user', 'department')
    page_obj, per_page, query_params = paginate_list(request, staff_members.order_by('user__first_name', 'user__last_name'))
    return render(request, 'staff/workload_overview.html', {
        'directory_stats': [
            {'label': 'Academic Staff', 'value': staff_members.count(), 'icon': 'bi-person-badge', 'color': 'stat-blue', 'note': 'Active teaching staff'},
        ],
        'recent_items': StaffProfile.objects.order_by('-pk')[:5],

        'staff_members': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
    })


@login_required
@role_required(['admin', 'registrar'])
def staff_create_ajax(request):
    if request.method == 'POST':
        form = StaffCreateForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            # create user with unusable password
            user = User.objects.create(
                username=data['username'],
                email=data.get('email') or '',
                first_name=data['first_name'],
                last_name=data['last_name'],
                role='lecturer'
            )
            user.set_unusable_password()
            user.save()

            staff = StaffProfile.objects.create(
                user=user,
                staff_id=data['staff_id'],
                department=data.get('department'),
                staff_type=data.get('staff_type', 'academic')
            )

            return JsonResponse({'success': True, 'staff_id': staff.pk, 'display': str(staff)})
        return JsonResponse({'success': False, 'errors': form.errors})

    # GET - return fragment
    form = StaffCreateForm()
    html = render_to_string('staff/staff_create_fragment.html', {'form': form}, request=request)
    return JsonResponse({'success': True, 'html': html})
