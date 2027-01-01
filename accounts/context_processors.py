from django.db import models


def admin_dashboard_stats(request):
    """Add admin dashboard statistics to context."""
    context = {}
    if request.path.startswith('/admin/'):
        try:
            from students.models import Student
            from academics.models import Course
            from staff.models import StaffProfile
            from finance.models import Invoice

            context['total_students'] = Student.objects.filter(status='active').count()
            context['total_courses'] = Course.objects.filter(is_active=True).count()
            context['total_staff'] = StaffProfile.objects.filter(is_active=True).count()
            total_revenue = Invoice.objects.filter(status='paid').aggregate(
                total=models.Sum('total_amount'))['total'] or 0
            context['total_revenue'] = f"{total_revenue:,.0f}"
        except Exception:
            # Fallback if models don't exist or there's an error
            context['total_students'] = 0
            context['total_courses'] = 0
            context['total_staff'] = 0
            context['total_revenue'] = "0"
    return context


def user_context(request):
    """Add user role and navigation context to all templates."""
    context = {}
    if request.user.is_authenticated:
        user = request.user
        context['user_role'] = user.role
        context['user_role_display'] = user.get_role_display()
        context['is_admin_user'] = user.is_admin
        context['is_staff_user'] = user.role in ['admin', 'registrar', 'lecturer', 'finance', 'librarian', 'hostel_manager']

        # Navigation items based on role
        nav_items = _get_nav_items(user)
        context['nav_items'] = nav_items
        context['nav_modules'] = _build_nav_modules(user, nav_items, request.path)
        context['module_add_actions'] = _get_module_add_actions(user, request)
    return context


_MODULE_MAIN_PAGES = {
    'accounts': {'user_list'},
    'students': {'student_list', 'admission_list'},
    'academics': {
        'campus_list', 'faculty_list', 'department_list', 'programme_list',
        'course_list', 'study_level_list', 'session_list', 'intake_list',
    },
    'staff': {'staff_list', 'workload_overview'},
    'finance': {
        'dashboard', 'students', 'invoice_list', 'payment_list', 'transaction_list',
        'fee_structure', 'scholarship_list',
    },
    'library': {'catalog', 'book_list', 'borrowing_list', 'fine_list'},
    'hostel': {'dashboard', 'room_list', 'allocate_room', 'maintenance_list'},
    'communications': {'announcements', 'inbox', 'sent', 'notifications'},
}

_MODULE_LABELS = {
    'accounts': 'Administration',
    'students': 'Students',
    'academics': 'Academics',
    'staff': 'Staff',
    'finance': 'Finance',
    'library': 'Library',
    'hostel': 'Hostel',
    'communications': 'Communications',
}

_ADMIN_REGISTRAR_ROLES = {'admin', 'registrar'}
_FINANCE_ROLES = {'admin', 'finance'}
_LIBRARY_ROLES = {'admin', 'librarian'}
_HOSTEL_ROLES = {'admin', 'hostel_manager'}
_ALL_ROLES = {
    'admin', 'registrar', 'lecturer', 'student', 'finance', 'librarian',
    'hostel_manager', 'faculty_dean', 'department_head', 'programme_coordinator',
}

