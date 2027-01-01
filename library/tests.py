from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from .models import Book, Borrowing


class BorrowingInventoryTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='library-user', password='safe-pass')
        self.book = Book.objects.create(
            title='Test Book',
            isbn='9780000000001',
            author='Test Author',
            total_copies=1,
            available_copies=1,
        )

    def test_checkout_enforces_inventory_and_return_is_idempotent(self):
        borrowing = Borrowing.objects.create(
            book=self.book,
            borrower=self.user,
            due_date=timezone.now().date() + timedelta(days=14),
        )
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 0)
        with self.assertRaises(ValidationError):
            Borrowing.objects.create(
                book=self.book,
                borrower=self.user,
                due_date=timezone.now().date() + timedelta(days=14),
            )
        self.assertTrue(borrowing.return_book())
        self.assertFalse(borrowing.return_book())
        self.book.refresh_from_db()
        self.assertEqual(self.book.available_copies, 1)
