from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from academics.models import AcademicSession
from students.models import Student
from .models import Hostel, Room, RoomAllocation


class RoomAllocationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='hostel-student', password='safe-pass')
        self.student = Student.objects.create(user=self.user, student_id='H-1')
        self.session = AcademicSession.objects.create(name='2026/2027')
        hostel = Hostel.objects.create(name='Test Hall', code='TH', hostel_type=Hostel.HostelType.MIXED)
        self.room = Room.objects.create(hostel=hostel, room_number='1', capacity=1)

    def test_room_capacity_and_reallocation_after_deallocation(self):
        allocation = RoomAllocation.objects.create(student=self.student, room=self.room, session=self.session)
        self.room.refresh_from_db()
        self.assertEqual(self.room.current_occupancy, 1)
        with self.assertRaises(ValidationError):
            RoomAllocation.objects.create(student=self.student, room=self.room, session=self.session)
        self.assertTrue(allocation.deallocate())
        self.assertFalse(allocation.deallocate())
        replacement = RoomAllocation.objects.create(student=self.student, room=self.room, session=self.session)
        self.assertTrue(replacement.is_active)