_MODULE_ACTION_DEFINITIONS = {
    'accounts': [
        {'label': 'User', 'icon': 'bi-person-plus', 'url_name': 'accounts:register_user', 'roles': {'admin'}},
    ],
    'students': [
        {'label': 'Student', 'icon': 'bi-person-plus', 'url_name': 'students:student_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Admission Application', 'icon': 'bi-person-lines-fill', 'quick_action': 'new_admission', 'title': 'New Admission Application', 'roles': _ADMIN_REGISTRAR_ROLES},
    ],
    'academics': [
        {'label': 'Faculty', 'icon': 'bi-building', 'url_name': 'academics:faculty_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Department', 'icon': 'bi-diagram-3', 'url_name': 'academics:department_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Programme', 'icon': 'bi-journal-bookmark', 'url_name': 'academics:programme_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Course', 'icon': 'bi-book', 'url_name': 'academics:course_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Study Level', 'icon': 'bi-layers', 'url_name': 'academics:study_level_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Campus', 'icon': 'bi-geo-alt', 'url_name': 'academics:campus_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Academic Year', 'icon': 'bi-calendar3', 'url_name': 'academics:session_create', 'roles': _ADMIN_REGISTRAR_ROLES},
        {'label': 'Intake', 'icon': 'bi-people-plus', 'url_name': 'academics:intake_create', 'roles': _ADMIN_REGISTRAR_ROLES},
    ],
    'staff': [
        {'label': 'Staff Member', 'icon': 'bi-person-badge', 'quick_action': 'add_staff', 'title': 'Add Staff Member', 'roles': _ADMIN_REGISTRAR_ROLES},
    ],
    'finance': [
        {'label': 'Invoice', 'icon': 'bi-receipt', 'quick_action': 'create_invoice', 'title': 'Create Invoice', 'roles': _FINANCE_ROLES},
        {'label': 'Payment', 'icon': 'bi-credit-card', 'quick_action': 'record_payment', 'title': 'Record Payment', 'roles': _FINANCE_ROLES},
        {'label': 'Fee Structure', 'icon': 'bi-gear', 'url_name': 'finance:fee_structure_create', 'roles': _FINANCE_ROLES},
        {'label': 'Scholarship', 'icon': 'bi-award', 'quick_action': 'add_scholarship', 'title': 'Add Scholarship', 'roles': _FINANCE_ROLES},
    ],
    'library': [
        {'label': 'Book Category', 'icon': 'bi-tags', 'quick_action': 'add_category', 'roles': _LIBRARY_ROLES},
        {'label': 'Book', 'icon': 'bi-journal-plus', 'quick_action': 'add_book', 'roles': _LIBRARY_ROLES},
        {'label': 'Borrowing / Issue', 'icon': 'bi-box-arrow-right', 'quick_action': 'issue_book', 'title': 'Issue Book', 'roles': _LIBRARY_ROLES},
    ],
    'hostel': [
        {'label': 'Hostel', 'icon': 'bi-building', 'quick_action': 'add_hostel', 'roles': _HOSTEL_ROLES},
        {'label': 'Room', 'icon': 'bi-door-open', 'quick_action': 'add_room', 'roles': _HOSTEL_ROLES},
        {'label': 'Room Allocation', 'icon': 'bi-person-check', 'quick_action': 'allocate_room', 'title': 'Allocate Hostel Room', 'roles': _HOSTEL_ROLES},
        {'label': 'Maintenance Request', 'icon': 'bi-tools', 'quick_action': 'add_maintenance', 'title': 'New Maintenance Request', 'roles': _HOSTEL_ROLES},
    ],
    'communications': [
        {'label': 'Announcement', 'icon': 'bi-megaphone', 'url_name': 'communications:create_announcement', 'roles': {'admin', 'registrar', 'lecturer'}},
        {'label': 'Message', 'icon': 'bi-pencil-square', 'url_name': 'communications:compose', 'roles': _ALL_ROLES},
    ],
}


def _get_module_add_actions(user, request):
    """Return role-aware create actions for the main page of the active module."""
    match = getattr(request, 'resolver_match', None)
    if not match:
        return None

    namespace = match.namespace or match.app_name
    url_name = match.url_name
    if url_name not in _MODULE_MAIN_PAGES.get(namespace, set()):
        return None

    from django.urls import reverse, NoReverseMatch

    actions = []
    for action in _MODULE_ACTION_DEFINITIONS.get(namespace, []):
        if not user.is_superuser and user.role not in action['roles']:
            continue

        resolved = {
            'label': action['label'],
            'icon': action['icon'],
            'quick_action': action.get('quick_action', ''),
            'title': action.get('title') or f"Add {action['label']}",
        }
        if action.get('url_name'):
            try:
                resolved['url'] = reverse(action['url_name'])
            except NoReverseMatch:
                continue
        actions.append(resolved)

    if not actions:
        return None
    return {
        'module_label': _MODULE_LABELS.get(namespace, namespace.title()),
        'actions': actions,
    }


