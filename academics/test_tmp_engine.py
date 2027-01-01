from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model

@override_settings(MFA_REQUIRED_ROLES=())
class EngineTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username='engadmin', password='pass', role='admin')
        self.client = Client()
        self.client.force_login(self.user)

    def test_edit_book_get_and_post(self):
        from library.models import Book
        book = Book.objects.create(title='Old', isbn='111', author='A', total_copies=3, available_copies=3)
        r = self.client.get(f'/quick-edit/edit_book/{book.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Old', r.content.decode())
        r = self.client.post(f'/quick-edit/edit_book/{book.pk}/', {'title':'New Title','author':'A','isbn':'111','total_copies':'5'})
        self.assertTrue(r.json()['success'])
        book.refresh_from_db()
        self.assertEqual(book.title, 'New Title')
        self.assertEqual(book.total_copies, 5)

    def test_edit_user_role_and_active(self):
        User = get_user_model()
        u = User.objects.create_user(username='target', password='x', role='student')
        r = self.client.post(f'/quick-edit/edit_user/{u.pk}/', {
            'first_name':'Edited','last_name':'User','email':'e@x.com','role':'finance'})
        self.assertTrue(r.json()['success'])
        u.refresh_from_db()
        self.assertEqual(u.role, 'finance')
        self.assertFalse(u.is_active)

    def test_delete_room(self):
        from hostel.models import Hostel, Room
        h = Hostel.objects.create(name='HD', code='HD', hostel_type='mixed')
        room = Room.objects.create(hostel=h, room_number='D1', capacity=2)
        r = self.client.post(f'/quick-delete/delete_room/{room.pk}/')
        self.assertTrue(r.json()['success'])
        self.assertFalse(Room.objects.filter(pk=room.pk).exists())

    def test_delete_permission_denied_for_students(self):
        User = get_user_model()
        stu = User.objects.create_user(username='stu', password='x', role='student')
        self.client.force_login(stu)
        from library.models import Book
        book = Book.objects.create(title='P', isbn='222', author='A', total_copies=1, available_copies=1)
        r = self.client.post(f'/quick-delete/delete_book/{book.pk}/')
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())

    def test_hostel_edit(self):
        from hostel.models import Hostel
        h = Hostel.objects.create(name='HE', code='HE', hostel_type='male', is_active=True)
        r = self.client.post(f'/quick-edit/edit_hostel/{h.pk}/', {'name':'HE2','code':'HE','hostel_type':'mixed','total_capacity':'80'})
        self.assertTrue(r.json()['success'])
        h.refresh_from_db()
        self.assertEqual(h.name, 'HE2')
        self.assertFalse(h.is_active)  # checkbox unchecked
