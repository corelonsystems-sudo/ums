from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient

from students.models import Student, AcademicYearEnrollment, AdmissionApplication
from academics.models import AcademicSession, StudyYear, StudySemester, StudyLevel, Faculty, Department, Programme, Course, CourseAllocation
from staff.models import StaffProfile, StaffPerformance, Payroll, LeaveType, LeaveRequest


User = get_user_model()


class AccountApiPermissionTests(APITestCase):
    def test_privileged_api_token_requires_totp(self):
        user = User.objects.create_user(
            username='finance-admin',
            password='Strong-password-123',
            role='finance',
        )
        response = APIClient().post(
            '/api/accounts/token/',
            {'username': user.username, 'password': 'Strong-password-123'},
            format='json',
        )
        self.assertEqual(response.status_code, 401)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_password_reset_uses_non_enumerating_confirmation(self):
        User.objects.create_user(
            username='reset-user',
            email='reset@example.edu',
            password='Strong-password-123',
        )
        response = self.client.post('/password-reset/', {'email': 'unknown@example.edu'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('/password-reset/done/', response.url)

    def test_user_cannot_promote_self_through_profile_api(self):
        user = User.objects.create_user(username='student', password='password123', role='student')
        self.client.force_authenticate(user=user)

        response = self.client.patch('/api/accounts/profile/', {'role': 'admin'}, format='json')

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertEqual(response.data['role'], User.Role.STUDENT)

    def test_student_cannot_write_academic_configuration(self):
        user = User.objects.create_user(username='student', password='password123', role='student')
        self.client.force_authenticate(user=user)

        response = self.client.post('/api/academics/departments/', {
            'name': 'Unauthorized department',
            'code': 'UNAUTH',
            'faculty': 1,
        }, format='json')

        self.assertEqual(response.status_code, 403)


@override_settings(MFA_REQUIRED_ROLES=())
class AdminDashboardLayoutTests(TestCase):
    def test_admin_dashboard_renders_overview_layout(self):
        user = User.objects.create_user(
            username='dashboard-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(user)

        student_user = User.objects.create_user(
            username='dashboard-chart-student',
            password='Strong-password-123',
            role='student',
            gender='M',
        )
        student = Student.objects.create(user=student_user, student_id='CHART-STU-001', status='active')
        faculty, _ = Faculty.objects.get_or_create(code='ENG', defaults={'name': 'Faculty of Engineering'})
        department, _ = Department.objects.get_or_create(code='CENG', defaults={'name': 'Computer Engineering', 'faculty': faculty})
        level, _ = StudyLevel.objects.get_or_create(level_number=3, defaults={'name': "Bachelor's Degree", 'code': 'BSC'})
        programme, _ = Programme.objects.get_or_create(code='BCE', defaults={'name': 'BSc Computer Engineering', 'department': department, 'level': level})
        student.programme = programme
        student.save(update_fields=['programme'])
        session, _ = AcademicSession.objects.get_or_create(name='2026/2027', defaults={'is_current': True})
        AdmissionApplication.objects.create(
            first_name='Admitted',
            last_name='Applicant',
            email='admitted.applicant@example.edu',
            phone='0700000001',
            date_of_birth=date(2001, 1, 1),
            gender='F',
            programme_applied=programme,
            session=session,
            status='accepted',
        )
        study_year, _ = StudyYear.objects.get_or_create(level=1, defaults={'code': 'Y1', 'name': 'Year 1'})
        semester, _ = StudySemester.objects.get_or_create(number=1, defaults={'code': 'S1', 'name': 'Semester 1'})
        AcademicYearEnrollment.objects.create(
            student=student,
            academic_session=session,
            year_of_study=study_year,
            semester_number=semester,
        )

        response = self.client.get(reverse('accounts:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'accounts/dashboard.html')
        self.assertContains(response, "Today's Summary")
        self.assertNotContains(response, 'Recent Students')
        self.assertNotContains(response, 'Recent Activities')
        self.assertContains(response, 'Student Growth Trend')
        self.assertContains(response, 'Male vs Female')
        self.assertContains(response, 'Faculties vs Active Students')
        self.assertContains(response, 'adminStudentTrendChart')
        self.assertContains(response, 'adminGenderChart')
        self.assertContains(response, 'adminFacultyChart')
        self.assertNotContains(response, 'Admissions by Status')
        self.assertContains(response, 'Students by Study Year')
        self.assertNotContains(response, 'adminAdmissionStatusChart')
        self.assertContains(response, 'adminStudyYearChart')
        self.assertIn('2026/2027', response.context['admin_trend_labels'])
        session_index = response.context['admin_trend_labels'].index('2026/2027')
        self.assertEqual(response.context['admin_registered_data'][session_index], 1)
        self.assertEqual(response.context['admin_gender_labels'], ['Male', 'Female'])
        self.assertEqual(response.context['admin_gender_data'], [1, 0])
        self.assertEqual(response.context['admin_gender_total'], 1)
        self.assertEqual(response.context['admin_faculty_labels'], ['Faculty of Engineering'])
        self.assertEqual(response.context['admin_faculty_data'], [1])
        year_index = response.context['admin_study_year_labels'].index('Year 1')
        self.assertEqual(response.context['admin_study_year_data'][year_index], 1)
        self.assertIn('total_faculties', response.context)
        self.assertIn('total_programmes', response.context)
        self.assertContains(response, 'Faculties')
        self.assertContains(response, 'Programmes')
        self.assertContains(response, 'Courses')
        content = response.content.decode('utf-8')
        self.assertLess(content.index('<div class="admin-dashboard-layout">'), content.index('<section class="admin-kpi-grid"'))
        self.assertLess(content.index('<section class="admin-kpi-grid"'), content.index('<aside class="admin-dashboard-aside">'))
        self.assertLess(content.index('adminGenderChart'), content.index('adminStudentTrendChart'))
        self.assertLess(content.index('adminFacultyChart'), content.index('adminStudentTrendChart'))
        self.assertLess(content.index('adminStudentTrendChart'), content.index('adminStudyYearChart'))

@override_settings(MFA_REQUIRED_ROLES=())
class UserListLayoutTests(TestCase):
    def test_user_list_uses_students_directory_layout_and_filters(self):
        admin = User.objects.create_user(
            username='user-list-admin',
            password='Strong-password-123',
            role='admin',
        )
        User.objects.create_user(
            username='directory-student',
            password='Strong-password-123',
            role='student',
            first_name='Directory',
            last_name='Student',
            email='directory.student@example.edu',
            gender='M',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('accounts:user_list'), {
            'search': 'directory',
            'role': 'student',
            'status': 'active',
            'per_page': '25',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'accounts/user_list.html')
        self.assertContains(response, 'user-layout')
        self.assertContains(response, 'user-stat-grid')
        self.assertContains(response, 'Find Users')
        self.assertContains(response, 'Users List')
        self.assertContains(response, 'User Summary')
        self.assertContains(response, 'Recent User Records')
        self.assertContains(response, 'directory.student@example.edu')
        self.assertEqual(len(response.context['users']), 1)
        self.assertEqual(response.context['per_page'], '25')
        self.assertNotIn('per_page', response.context['query_params'])

@override_settings(MFA_REQUIRED_ROLES=())
class SidebarModuleLayoutTests(TestCase):
    def test_sidebar_module_pages_use_shared_compact_layout(self):
        admin = User.objects.create_user(
            username='module-layout-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)
        url_names = [
            'academics:faculty_list',
            'academics:programme_list',
            'academics:course_list',
            'academics:study_level_list',
            'staff:staff_list',
            'finance:dashboard',
            'library:catalog',
            'hostel:dashboard',
            'communications:announcements',
            'reports:dashboard',
        ]

        for url_name in url_names:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'module-directory-page')
                self.assertContains(response, 'Quick Actions')
                content = response.content.decode()
                has_students_style_grid = any(
                    marker in content
                    for marker in ('module-layout', 'programmes-layout', 'courses-layout')
                )
                self.assertTrue(has_students_style_grid, f'{url_name} does not use the main-plus-sidebar grid')

        filter_cases = {
            'academics:faculty_list': {'search': 'science', 'status': 'active'},
            'academics:study_level_list': {'search': 'bachelor', 'status': 'active'},
            'staff:staff_list': {'search': 'staff', 'staff_type': 'academic'},
            'library:catalog': {'search': 'database'},
            'hostel:dashboard': {'search': 'hall', 'hostel_type': 'male'},
            'communications:announcements': {'search': 'semester', 'audience': 'all', 'priority': 'normal'},
        }
        for url_name, params in filter_cases.items():
            with self.subTest(url_name=url_name, filters=params):
                response = self.client.get(reverse(url_name), params)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'module-filter-panel')



@override_settings(MFA_REQUIRED_ROLES=())
class ModuleAddActionsTests(TestCase):
    def test_main_module_pages_show_all_entity_add_actions(self):
        admin = User.objects.create_user(
            username='module-add-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)

        expected_actions = {
            'students:student_list': ['Student', 'Admission Application'],
            'academics:faculty_list': [
                'Faculty', 'Department', 'Programme', 'Course', 'Study Level',
                'Campus', 'Academic Year', 'Intake',
            ],
            'staff:staff_list': ['Staff Member'],
            'finance:dashboard': ['Invoice', 'Payment', 'Fee Structure', 'Scholarship'],
            'library:catalog': ['Book Category', 'Book', 'Borrowing / Issue'],
            'hostel:dashboard': ['Hostel', 'Room', 'Room Allocation', 'Maintenance Request'],
            'communications:announcements': ['Announcement', 'Message'],
            'accounts:user_list': ['User'],
        }

        for url_name, expected_labels in expected_actions.items():
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                self.assertIn('id="qcActions"', content)
                module_actions = response.context['module_add_actions']
                self.assertIsNotNone(module_actions)
                self.assertEqual(
                    [action['label'] for action in module_actions['actions']],
                    expected_labels,
                )
                for action in module_actions['actions']:
                    self.assertIn(f'<span class="qc-action-label">{action["title"]}</span>', content)

    def test_module_add_actions_are_hidden_outside_main_module_pages(self):
        admin = User.objects.create_user(
            username='module-add-detail-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('academics:faculty_create'))

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['module_add_actions'])
        self.assertNotIn('Add Academic Year', response.content.decode())

    def test_module_add_actions_respect_user_role(self):
        student = User.objects.create_user(
            username='module-add-student',
            password='Strong-password-123',
            role='student',
        )
        self.client.force_login(student)

        response = self.client.get(reverse('communications:announcements'))

        self.assertEqual(response.status_code, 200)
        module_actions = response.context['module_add_actions']
        self.assertEqual([action['label'] for action in module_actions['actions']], ['Message'])

    def test_staff_member_quick_create_action(self):
        admin = User.objects.create_user(
            username='staff-quick-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)

        get_response = self.client.get(reverse('accounts:quick_create', args=['add_staff']))
        self.assertEqual(get_response.status_code, 200)
        self.assertContains(get_response, 'name="username"')
        self.assertContains(get_response, 'name="staff_id"')

        post_response = self.client.post(reverse('accounts:quick_create', args=['add_staff']), {
            'username': 'quick-created-staff',
            'first_name': 'Quick',
            'last_name': 'Staff',
            'staff_id': 'QC-STAFF-001',
            'staff_type': 'academic',
            'email': 'quick.staff@example.edu',
        })

        self.assertEqual(post_response.status_code, 200)
        payload = post_response.json()
        self.assertTrue(payload['success'])
        created_user = User.objects.get(username='quick-created-staff')
        self.assertEqual(created_user.staff_profile.staff_id, 'QC-STAFF-001')


@override_settings(MFA_REQUIRED_ROLES=())
class StaffDetailLayoutTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username='staff-detail-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(self.admin)
        faculty = Faculty.objects.create(name='Faculty of Computing', code='FCT')
        self.department = Department.objects.create(name='Computer Science', code='CSC', faculty=faculty)
        staff_user = User.objects.create_user(
            username='detail-lecturer',
            password='Strong-password-123',
            role='lecturer',
            first_name='Amina',
            last_name='Lecturer',
            email='amina.lecturer@example.edu',
            phone_number='+256700000111',
            gender='F',
        )
        self.staff_member = StaffProfile.objects.create(
            user=staff_user,
            staff_id='STF-DET-001',
            department=self.department,
            staff_type='academic',
            rank='senior_lecturer',
            qualification='PhD Computer Science',
            specialization='Software Engineering',
            office_location='Block C-12',
            max_workload=18,
        )
        self.semester = StudySemester.objects.create(code='S1D', name='Semester 1', number=11, is_current=True)
        course = Course.objects.create(
            code='CSC401',
            title='Advanced Software Engineering',
            department=self.department,
            credit_units=4,
        )
        self.allocation = CourseAllocation.objects.create(
            course=course,
            lecturer=self.staff_member,
            semester=self.semester,
            is_active=True,
        )
        StaffPerformance.objects.create(
            staff=self.staff_member,
            semester=self.semester,
            teaching_score=4.5,
            research_score=4.0,
            community_score=4.2,
            attendance_rate=96,
            overall_rating=4.4,
            comments='Excellent teaching outcomes.',
        )
        Payroll.objects.create(
            staff=self.staff_member,
            month=date(2026, 12, 1),
            basic_salary=3000,
            housing_allowance=400,
            transport_allowance=150,
            tax_deduction=250,
            nssf_deduction=150,
            status='paid',
            payment_date=date(2026, 12, 28),
        )
        leave_type = LeaveType.objects.create(name='Annual Leave', max_days_per_year=21)
        LeaveRequest.objects.create(
            staff=self.staff_member,
            leave_type=leave_type,
            start_date=date(2027, 1, 5),
            end_date=date(2027, 1, 9),
            reason='Family commitment',
            status='approved',
        )

    def test_staff_detail_uses_student_profile_layout(self):
        response = self.client.get(reverse('staff:staff_detail', args=[self.staff_member.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'staff/staff_detail.html')
        self.assertContains(response, 'staff-detail-layout')
        self.assertContains(response, 'profile-tabs')
        self.assertContains(response, 'STAFF IDENTIFICATION')
        self.assertContains(response, 'Quick Actions')
        self.assertContains(response, 'Staff Status')
        self.assertContains(response, 'Teaching Allocations')
        self.assertContains(response, 'teaching-allocations-panel')
        self.assertContains(response, 'allocation-status-text')
        self.assertNotContains(response, '<span class="badge bg-success">Active</span>')
        self.assertContains(response, 'Workload Overview')
        self.assertContains(response, 'Personal Details')
        self.assertContains(response, 'Course Allocations')
        self.assertContains(response, 'Payroll')
        self.assertContains(response, 'Leave')
        self.assertContains(response, 'Documents')
        self.assertContains(response, 'amina.lecturer@example.edu')
        self.assertEqual(response.context['active_tab'], 'overview')
        self.assertEqual(response.context['active_course_count'], 1)
        self.assertEqual(response.context['filtered_allocations_count'], 1)
        self.assertEqual(len(response.context['allocation_groups']), 1)
        self.assertEqual(response.context['allocation_groups'][0]['total_credits'], 4)

    def test_staff_detail_staff_specific_tabs_render(self):
        expected_content = {
            'personal': ['Employment Details', 'PhD Computer Science', 'Software Engineering'],
            'courses': ['Advanced Software Engineering', '4 Credit', 'Current teaching semester'],
            'performance': ['Excellent teaching outcomes.', 'Attendance'],
            'payroll': ['Payroll Records', 'Total Net Paid', 'December 2026'],
            'leave': ['Leave Requests', 'Annual Leave', 'Approved Days'],
            'documents': ['No staff documents uploaded yet.'],
        }
        for tab, expected_fragments in expected_content.items():
            with self.subTest(tab=tab):
                response = self.client.get(reverse('staff:staff_detail', args=[self.staff_member.pk]), {'tab': tab})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['active_tab'], tab)
                for fragment in expected_fragments:
                    self.assertContains(response, fragment)

    def test_staff_detail_overview_filters_allocations(self):
        response = self.client.get(
            reverse('staff:staff_detail', args=[self.staff_member.pk]),
            {'tab': 'overview', 'semester': str(self.semester.pk), 'allocation_status': 'active'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['allocation_semester_filter'], str(self.semester.pk))
        self.assertEqual(response.context['allocation_status_filter'], 'active')
        self.assertEqual(response.context['filtered_allocations_count'], 1)

    def test_staff_id_card_is_printable(self):
        response = self.client.get(reverse('staff:staff_id_card', args=[self.staff_member.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'staff/staff_id_card.html')
        self.assertContains(response, 'Staff ID Card')
        self.assertContains(response, 'STF-DET-001')
        self.assertContains(response, 'Official staff identification')


@override_settings(MFA_REQUIRED_ROLES=())
class SidebarNavigationLayoutTests(TestCase):
    def test_admin_sidebar_uses_grouped_module_dropdowns(self):
        admin = User.objects.create_user(
            username='sidebar-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('accounts:dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'sidebar-module-toggle')
        self.assertContains(response, 'sidebar-module-links')
        self.assertContains(response, 'data-bs-toggle="collapse"')
        self.assertContains(response, 'Administration')
        self.assertContains(response, 'User Directory')
        self.assertContains(response, 'Students')
        self.assertContains(response, 'Student Directory')
        self.assertContains(response, 'Academics')
        self.assertContains(response, 'Departments')
        self.assertContains(response, 'Finance Overview')
        self.assertContains(response, 'Hostel Overview')
        self.assertContains(response, 'Reports Overview')

    def test_active_sidebar_module_is_expanded(self):
        admin = User.objects.create_user(
            username='sidebar-active-admin',
            password='Strong-password-123',
            role='admin',
        )
        self.client.force_login(admin)

        response = self.client.get(reverse('students:student_list'))

        self.assertEqual(response.status_code, 200)
        nav_modules = response.context['nav_modules']
        students_module = next(module for module in nav_modules if module['label'] == 'Students')
        self.assertTrue(students_module['is_active'])
        active_child = next(child for child in students_module['children'] if child['is_active'])
        self.assertEqual(active_child['url'], 'students:student_list')
        self.assertContains(response, 'sidebar-module-links show')

    def test_lecturer_sidebar_groups_teaching_and_staff_services(self):
        lecturer = User.objects.create_user(
            username='sidebar-lecturer',
            password='Strong-password-123',
            role='lecturer',
        )
        self.client.force_login(lecturer)

        response = self.client.get(reverse('accounts:dashboard'))

        self.assertEqual(response.status_code, 200)
        nav_modules = response.context['nav_modules']
        module_labels = [module['label'] for module in nav_modules]
        self.assertIn('Teaching', module_labels)
        self.assertIn('Staff Services', module_labels)
        self.assertContains(response, 'My Payroll')
        self.assertContains(response, 'My Leave')