def _get_nav_items(user):
    """Return navigation items based on user role."""
    items = [
        {'label': 'Dashboard', 'url': 'accounts:dashboard', 'icon': 'bi-speedometer2'},
    ]

    if user.is_admin or user.is_superuser:
        items.extend([
            {'label': 'Users', 'url': 'accounts:user_list', 'icon': 'bi-people'},
            {'label': 'Students', 'url': 'students:student_list', 'icon': 'bi-mortarboard'},
            {'label': 'Faculties', 'url': 'academics:faculty_list', 'icon': 'bi-building'},
            {'label': 'Programmes', 'url': 'academics:programme_list', 'icon': 'bi-journal-bookmark'},
            {'label': 'Courses', 'url': 'academics:course_list', 'icon': 'bi-book'},
            {'label': 'Study Levels', 'url': 'academics:study_level_list', 'icon': 'bi-layers'},
            {'label': 'Staff', 'url': 'staff:staff_list', 'icon': 'bi-person-badge'},
            {'label': 'Finance', 'url': 'finance:dashboard', 'icon': 'bi-cash-stack'},
            {'label': 'Library', 'url': 'library:catalog', 'icon': 'bi-journal-bookmark'},
            {'label': 'Hostel', 'url': 'hostel:dashboard', 'icon': 'bi-building'},
            {'label': 'Communications', 'url': 'communications:announcements', 'icon': 'bi-megaphone'},
            {'label': 'Reports', 'url': 'reports:dashboard', 'icon': 'bi-graph-up'},
        ])
    elif user.is_registrar:
        items.extend([
            {'label': 'Students', 'url': 'students:student_list', 'icon': 'bi-mortarboard'},
            {'label': 'Admissions', 'url': 'students:admission_list', 'icon': 'bi-person-plus'},
            {'label': 'Campuses', 'url': 'academics:campus_list', 'icon': 'bi-geo-alt'},
            {'label': 'Faculties', 'url': 'academics:faculty_list', 'icon': 'bi-building'},
            {'label': 'Programmes', 'url': 'academics:programme_list', 'icon': 'bi-journal-bookmark'},
            {'label': 'Courses', 'url': 'academics:course_list', 'icon': 'bi-book'},
            {'label': 'Study Levels', 'url': 'academics:study_level_list', 'icon': 'bi-layers'},
            {'label': 'Sessions', 'url': 'academics:session_list', 'icon': 'bi-calendar3'},
            {'label': 'Intakes', 'url': 'academics:intake_list', 'icon': 'bi-people-plus'},
            {'label': 'Staff', 'url': 'staff:staff_list', 'icon': 'bi-person-badge'},
            {'label': 'Communications', 'url': 'communications:announcements', 'icon': 'bi-megaphone'},
            {'label': 'Reports', 'url': 'reports:dashboard', 'icon': 'bi-graph-up'},
        ])
    elif user.is_lecturer:
        items.extend([
            {'label': 'My Courses', 'url': 'staff:my_courses', 'icon': 'bi-book'},
            {'label': 'Grades', 'url': 'academics:grade_management', 'icon': 'bi-card-checklist'},
            {'label': 'Attendance', 'url': 'academics:attendance_list', 'icon': 'bi-clipboard-check'},
            {'label': 'Communications', 'url': 'communications:announcements', 'icon': 'bi-megaphone'},
        ])
    elif user.is_department_head:
        # Department head: include departmental quick links, and link to own department if assigned
        try:
            from academics.models import Department
            from django.urls import reverse
            dept = Department.objects.filter(head_of_department=user).first()
            dept_path = reverse('academics:department_detail', args=[dept.pk]) if dept else None
        except Exception:
            dept_path = None

        items.extend([
            {'label': 'Department', 'url': 'academics:department_list', 'icon': 'bi-building'},
            {'label': 'Programmes', 'url': 'academics:programme_list', 'icon': 'bi-journal-bookmark'},
            {'label': 'Courses', 'url': 'academics:course_list', 'icon': 'bi-book'},
            {'label': 'Students', 'url': 'students:student_list', 'icon': 'bi-people'},
            {'label': 'Grades', 'url': 'academics:grade_management', 'icon': 'bi-card-checklist'},
            {'label': 'Attendance', 'url': 'academics:attendance_list', 'icon': 'bi-clipboard-check'},
            {'label': 'Timetable', 'url': 'academics:my_timetable', 'icon': 'bi-calendar-week'},
            {'label': 'Staff', 'url': 'staff:staff_list', 'icon': 'bi-person-badge'},
            {'label': 'Reports', 'url': 'reports:dashboard', 'icon': 'bi-graph-up'},
        ])

        if dept_path:
            # put a direct quick link to the specific department detail page
            items.insert(1, {'label': 'My Department', 'path': dept_path, 'icon': 'bi-building'})
    elif user.is_programme_coordinator:
        try:
            from academics.models import Programme
            from django.urls import reverse
            programme = Programme.objects.filter(coordinator=user).first()
            programme_path = reverse('academics:programme_detail', args=[programme.pk]) if programme else None
        except Exception:
            programme_path = None

        items.extend([
            {'label': 'Programmes', 'url': 'academics:programme_list', 'icon': 'bi-journal-bookmark'},
            {'label': 'Courses', 'url': 'academics:course_list', 'icon': 'bi-book'},
            {'label': 'Students', 'url': 'students:student_list', 'icon': 'bi-people'},
            {'label': 'Grades', 'url': 'academics:grade_management', 'icon': 'bi-card-checklist'},
            {'label': 'Attendance', 'url': 'academics:attendance_list', 'icon': 'bi-clipboard-check'},
            {'label': 'Timetable', 'url': 'academics:my_timetable', 'icon': 'bi-calendar-week'},
            {'label': 'Staff', 'url': 'staff:staff_list', 'icon': 'bi-person-badge'},
            {'label': 'Reports', 'url': 'reports:dashboard', 'icon': 'bi-graph-up'},
        ])

        if programme_path:
            items.insert(1, {'label': 'My Programme', 'path': programme_path, 'icon': 'bi-journal-bookmark'})
    elif getattr(user, 'is_faculty_dean', False):
        try:
            from academics.models import Faculty
            from django.urls import reverse
            faculty = Faculty.objects.filter(dean=user).first()
            faculty_path = reverse('academics:faculty_detail', args=[faculty.pk]) if faculty else None
        except Exception:
            faculty_path = None

        items.extend([
            {'label': 'Faculty', 'url': 'academics:faculty_list', 'icon': 'bi-building'},
            {'label': 'Departments', 'url': 'academics:department_list', 'icon': 'bi-building'},
            {'label': 'Programmes', 'url': 'academics:programme_list', 'icon': 'bi-journal-bookmark'},
            {'label': 'Courses', 'url': 'academics:course_list', 'icon': 'bi-book'},
            {'label': 'Students', 'url': 'students:student_list', 'icon': 'bi-people'},
            {'label': 'Staff', 'url': 'staff:staff_list', 'icon': 'bi-person-badge'},
            {'label': 'Reports', 'url': 'reports:dashboard', 'icon': 'bi-graph-up'},
        ])

        if faculty_path:
            items.insert(1, {'label': 'My Faculty', 'path': faculty_path, 'icon': 'bi-building'})
    elif user.is_student:
        items.extend([
            {'label': 'My Courses', 'url': 'students:my_courses', 'icon': 'bi-book'},
            {'label': 'Register Courses', 'url': 'students:course_registration', 'icon': 'bi-plus-circle'},
            {'label': 'Results', 'url': 'students:my_results', 'icon': 'bi-trophy'},
            {'label': 'Finance', 'url': 'finance:my_fees', 'icon': 'bi-cash-stack'},
            {'label': 'Library', 'url': 'library:my_books', 'icon': 'bi-journal-bookmark'},
            {'label': 'Timetable', 'url': 'academics:my_timetable', 'icon': 'bi-calendar-week'},
        ])
    elif user.is_finance_staff:
        items.extend([
            {'label': 'Finance', 'url': 'finance:dashboard', 'icon': 'bi-cash-stack'},
            {'label': 'Students', 'url': 'finance:students', 'icon': 'bi-mortarboard'},
            {'label': 'Invoices', 'url': 'finance:invoice_list', 'icon': 'bi-receipt'},
            {'label': 'Payments', 'url': 'finance:payment_list', 'icon': 'bi-credit-card'},
            {'label': 'Fee Structure', 'url': 'finance:fee_structure', 'icon': 'bi-gear'},
            {'label': 'Reports', 'url': 'reports:financial', 'icon': 'bi-graph-up'},
        ])
    elif user.is_librarian:
        items.extend([
            {'label': 'Catalog', 'url': 'library:catalog', 'icon': 'bi-journal-bookmark'},
            {'label': 'Book Management', 'url': 'library:book_list', 'icon': 'bi-list-ul'},
            {'label': 'Issue Book', 'url': 'library:issue_book', 'icon': 'bi-box-arrow-right'},
            {'label': 'Borrowings', 'url': 'library:borrowing_list', 'icon': 'bi-arrow-left-right'},
            {'label': 'Fines', 'url': 'library:fine_list', 'icon': 'bi-exclamation-triangle'},
        ])
    elif user.role == 'hostel_manager':
        items.extend([
            {'label': 'Hostel', 'url': 'hostel:dashboard', 'icon': 'bi-building'},
            {'label': 'Rooms', 'url': 'hostel:room_list', 'icon': 'bi-house-door'},
            {'label': 'Allocations', 'url': 'hostel:allocate_room', 'icon': 'bi-person-check'},
            {'label': 'Maintenance', 'url': 'hostel:maintenance_list', 'icon': 'bi-tools'},
            {'label': 'Communications', 'url': 'communications:announcements', 'icon': 'bi-megaphone'},
        ])

    # Filter out any nav items that don't provide either a concrete `path`
    # or a non-empty named `url` to avoid template reverse errors.
    filtered = [
        i for i in items
        if i.get('path') or (i.get('url') and str(i.get('url')).strip())
    ]
    return filtered


