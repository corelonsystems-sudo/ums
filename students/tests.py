import base64
import tempfile
from datetime import date

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, modify_settings, override_settings
from django.urls import reverse

from .models import AcademicYearEnrollment, Enrollment, Student
from academics.models import AcademicSession, Course, CourseAllocation, Department, Faculty, GradeScale, Programme, StudyLevel, StudySemester, StudyYear, StudentResult
from hostel.models import Hostel, Room, RoomAllocation
from library.models import Book, Borrowing
from staff.models import StaffProfile


TINY_PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)


@override_settings(MFA_REQUIRED_ROLES=())
class StudentListPageTests(TestCase):
    def test_admin_can_render_student_directory(self):
        user = get_user_model().objects.create_user(
            username='student-list-admin',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('students:student_list'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'students/student_list.html')
        self.assertEqual(response.context['summary']['total'], 0)

    def test_invalid_page_size_falls_back_to_seven(self):
        user = get_user_model().objects.create_user(
            username='student-list-admin-size',
            password='test-password',
            role='admin',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('students:student_list'), {'per_page': '500'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['per_page'], '7')

    @modify_settings(MIDDLEWARE={'remove': 'accounts.middleware.PrivilegedMFARequiredMiddleware'})
    def test_superuser_with_student_role_can_see_student_directory(self):
        user_model = get_user_model()
        superuser = user_model.objects.create_superuser(
            username='student-role-superuser',
            password='test-password',
            role='student',
        )
        student_user = user_model.objects.create_user(
            username='visible-student',
            password='test-password',
            first_name='Visible',
            last_name='Student',
            role='student',
        )
        Student.objects.create(user=student_user, student_id='STU-12345')
        self.client.force_login(superuser)

        response = self.client.get(reverse('students:student_list'), {'search': '123'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['summary']['total'], 1)
        self.assertContains(response, 'STU-12345')


@override_settings(MFA_REQUIRED_ROLES=())
class StudentCreationTests(TestCase):
    def test_admin_can_create_student_with_phone_number(self):
        user_model = get_user_model()
        admin = user_model.objects.create_user(
            username='student-create-admin',
            password='test-password',
            role='admin',
        )
        self.client.force_login(admin)
        for index in range(10):
            existing_user = user_model.objects.create_user(
                username=f'existing-student-{index}',
                password='test-password',
                role='student',
            )
            Student.objects.create(user=existing_user, student_id=f'STU-000{index}')

        response = self.client.post(reverse('students:student_create'), {
            'first_name': 'Amina',
            'last_name': 'Nabirye',
            'email': 'amina.nabirye@example.edu',
            'phone': '+256700123456',
            'student_id': 'ZZZ-TEST-001',
            'status': 'active',
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        student_user = user_model.objects.get(email='amina.nabirye@example.edu')
        self.assertEqual(student_user.phone_number, '+256700123456')
        self.assertEqual(response.json()['student_number'], 'ZZZ-TEST-001')

        first_page = self.client.get(reverse('students:student_list'))
        self.assertNotIn(student_user.student_profile, first_page.context['students'])
        filtered_page = self.client.get(reverse('students:student_list'), {'search': 'ZZZ-TEST-001'})
        self.assertContains(filtered_page, 'ZZZ-TEST-001')


@override_settings(MFA_REQUIRED_ROLES=())
class CourseRegistrationLinkageTests(TestCase):
    def test_course_registration_links_enrollments_to_academic_year_enrollment(self):
        user_model = get_user_model()
        student_user = user_model.objects.create_user(
            username='linked-registration-student',
            password='test-password',
            role='student',
        )
        faculty = Faculty.objects.create(name='Faculty of Computing', code='FCOMP')
        department = Department.objects.create(name='Software Engineering', code='SWE', faculty=faculty)
        study_level = StudyLevel.objects.first()
        if not study_level:
            study_level = StudyLevel.objects.create(name="Bachelor's Degree", code='BSC', level_number=3)
        programme = Programme.objects.create(
            name='BSc Software Engineering',
            code='BSWE',
            department=department,
            level=study_level,
        )
        student = Student.objects.create(
            user=student_user,
            student_id='STU-LINK-001',
            programme=programme,
        )
        session = AcademicSession.objects.create(name='2027/2028', is_current=True)
        year_one = StudyYear.objects.filter(level=1).first() or StudyYear.objects.create(code='Y1', name='Year 1', level=1)
        semester_one = StudySemester.objects.filter(number=1).first() or StudySemester.objects.create(code='S1', name='Semester 1', number=1)
        course = Course.objects.create(
            code='SWE101',
            title='Introduction to Software Engineering',
            department=department,
            semester=semester_one,
            level=100,
        )
        course.programme.add(programme)
        self.client.force_login(student_user)

        response = self.client.post(reverse('students:course_registration'), {
            'action': 'enroll_semester',
            'semester': semester_one.pk,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        enrollment = Enrollment.objects.get(student=student, course=course, semester=semester_one)
        self.assertIsNotNone(enrollment.academic_year_enrollment)
        self.assertEqual(enrollment.academic_year_enrollment.academic_session, session)
        self.assertEqual(enrollment.academic_year_enrollment.year_of_study, year_one)
        self.assertEqual(enrollment.academic_year_enrollment.semester_number, semester_one)


@override_settings(MFA_REQUIRED_ROLES=())
class StudentProfilePictureTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.TemporaryDirectory()
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.media_override.enable()
        self.admin = get_user_model().objects.create_user(
            username='photo-admin',
            password='test-password',
            role='admin',
        )
        self.client.force_login(self.admin)

    def tearDown(self):
        self.media_override.disable()
        self.media_dir.cleanup()

    def png_upload(self, name='avatar.png'):
        return SimpleUploadedFile(name, TINY_PNG, content_type='image/png')

    def test_create_student_with_valid_profile_picture(self):
        response = self.client.post(reverse('students:student_create'), {
            'first_name': 'Photo',
            'last_name': 'Student',
            'email': 'photo.student@example.edu',
            'phone': '+256700123456',
            'student_id': 'STU-PHOTO-001',
            'status': 'active',
            'profile_picture': self.png_upload(),
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        student_user = get_user_model().objects.get(email='photo.student@example.edu')
        self.assertTrue(student_user.profile_picture)
        self.assertTrue(student_user.profile_picture.name.startswith('profiles/'))
        with student_user.profile_picture.open('rb') as stored_file:
            self.assertEqual(stored_file.read(), TINY_PNG)

    def test_create_student_rejects_invalid_profile_picture_type(self):
        invalid_upload = SimpleUploadedFile('notes.txt', b'not an image', content_type='text/plain')

        response = self.client.post(reverse('students:student_create'), {
            'first_name': 'Invalid',
            'last_name': 'Photo',
            'email': 'invalid.photo@example.edu',
            'student_id': 'STU-PHOTO-INVALID',
            'status': 'active',
            'profile_picture': invalid_upload,
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload['success'])
        self.assertIn('profile_picture', payload['errors'])
        self.assertFalse(get_user_model().objects.filter(email='invalid.photo@example.edu').exists())

    def test_edit_student_replaces_profile_picture_and_preserves_it_without_new_upload(self):
        user_model = get_user_model()
        level = StudyLevel.objects.create(name="Photo Test Degree", code='PTD', level_number=99)
        faculty = Faculty.objects.create(name='Photo Faculty', code='PF')
        department = Department.objects.create(name='Photo Department', code='PD', faculty=faculty)
        programme = Programme.objects.create(
            name='Photo Programme',
            code='PP',
            department=department,
            level=level,
        )
        year = StudyYear.objects.create(code='Y1', name='Year 1', level=1)
        semester = StudySemester.objects.create(code='S1', name='Semester 1', number=1)
        student_user = user_model.objects.create_user(
            username='editable-photo-student',
            password='test-password',
            first_name='Editable',
            last_name='Student',
            email='editable.photo@example.edu',
            role='student',
        )
        student = Student.objects.create(
            user=student_user,
            student_id='STU-PHOTO-EDIT',
            programme=programme,
            current_year=year,
            current_semester_number=semester,
            status='active',
        )
        edit_url = reverse('students:student_edit', args=[student.pk])
        response = self.client.get(edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('enctype="multipart/form-data"', response.json()['html'])
        self.assertIn('name="profile_picture"', response.json()['html'])

        def edit_payload(upload=None):
            payload = {
                'programme': str(programme.pk),
                'current_year': str(year.pk),
                'current_semester_number': str(semester.pk),
                'intake': '',
                'admission_date': '2026-01-01',
                'expected_graduation': '',
                'status': 'active',
                'nationality': '',
                'guardian_name': '',
                'guardian_phone': '',
                'guardian_email': '',
                'guardian_relationship': '',
                'blood_group': '',
                'medical_conditions': '',
                'first_name': 'Editable',
                'last_name': 'Student',
                'email': 'editable.photo@example.edu',
                'phone_number': '',
                'date_of_birth': '',
                'gender': '',
                'address': '',
            }
            if upload is not None:
                payload['profile_picture'] = upload
            return payload

        response = self.client.post(edit_url, edit_payload(self.png_upload('old.png')))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        student_user.refresh_from_db()
        self.assertTrue(student_user.profile_picture.name.endswith('old.png'))

        response = self.client.post(edit_url, edit_payload(self.png_upload('new.png')))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        student_user.refresh_from_db()
        self.assertTrue(student_user.profile_picture.name.endswith('new.png'))
        with student_user.profile_picture.open('rb') as stored_file:
            self.assertEqual(stored_file.read(), TINY_PNG)

        response = self.client.post(edit_url, edit_payload())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'], response.json())
        student_user.refresh_from_db()
        self.assertTrue(student_user.profile_picture.name.endswith('new.png'))

    def test_edit_student_rejects_oversize_profile_picture(self):
        user_model = get_user_model()
        student_user = user_model.objects.create_user(
            username='oversize-photo-student',
            password='test-password',
            first_name='Oversize',
            last_name='Student',
            email='oversize.photo@example.edu',
            role='student',
        )
        student = Student.objects.create(user=student_user, student_id='STU-PHOTO-BIG')
        oversized = SimpleUploadedFile('large.png', b'0' * (2 * 1024 * 1024 + 1), content_type='image/png')

        response = self.client.post(reverse('students:student_edit', args=[student.pk]), {
            'first_name': 'Oversize',
            'last_name': 'Student',
            'email': 'oversize.photo@example.edu',
            'profile_picture': oversized,
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload['success'])
        self.assertIn('profile_picture', payload['errors'])
        student_user.refresh_from_db()
        self.assertFalse(student_user.profile_picture)


@override_settings(MFA_REQUIRED_ROLES=())
class StudentDetailPageTests(TestCase):
    def test_admin_can_render_student_profile_layout(self):
        user_model = get_user_model()
        admin = user_model.objects.create_user(
            username='student-detail-admin',
            password='test-password',
            role='admin',
        )
        student_user = user_model.objects.create_user(
            username='profile-student',
            password='test-password',
            first_name='Amina',
            last_name='Nabirye',
            email='amina.profile@example.edu',
            phone_number='+256700000001',
            role='student',
        )
        student = Student.objects.create(user=student_user, student_id='STU-PROFILE-001')
        self.client.force_login(admin)

        response = self.client.get(reverse('students:student_detail', args=[student.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<h1>Student Profile</h1>', html=True)
        self.assertContains(response, 'Dashboard')
        self.assertContains(response, 'Students')
        self.assertContains(response, 'Back to Students')
        self.assertContains(response, 'Edit Student')
        self.assertContains(response, 'Print ID Card')
        self.assertContains(response, 'Academic Performance')
        self.assertContains(response, 'Performance Overview')
        for label in ('Personal Details', 'Medical', 'Library', 'Hostel', 'Discipline', 'Activities', 'Fees'):
            self.assertContains(response, label)
        self.assertContains(response, 'id="performance-semester-filter"')
        self.assertContains(response, 'id="performance-course-filter"')
        self.assertContains(response, 'id="performance-grade-filter"')
        self.assertContains(response, 'name="tab" value="overview"')
        self.assertContains(response, 'Print Report')
        self.assertEqual(response.context['performance_result_count'], 0)
        self.assertContains(response, 'Excellent')
        self.assertContains(response, 'Fail')
        self.assertContains(response, 'Attendance Summary')
        self.assertContains(response, '<span>Late</span>', html=True)
        self.assertContains(response, 'Student Status')
        self.assertContains(response, 'Quick Actions')
        self.assertContains(response, 'STU-PROFILE-001')
        self.assertContains(response, 'amina.profile@example.edu')
        self.assertContains(response, '+256700000001')
        self.assertContains(response, 'data:image/png;base64,')
        self.assertContains(response, 'profile-barcode-visual')
        self.assertEqual(response.context['attendance_summary']['late'], 0)

    def test_student_self_service_view_hides_edit_action(self):
        user_model = get_user_model()
        student_user = user_model.objects.create_user(
            username='self-service-student',
            password='test-password',
            first_name='Self',
            last_name='Service',
            role='student',
        )
        student = Student.objects.create(user=student_user, student_id='STU-SELF-001')
        self.client.force_login(student_user)

        response = self.client.get(reverse('students:student_detail', args=[student.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Back to Students')
        self.assertNotContains(response, 'Edit Student')

    def _create_profile_student(self, username='detail-profile-student'):
        user_model = get_user_model()
        admin = user_model.objects.create_user(
            username=f'{username}-admin',
            password='test-password',
            role='admin',
        )
        student_user = user_model.objects.create_user(
            username=username,
            password='test-password',
            first_name='Detail',
            last_name='Student',
            role='student',
        )
        student = Student.objects.create(user=student_user, student_id=f'{username[:14].upper()}-001')
        self.client.force_login(admin)
        return student, student_user

    def test_added_profile_sections_render_empty_states(self):
        student, _student_user = self._create_profile_student('empty-section-student')
        detail_url = reverse('students:student_detail', args=[student.pk])

        expected_empty_states = {
            'medical': 'No medical information has been recorded',
            'library': 'No library borrowing records are available',
            'hostel': 'No hostel room allocations are available',
            'discipline': 'No discipline records are available',
            'activities': 'No activities, clubs, sports, or leadership records are available',
        }
        for tab, message in expected_empty_states.items():
            with self.subTest(tab=tab):
                response = self.client.get(detail_url, {'tab': tab})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, message)

        response = self.client.get(detail_url, {'tab': 'personal'})
        self.assertContains(response, 'Personal Details')
        self.assertContains(response, 'Detail Student')
        self.assertContains(response, 'Parents/Guardians')
        self.assertContains(response, 'No parent or guardian details have been recorded')

    def test_enrollments_group_into_collapsible_year_semester_rows(self):
        student, _student_user = self._create_profile_student('grouped-enrollment-student')
        session = AcademicSession.objects.create(name='2026/2027')
        year_one = StudyYear.objects.create(code='Y1', name='Year 1', level=1)
        semester_one = StudySemester.objects.create(code='S1', name='Semester 1', number=1)
        faculty = Faculty.objects.create(name='Faculty of Business', code='BUS')
        department = Department.objects.create(name='Business Administration', code='BA', faculty=faculty)
        study_level = StudyLevel.objects.filter(code='BSC').first() or StudyLevel.objects.first()
        programme = Programme.objects.create(
            name='Bachelor of Business Administration',
            code='BBA',
            department=department,
            level=study_level,
        )
        student.programme = programme
        student.save(update_fields=['programme'])
        course_one = Course.objects.create(
            code='BA101', title='Principles of Management', department=department,
            semester=semester_one, level=100,
        )
        course_two = Course.objects.create(
            code='BA102', title='Business Communication', department=department,
            semester=semester_one, level=100,
        )
        available_course = Course.objects.create(
            code='BA103', title='Introduction to Accounting', department=department,
            semester=semester_one, level=100,
        )
        for course in (course_one, course_two, available_course):
            course.programme.add(programme)
        year_enrollment = AcademicYearEnrollment.objects.create(
            student=student,
            academic_session=session,
            year_of_study=year_one,
            semester_number=semester_one,
        )
        Enrollment.objects.create(
            student=student,
            course=course_one,
            semester=semester_one,
            academic_year_enrollment=year_enrollment,
        )
        Enrollment.objects.create(
            student=student,
            course=course_two,
            semester=semester_one,
            academic_year_enrollment=year_enrollment,
            is_retake=True,
        )
        staff_user = get_user_model().objects.create_user(
            username='grouped-enrollment-lecturer',
            password='test-password',
            role='lecturer',
        )
        staff = StaffProfile.objects.create(user=staff_user, staff_id='STAFF-GROUP-001')
        allocation = CourseAllocation.objects.create(course=course_one, lecturer=staff, semester=semester_one)
        GradeScale.objects.create(grade='A', min_score=80, max_score=100, grade_point=4)
        result = StudentResult.objects.create(
            student=student,
            course_allocation=allocation,
            ca_score=30,
            exam_score=50,
            total_score=80,
            grade='A',
            grade_point=4,
            approval_status=StudentResult.ApprovalStatus.PUBLISHED,
            is_published=True,
        )

        response = self.client.get(reverse('students:student_detail', args=[student.pk]), {'tab': 'enrollments'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['enrollment_groups']), 1)
        group = response.context['enrollment_groups'][0]
        self.assertEqual(group['year_label'], 'Year 1')
        self.assertEqual(group['semester_label'], 'Semester 1')
        self.assertEqual(group['session_name'], '2026/2027')
        self.assertEqual(group['course_count'], 2)
        self.assertEqual(group['total_credits'], 6)
        self.assertEqual(group['passed_count'], 1)
        self.assertEqual(group['pending_count'], 1)
        self.assertEqual(group['retake_count'], 1)
        self.assertEqual([course.pk for course in group['available_courses']], [available_course.pk])
        self.assertTrue(group['expanded'])
        self.assertContains(response, 'enrollment-group-active')
        self.assertContains(response, 'enrollment-group-toggle')
        self.assertContains(response, 'data-bs-toggle="collapse"')
        self.assertContains(response, 'Year 1 · Semester 1')
        self.assertContains(response, '2 Courses')
        self.assertContains(response, '6 Credits')
        self.assertContains(response, '1 Passed · 1 Retake')
        self.assertContains(response, 'name="enrollment_status"')
        self.assertContains(response, 'View Results')
        self.assertContains(response, 'Print Enrollment')
        self.assertContains(response, 'Add Course')
        self.assertContains(response, 'name="course_ids"')
        self.assertContains(response, 'BA103')
        self.assertContains(response, 'Passed')
        self.assertContains(response, 'Principles of Management')
        self.assertContains(response, 'Business Communication')

        filtered_response = self.client.get(
            reverse('students:student_detail', args=[student.pk]),
            {'tab': 'enrollments', 'enrollment_status': 'completed'},
        )
        self.assertEqual(len(filtered_response.context['enrollment_groups']), 0)
        self.assertContains(filtered_response, 'No enrollments match the selected status.')

        transcript_response = self.client.get(
            reverse('students:student_detail', args=[student.pk]),
            {'tab': 'results', 'result_semester': semester_one.pk},
        )
        self.assertEqual(list(transcript_response.context['results']), [result])
        self.assertContains(transcript_response, 'Filtered: Semester 1')

        fragment_response = self.client.get(reverse('students:student_enroll_semester', args=[student.pk]), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(fragment_response.status_code, 200)
        self.assertContains(fragment_response, 'id="enrollmentStudentMeta"')
        self.assertContains(fragment_response, 'Detail Student')
        self.assertContains(fragment_response, student.student_id)
        self.assertContains(fragment_response, 'Year 1 · Semester 1 · 2026/2027')
        self.assertNotContains(fragment_response, 'enroll-student-summary')

        post_response = self.client.post(reverse('students:student_enroll_semester', args=[student.pk]), {
            'academic_session': session.pk,
            'year_of_study': year_one.pk,
            'semester_number': semester_one.pk,
            'course_ids': [available_course.pk],
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(post_response.status_code, 200)
        self.assertTrue(post_response.json()['success'], post_response.json())
        added_enrollment = Enrollment.objects.get(student=student, course=available_course, semester=semester_one)
        self.assertEqual(added_enrollment.academic_year_enrollment, year_enrollment)



    def test_student_id_card_print_page_renders_important_details(self):
        student, student_user = self._create_profile_student('print-id-student')
        student_user.date_of_birth = date(2004, 5, 6)
        student_user.save(update_fields=['date_of_birth'])
        student.expected_graduation = date(2028, 6, 30)
        student.save(update_fields=['expected_graduation'])

        response = self.client.get(reverse('students:student_id_card', args=[student.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'students/student_id_card.html')
        self.assertContains(response, 'Student ID Card')
        self.assertContains(response, 'Detail Student')
        self.assertContains(response, student.student_id)
        self.assertContains(response, '06/05/2004')
        self.assertContains(response, '30/06/2028')
        self.assertContains(response, 'data:image/png;base64')
        self.assertContains(response, 'Not assigned')

        other_user = get_user_model().objects.create_user(
            username='other-print-id-student',
            password='test-password',
            role='student',
        )
        Student.objects.create(user=other_user, student_id='OTHER-ID-001')
        self.client.force_login(other_user)
        forbidden_response = self.client.get(reverse('students:student_id_card', args=[student.pk]))
        self.assertEqual(forbidden_response.status_code, 302)
        self.assertIn(reverse('accounts:dashboard'), forbidden_response['Location'])

    def test_library_and_hostel_tabs_render_populated_records(self):
        student, student_user = self._create_profile_student('populated-section-student')
        detail_url = reverse('students:student_detail', args=[student.pk])

        book = Book.objects.create(
            title='Introduction to University Studies',
            isbn='9780000000001',
            author='Academic Author',
            total_copies=1,
            available_copies=1,
        )
        Borrowing.objects.create(book=book, borrower=student_user, due_date='2027-01-15')
        response = self.client.get(detail_url, {'tab': 'library'})
        self.assertContains(response, 'Introduction to University Studies')
        self.assertContains(response, 'Borrowed')

        session = AcademicSession.objects.create(name='2026/2027')
        hostel = Hostel.objects.create(name='North Hall', code='NH', hostel_type='mixed')
        room = Room.objects.create(hostel=hostel, room_number='A1', capacity=2)
        RoomAllocation.objects.create(student=student, room=room, session=session)
        response = self.client.get(detail_url, {'tab': 'hostel'})
        self.assertContains(response, 'North Hall')
        self.assertContains(response, 'Room A1')
        self.assertContains(response, '2026/2027')

    def test_overview_filters_apply_consistently_to_results_average_and_bands(self):
        student, _student_user = self._create_profile_student('filtered-result-student')
        user_model = get_user_model()
        staff_user = user_model.objects.create_user(
            username='filter-lecturer',
            password='test-password',
            role='lecturer',
        )
        staff = StaffProfile.objects.create(user=staff_user, staff_id='STAFF-FILTER-001')
        faculty = Faculty.objects.create(name='Faculty of Science', code='SCI')
        department = Department.objects.create(name='Computer Science', code='CS', faculty=faculty)
        semester_one = StudySemester.objects.create(code='S1', name='Semester 1', number=1)
        semester_two = StudySemester.objects.create(code='S2', name='Semester 2', number=2)
        course_one = Course.objects.create(code='CSC101', title='Programming Foundations', department=department)
        course_two = Course.objects.create(code='CSC102', title='Data Systems', department=department)
        allocation_one = CourseAllocation.objects.create(course=course_one, lecturer=staff, semester=semester_one)
        allocation_two = CourseAllocation.objects.create(course=course_two, lecturer=staff, semester=semester_two)
        GradeScale.objects.create(grade='A', min_score=80, max_score=100, grade_point=4)
        GradeScale.objects.create(grade='C', min_score=60, max_score=69.99, grade_point=2)
        result_one = StudentResult.objects.create(
            student=student,
            course_allocation=allocation_one,
            ca_score=30,
            exam_score=50,
            total_score=80,
            grade='A',
            grade_point=4,
            approval_status=StudentResult.ApprovalStatus.PUBLISHED,
            is_published=True,
        )
        result_two = StudentResult.objects.create(
            student=student,
            course_allocation=allocation_two,
            ca_score=25,
            exam_score=35,
            total_score=60,
            grade='C',
            grade_point=2,
            approval_status=StudentResult.ApprovalStatus.PUBLISHED,
            is_published=True,
        )

        detail_url = reverse('students:student_detail', args=[student.pk])
        self.assertEqual(StudentResult.objects.filter(student=student, is_published=True).count(), 2)
        response = self.client.get(detail_url, {'tab': 'overview'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['performance_result_count'], 2)
        self.assertEqual(float(response.context['performance_average']), 70.0)
        excellent = next(band for band in response.context['score_band_distribution'] if band['label'] == 'Excellent')
        passing = next(band for band in response.context['score_band_distribution'] if band['label'] == 'Pass')
        self.assertEqual(excellent['count'], 1)
        self.assertEqual(passing['count'], 1)
        self.assertEqual(len(response.context['semester_options']), 2)
        self.assertEqual(len(response.context['course_options']), 2)

        response = self.client.get(detail_url, {
            'tab': 'overview',
            'semester': str(semester_one.pk),
        })
        self.assertEqual(list(response.context['performance_results']), [result_one])
        self.assertEqual(response.context['performance_result_count'], 1)
        self.assertEqual(float(response.context['performance_average']), 80.0)
        excellent = next(band for band in response.context['score_band_distribution'] if band['label'] == 'Excellent')
        passing = next(band for band in response.context['score_band_distribution'] if band['label'] == 'Pass')
        self.assertEqual(excellent['count'], 1)
        self.assertEqual(passing['count'], 0)
        self.assertContains(response, 'value="overview"')
        self.assertContains(response, 'selected')

        response = self.client.get(detail_url, {
            'tab': 'overview',
            'course': str(course_two.pk),
            'grade': 'C',
        })
        self.assertEqual(list(response.context['performance_results']), [result_two])
        self.assertEqual(float(response.context['performance_average']), 60.0)

        response = self.client.get(detail_url, {'tab': 'overview', 'course': str(course_one.pk), 'grade': 'C'})
        self.assertEqual(response.context['performance_result_count'], 0)
        self.assertEqual(float(response.context['performance_average']), 0.0)
