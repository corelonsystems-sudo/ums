from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from students.models import Student

from .models import Course, Department, Faculty, Intake, Programme, StudyLevel


@override_settings(MFA_REQUIRED_ROLES=())
class CourseListPageTests(TestCase):
    def test_admin_can_render_course_catalog(self):
        user = get_user_model().objects.create_user(
            username='course-list-admin',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:course_list'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/course_list.html')
        self.assertEqual(response.context['summary']['total'], 0)

    def test_invalid_page_size_falls_back_to_seven(self):
        user = get_user_model().objects.create_user(
            username='course-list-admin-size',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:course_list'), {'per_page': '500'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['per_page'], '7')


@override_settings(MFA_REQUIRED_ROLES=())
class DepartmentListPageTests(TestCase):
    def test_admin_can_render_department_directory(self):
        user = get_user_model().objects.create_user(
            username='department-list-admin',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:department_list'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/department_list.html')
        self.assertEqual(response.context['summary']['total'], 0)

    def test_invalid_department_page_size_falls_back_to_seven(self):
        user = get_user_model().objects.create_user(
            username='department-list-admin-size',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:department_list'), {'per_page': '500'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['per_page'], '7')

    def test_department_without_head_renders(self):
        user = get_user_model().objects.create_user(
            username='department-no-head-admin',
            password='test-password',
            role='admin',
        )
        faculty = Faculty.objects.create(name='Science', code='SCI')
        Department.objects.create(name='Mathematics', code='MATH', faculty=faculty)
        self.client.force_login(user)

        response = self.client.get(reverse('academics:department_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Not assigned')


@override_settings(MFA_REQUIRED_ROLES=())
class ProgrammeListPageTests(TestCase):
    def test_admin_can_render_programme_directory_without_coordinator(self):
        user = get_user_model().objects.create_user(
            username='programme-list-admin',
            password='test-password',
            role='admin',
        )
        faculty = Faculty.objects.create(name='Science', code='SCI')
        department = Department.objects.create(name='Mathematics', code='MATH', faculty=faculty)
        level = StudyLevel.objects.create(name="Test Bachelor's Degree", code='TEST-BSC', level_number=987)
        Programme.objects.create(
            name='Applied Mathematics',
            code='BSC-MATH',
            department=department,
            level=level,
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:programme_list'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/programme_list.html')
        self.assertEqual(response.context['summary']['total'], 1)
        self.assertContains(response, 'Not assigned')

    def test_invalid_programme_page_size_falls_back_to_seven(self):
        user = get_user_model().objects.create_user(
            username='programme-list-admin-size',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('academics:programme_list'), {'per_page': '500'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['per_page'], '7')


@override_settings(MFA_REQUIRED_ROLES=())
class FacultyDetailPageTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='faculty-detail-admin',
            password='test-password',
            role='admin',
        )
        self.faculty = Faculty.objects.create(
            name='Faculty of Arts',
            code='ARTS',
            description='Arts and humanities programmes.',
        )
        self.department = Department.objects.create(
            name='Languages',
            code='LANG',
            faculty=self.faculty,
        )
        self.level = StudyLevel.objects.create(
            name="Detail Test Bachelor's Degree",
            code='DETAIL-BSC',
            level_number=986,
        )
        self.programme = Programme.objects.create(
            name='Bachelor of Languages',
            code='BA-LANG',
            department=self.department,
            level=self.level,
        )
        self.course = Course.objects.create(
            code='LANG101',
            title='Introduction to Languages',
            department=self.department,
            level=100,
        )
        self.course.programme.add(self.programme)
        student_user = get_user_model().objects.create_user(
            username='faculty-detail-student',
            password='test-password',
            role='student',
            first_name='Amina',
            last_name='Arts',
        )
        Student.objects.create(
            user=student_user,
            student_id='STD-ARTS-001',
            programme=self.programme,
            status='active',
        )
        self.client.force_login(self.user)

    def test_faculty_detail_uses_student_profile_style_layout(self):
        response = self.client.get(reverse('academics:faculty_detail', args=[self.faculty.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/faculty_detail.html')
        self.assertEqual(response.context['active_tab'], 'overview')
        self.assertTrue(response.context['faculty_qr_code'])
        self.assertContains(response, 'faculty-detail-layout')
        self.assertContains(response, 'profile-header')
        self.assertContains(response, 'profile-tabs')
        self.assertContains(response, 'Faculty Profile')
        self.assertContains(response, 'FACULTY IDENTIFICATION')
        self.assertContains(response, 'Quick Actions')
        self.assertContains(response, 'Faculty Status')
        self.assertEqual(response.context['total_students'], 1)
        self.assertEqual(response.context['total_courses'], 1)
        self.assertEqual(response.context['active_student_count'], 1)

    def test_all_faculty_profile_tabs_render(self):
        for tab in ['overview', 'departments', 'programmes', 'staff', 'students', 'courses']:
            with self.subTest(tab=tab):
                response = self.client.get(
                    reverse('academics:faculty_detail', args=[self.faculty.pk]),
                    {'tab': tab},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['active_tab'], tab)
                if tab == 'students':
                    self.assertContains(response, 'STD-ARTS-001')
                if tab == 'courses':
                    self.assertContains(response, 'LANG101')

    def test_invalid_faculty_profile_tab_falls_back_to_overview(self):
        response = self.client.get(
            reverse('academics:faculty_detail', args=[self.faculty.pk]),
            {'tab': 'missing'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_tab'], 'overview')


@override_settings(MFA_REQUIRED_ROLES=())
class DepartmentDetailPageTests(TestCase):
    def setUp(self):
        from staff.models import StaffProfile

        self.user = get_user_model().objects.create_user(
            username='department-detail-admin',
            password='test-password',
            role='admin',
        )
        self.faculty = Faculty.objects.create(name='Faculty of Science', code='SCI-DET')
        self.department = Department.objects.create(
            name='Accounting',
            code='ACC',
            faculty=self.faculty,
            description='Accounting and finance programmes.',
        )
        self.level = StudyLevel.objects.create(
            name='Department Detail Degree',
            code='DEPT-DEG',
            level_number=985,
        )
        self.programme = Programme.objects.create(
            name='BSc Accounting',
            code='BSC-ACC',
            department=self.department,
            level=self.level,
        )
        self.course = Course.objects.create(
            code='ACC101',
            title='Introduction to Accounting',
            department=self.department,
            level=100,
        )
        self.course.programme.add(self.programme)
        student_user = get_user_model().objects.create_user(
            username='department-detail-student',
            password='test-password',
            role='student',
            first_name='Samuel',
            last_name='Accounting',
        )
        Student.objects.create(
            user=student_user,
            student_id='STD-ACC-001',
            programme=self.programme,
            status='active',
        )
        lecturer_user = get_user_model().objects.create_user(
            username='department-detail-lecturer',
            password='test-password',
            role='lecturer',
            first_name='Account',
            last_name='Lecturer',
        )
        StaffProfile.objects.create(
            user=lecturer_user,
            staff_id='STF-ACC-001',
            department=self.department,
        )
        self.client.force_login(self.user)

    def test_department_detail_uses_profile_style_layout(self):
        response = self.client.get(reverse('academics:department_detail', args=[self.department.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/department_detail.html')
        self.assertEqual(response.context['active_tab'], 'overview')
        self.assertTrue(response.context['department_qr_code'])
        self.assertEqual(response.context['total_students'], 1)
        self.assertEqual(response.context['total_courses'], 1)
        self.assertEqual(response.context['total_staff'], 1)
        self.assertContains(response, 'department-detail-layout')
        self.assertContains(response, 'profile-header')
        self.assertContains(response, 'profile-tabs')
        self.assertContains(response, 'Department Profile')
        self.assertContains(response, 'DEPARTMENT IDENTIFICATION')
        self.assertContains(response, 'Quick Actions')
        self.assertContains(response, 'Department Status')

    def test_all_department_profile_tabs_render_rows(self):
        expected_rows = {
            'programmes': 'BSC-ACC',
            'courses': 'ACC101',
            'staff': 'STF-ACC-001',
            'students': 'STD-ACC-001',
        }
        for tab in ['overview', 'programmes', 'courses', 'staff', 'students']:
            with self.subTest(tab=tab):
                response = self.client.get(
                    reverse('academics:department_detail', args=[self.department.pk]),
                    {'tab': tab},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['active_tab'], tab)
                if tab in expected_rows:
                    self.assertContains(response, expected_rows[tab])

    def test_invalid_department_profile_tab_falls_back_to_overview(self):
        response = self.client.get(
            reverse('academics:department_detail', args=[self.department.pk]),
            {'tab': 'unknown'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_tab'], 'overview')


@override_settings(MFA_REQUIRED_ROLES=())
class AcademicDetailProfilePagesTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='academic-detail-admin', password='test-password', role='admin')
        faculty = Faculty.objects.create(name='Detail Sciences', code='DSCI')
        self.department = Department.objects.create(name='Detail Accounting', code='DACC', faculty=faculty)
        level = StudyLevel.objects.create(name='Shared Detail Degree', code='SHARED-DEG', level_number=984)
        self.programme = Programme.objects.create(name='Detail Accounting Programme', code='DAP', department=self.department, level=level)
        self.course = Course.objects.create(code='DACC101', title='Detail Accounting Basics', department=self.department, level=100)
        self.course.programme.add(self.programme)
        self.intake = Intake.objects.create(code='DINT', name='Detail Intake')
        student_user = get_user_model().objects.create_user(username='academic-detail-student', password='test-password', role='student')
        Student.objects.create(user=student_user, student_id='STD-DET-001', programme=self.programme, intake=self.intake, status='active')
        self.client.force_login(self.user)

    def test_programme_course_and_intake_details_use_profile_layout(self):
        pages = [
            ('academics:programme_detail', self.programme.pk),
            ('academics:course_detail', self.course.pk),
            ('academics:intake_detail', self.intake.pk),
        ]
        for url_name, pk in pages:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name, args=[pk]))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'academic-detail-page')
                self.assertContains(response, 'academic-profile-header')
                self.assertContains(response, 'academic-header-side')
                self.assertContains(response, 'academic-id-card')
                self.assertContains(response, 'academic-id-card-actions')
                self.assertContains(response, 'academic-barcode-number')
                self.assertContains(response, 'data:image/png;base64')
                self.assertContains(response, 'academic-layout')
                self.assertContains(response, 'academic-aside')
                self.assertContains(response, 'Quick Actions')
                self.assertContains(response, 'academic-stat-grid')
                self.assertContains(response, 'academic-section-card')

    def test_programme_detail_sidebar_and_tab_structure(self):
        response = self.client.get(reverse('academics:programme_detail', args=[self.programme.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Programme Status')
        self.assertContains(response, 'data-tab-open="students-tab"')
        self.assertContains(response, 'data-tab-open="courses-tab"')
        self.assertContains(response, 'academic-side-row')
        self.assertIn('programme_qr_code', response.context)
        self.assertTrue(response.context['programme_qr_code'])

    def test_course_detail_sidebar_and_tab_structure(self):
        response = self.client.get(reverse('academics:course_detail', args=[self.course.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Course Status')
        self.assertContains(response, 'data-tab-open="allocations-tab"')
        self.assertContains(response, 'data-tab-open="programmes-tab"')
        self.assertContains(response, 'academic-side-row')
        self.assertIn('course_qr_code', response.context)
        self.assertTrue(response.context['course_qr_code'])

    def test_intake_list_uses_module_directory_layout(self):
        response = self.client.get(reverse('academics:intake_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'module-directory-page')
        self.assertContains(response, 'module-stat-grid')
        self.assertContains(response, 'module-filter-panel')
        self.assertContains(response, 'module-aside')
        self.assertContains(response, 'Quick Actions')
        self.assertContains(response, 'Intake Summary')
        self.assertContains(response, 'Recent Intakes')
        self.assertContains(response, 'DINT')
        self.assertIn('summary', response.context)
        self.assertEqual(response.context['summary']['total'], 1)
        self.assertEqual(response.context['summary']['students'], 1)
        self.assertEqual(response.context['summary']['active'], 1)

    def test_intake_list_pagination_controls(self):
        response = self.client.get(reverse('academics:intake_list'))
        self.assertIn('page_obj', response.context)
        self.assertEqual(response.context['per_page'], '7')
        self.assertContains(response, 'data-per-page-selector')
        self.assertContains(response, 'value="7"')
        response = self.client.get(reverse('academics:intake_list'), {'per_page': '25'})
        self.assertEqual(response.context['per_page'], '25')
        response = self.client.get(reverse('academics:intake_list'), {'per_page': '999'})
        self.assertEqual(response.context['per_page'], '7')

    def test_intake_list_search_filters_results(self):
        response = self.client.get(reverse('academics:intake_list'), {'search': 'DINT'})
        self.assertContains(response, 'DINT')
        response = self.client.get(reverse('academics:intake_list'), {'search': 'no-match'})
        self.assertContains(response, 'No intakes match your search.')

    def test_intake_tabs_and_counts(self):
        response = self.client.get(reverse('academics:intake_detail', args=[self.intake.pk]), {'tab': 'students'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['active_tab'], 'students')
        self.assertEqual(response.context['active_student_count'], 1)
        self.assertContains(response, 'STD-DET-001')

        response = self.client.get(reverse('academics:intake_detail', args=[self.intake.pk]), {'tab': 'bad'})
        self.assertEqual(response.context['active_tab'], 'overview')