def _resolve_sidebar_link(item):
    """Resolve a legacy flat navigation item into a concrete path."""
    resolved_path = item.get('path') or ''
    if not resolved_path and item.get('url'):
        try:
            from django.urls import reverse, NoReverseMatch
            resolved_path = reverse(item['url'])
        except NoReverseMatch:
            return None
    if not resolved_path:
        return None
    resolved = dict(item)
    resolved['path'] = resolved_path
    resolved['is_active'] = False
    return resolved


def _sidebar_extra_link(label, icon, url):
    try:
        from django.urls import reverse, NoReverseMatch
        path = reverse(url)
    except NoReverseMatch:
        return None
    return {'label': label, 'url': url, 'path': path, 'icon': icon, 'is_active': False}


def _merge_sidebar_links(*link_groups):
    merged = []
    seen_paths = set()
    for group in link_groups:
        for link in group:
            if link and link.get('path') and link['path'] not in seen_paths:
                seen_paths.add(link['path'])
                merged.append(link)
    return merged


def _sidebar_path_score(current_path, target_path):
    if not target_path:
        return 0
    if target_path == '/':
        return 1 if current_path == '/' else 0
    if current_path == target_path or current_path.startswith(target_path):
        return len(target_path)
    return 0


def _mark_sidebar_active(modules, current_path):
    for module in modules:
        children = module.get('children') or []
        if not children:
            module['is_active'] = bool(_sidebar_path_score(current_path, module.get('path', '')))
            continue

        best_score = 0
        best_child = None
        for child in children:
            child['is_active'] = False
            score = _sidebar_path_score(current_path, child.get('path', ''))
            if score > best_score:
                best_score = score
                best_child = child
        if best_child:
            best_child['is_active'] = True
            module['is_active'] = True
    return modules


def _build_nav_modules(user, flat_items, current_path=''):
    """Group legacy role-based navigation items into compact sidebar modules."""
    resolved_items = []
    for item in flat_items:
        resolved = _resolve_sidebar_link(item)
        if resolved:
            resolved_items.append(resolved)

    def links_for_urls(urls):
        return [item for item in resolved_items if item.get('url') in urls]

    def links_for_labels(labels):
        return [item for item in resolved_items if item.get('label') in labels]

    def extras(*definitions):
        return [
            link for link in (_sidebar_extra_link(label, icon, url) for label, icon, url in definitions)
            if link
        ]

    modules = []
    dashboard = _sidebar_extra_link('Dashboard', 'bi-speedometer2', 'accounts:dashboard')
    if dashboard:
        modules.append({
            'label': dashboard['label'],
            'icon': dashboard['icon'],
            'url': dashboard['url'],
            'path': dashboard['path'],
            'children': [],
            'is_active': False,
        })

    def add_module(label, icon, children):
        children = _merge_sidebar_links(children)
        if children:
            modules.append({'label': label, 'icon': icon, 'children': children, 'is_active': False})

    add_module('Workspace', 'bi-person-workspace', links_for_labels(['My Department', 'My Programme', 'My Faculty']))

    administration = links_for_labels(['Users'])
    if user.is_admin or user.is_superuser:
        administration = _merge_sidebar_links(extras(
            ('User Directory', 'bi-people', 'accounts:user_list'),
            ('Audit Log', 'bi-journal-text', 'accounts:audit_log'),
            ('Register User', 'bi-person-plus', 'accounts:register_user'),
            ('Database Management', 'bi-database', 'accounts:db_management'),
        ))
    add_module('Administration', 'bi-shield-lock', administration)

    students = links_for_urls({'students:student_list', 'students:admission_list'})
    if user.is_admin or user.is_superuser or user.is_registrar:
        students = _merge_sidebar_links(extras(
            ('Student Directory', 'bi-mortarboard', 'students:student_list'),
            ('Admissions', 'bi-person-lines-fill', 'students:admission_list'),
        ))
    add_module('Students', 'bi-mortarboard', students)

    academic_urls = {
        'academics:campus_list', 'academics:faculty_list', 'academics:department_list',
        'academics:programme_list', 'academics:course_list', 'academics:study_level_list',
        'academics:session_list', 'academics:intake_list',
    }
    academics = links_for_urls(academic_urls)
    if user.is_admin or user.is_superuser or user.is_registrar:
        academics = _merge_sidebar_links(extras(
            ('Faculties', 'bi-building', 'academics:faculty_list'),
            ('Departments', 'bi-diagram-3', 'academics:department_list'),
            ('Programmes', 'bi-journal-bookmark', 'academics:programme_list'),
            ('Courses', 'bi-book', 'academics:course_list'),
            ('Study Levels', 'bi-layers', 'academics:study_level_list'),
            ('Campuses', 'bi-geo-alt', 'academics:campus_list'),
            ('Sessions', 'bi-calendar3', 'academics:session_list'),
            ('Intakes', 'bi-people-plus', 'academics:intake_list'),
        ), academics)
    add_module('Academics', 'bi-building', academics)

    teaching = links_for_urls({
        'staff:my_courses', 'students:my_courses', 'students:course_registration',
        'students:my_results', 'academics:grade_management', 'academics:attendance_list',
        'academics:my_timetable',
    })
    if user.is_lecturer:
        teaching = _merge_sidebar_links(teaching, extras(
            ('Timetable', 'bi-calendar-week', 'academics:my_timetable'),
        ))
    add_module('Academics' if user.is_student else 'Teaching', 'bi-book', teaching)

    staff = links_for_urls({'staff:staff_list'})
    if user.is_admin or user.is_superuser:
        staff = _merge_sidebar_links(extras(
            ('Staff Directory', 'bi-person-badge', 'staff:staff_list'),
            ('Workload Overview', 'bi-bar-chart', 'staff:workload_overview'),
        ))
    add_module('Staff', 'bi-person-badge', staff)

    if user.is_lecturer:
        add_module('Staff Services', 'bi-briefcase', extras(
            ('My Payroll', 'bi-cash-stack', 'staff:my_payroll'),
            ('My Leave', 'bi-calendar2-week', 'staff:my_leave'),
        ))

    finance = links_for_urls({
        'finance:dashboard', 'finance:students', 'finance:invoice_list', 'finance:payment_list',
        'finance:transaction_list', 'finance:fee_structure', 'finance:scholarship_list', 'finance:my_fees',
    })
    if user.is_admin or user.is_superuser or user.is_finance_staff:
        finance = _merge_sidebar_links(extras(
            ('Finance Overview', 'bi-speedometer2', 'finance:dashboard'),
            ('Student Finance', 'bi-mortarboard', 'finance:students'),
            ('Invoices', 'bi-receipt', 'finance:invoice_list'),
            ('Payments', 'bi-credit-card', 'finance:payment_list'),
            ('Transactions', 'bi-arrow-left-right', 'finance:transaction_list'),
            ('Fee Structure', 'bi-gear', 'finance:fee_structure'),
            ('Scholarships', 'bi-award', 'finance:scholarship_list'),
        ))
    add_module('Finance', 'bi-cash-stack', finance)

    library = links_for_urls({
        'library:catalog', 'library:book_list', 'library:issue_book',
        'library:borrowing_list', 'library:fine_list', 'library:my_books',
    })
    if user.is_admin or user.is_superuser or user.is_librarian:
        library = _merge_sidebar_links(extras(
            ('Catalog', 'bi-journal-bookmark', 'library:catalog'),
            ('Book Management', 'bi-list-ul', 'library:book_list'),
            ('Issue Book', 'bi-box-arrow-right', 'library:issue_book'),
            ('Borrowings', 'bi-arrow-left-right', 'library:borrowing_list'),
            ('Fines', 'bi-exclamation-triangle', 'library:fine_list'),
        ))
    add_module('Library', 'bi-journal-bookmark', library)

    hostel = links_for_urls({
        'hostel:dashboard', 'hostel:room_list', 'hostel:allocate_room', 'hostel:maintenance_list',
    })
    if user.is_admin or user.is_superuser or user.role == 'hostel_manager':
        hostel = _merge_sidebar_links(extras(
            ('Hostel Overview', 'bi-building', 'hostel:dashboard'),
            ('Rooms', 'bi-house-door', 'hostel:room_list'),
            ('Allocations', 'bi-person-check', 'hostel:allocate_room'),
            ('Maintenance', 'bi-tools', 'hostel:maintenance_list'),
        ))
    add_module('Hostel', 'bi-house-door', hostel)

    communications = links_for_urls({'communications:announcements'})
    if communications:
        communications = _merge_sidebar_links(extras(
            ('Announcements', 'bi-megaphone', 'communications:announcements'),
            ('Inbox', 'bi-inbox', 'communications:inbox'),
            ('Sent Messages', 'bi-send', 'communications:sent'),
            ('Compose Message', 'bi-pencil-square', 'communications:compose'),
            ('Notifications', 'bi-bell', 'communications:notifications'),
        ))
    add_module('Communications', 'bi-megaphone', communications)

    reports = links_for_urls({
        'reports:dashboard', 'reports:financial', 'reports:academic', 'reports:attendance',
    })
    if user.is_admin or user.is_superuser:
        reports = _merge_sidebar_links(extras(
            ('Reports Overview', 'bi-graph-up', 'reports:dashboard'),
            ('Academic Report', 'bi-journal-check', 'reports:academic'),
            ('Financial Report', 'bi-cash-coin', 'reports:financial'),
            ('Attendance Report', 'bi-calendar-check', 'reports:attendance'),
        ))
    elif user.is_registrar:
        reports = _merge_sidebar_links(extras(
            ('Reports Overview', 'bi-graph-up', 'reports:dashboard'),
            ('Academic Report', 'bi-journal-check', 'reports:academic'),
            ('Attendance Report', 'bi-calendar-check', 'reports:attendance'),
        ))
    elif user.is_finance_staff:
        reports = _merge_sidebar_links(extras(
            ('Financial Report', 'bi-cash-coin', 'reports:financial'),
        ))
    add_module('Reports', 'bi-graph-up', reports)

    return _mark_sidebar_active(modules, current_path)
