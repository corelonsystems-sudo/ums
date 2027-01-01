from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from academics.models import AcademicSession
from students.models import Student
from .models import FeeStructure, Invoice, InvoiceItem, Payment, PaymentRefund


User = get_user_model()


class FeeApplicabilityTests(TestCase):
    def test_department_target_is_enforced(self):
        from academics.models import Department, Faculty, Programme, StudyLevel

        faculty = Faculty.objects.create(name='Faculty', code='FAC')
        department = Department.objects.create(name='Department', code='DEP', faculty=faculty)
        other_department = Department.objects.create(name='Other', code='OTH', faculty=faculty)
        level, _ = StudyLevel.objects.get_or_create(
            level_number=1,
            defaults={'name': 'Test Degree', 'code': 'TEST-DEG'},
        )
        programme = Programme.objects.create(
            name='Programme',
            code='PROG',
            department=department,
            level=level,
        )
        user = User.objects.create_user(username='fee-student', password='password123')
        student = Student.objects.create(user=user, student_id='S-100', programme=programme)
        session, _ = AcademicSession.objects.get_or_create(name='2026/2027')
        fee = FeeStructure.objects.create(
            name='Department fee',
            fee_type=FeeStructure.FeeType.OTHER,
            session=session,
            amount=Decimal('100.00'),
        )
        fee.departments.add(other_department)

        self.assertFalse(fee.applies_to_student(student))
        fee.departments.set([department])
        self.assertTrue(fee.applies_to_student(student))

    def test_level_target_uses_students_current_year(self):
        from academics.models import Department, Faculty, Programme, StudyLevel, StudyYear

        faculty = Faculty.objects.create(name='Faculty', code='FAC')
        department = Department.objects.create(name='Department', code='DEP', faculty=faculty)
        level, _ = StudyLevel.objects.get_or_create(
            level_number=1,
            defaults={'name': 'Test Degree', 'code': 'TEST-DEG'},
        )
        programme = Programme.objects.create(
            name='Programme',
            code='PROG',
            department=department,
            level=level,
        )
        year, _ = StudyYear.objects.get_or_create(
            code='Y2',
            defaults={'name': 'Year 2', 'level': 2},
        )
        user = User.objects.create_user(username='level-student', password='password123')
        student = Student.objects.create(
            user=user,
            student_id='S-200',
            programme=programme,
            current_year=year,
        )
        session, _ = AcademicSession.objects.get_or_create(name='2026/2027')
        fee = FeeStructure.objects.create(
            name='Second year fee',
            fee_type=FeeStructure.FeeType.OTHER,
            session=session,
            amount=Decimal('100.00'),
            level=200,
        )

        self.assertTrue(fee.applies_to_student(student))


class PaymentValidationTests(TestCase):
    @override_settings(MFA_REQUIRED_ROLES=())
    def test_payment_cannot_exceed_invoice_item_balance(self):
        finance_user = User.objects.create_user(
            username='finance',
            password='password123',
            role=User.Role.FINANCE,
        )
        student_user = User.objects.create_user(username='student', password='password123')
        student = Student.objects.create(user=student_user, student_id='S-300')
        session, _ = AcademicSession.objects.get_or_create(name='2026/2027')
        invoice = Invoice.objects.create(
            student=student,
            session=session,
            total_amount=Decimal('100.00'),
        )
        item = InvoiceItem.objects.create(
            invoice=invoice,
            description='Tuition',
            amount=Decimal('100.00'),
        )
        self.client.force_login(finance_user)

        response = self.client.post(
            f'/finance/payments/record/{invoice.pk}/',
            {
                'amount': '101.00',
                'payment_method': Payment.PaymentMethod.CASH,
                'selected_items': [str(item.pk)],
                f'pay_amount_{item.pk}': '101.00',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())

    def test_approved_refund_reduces_invoice_paid_amount(self):
        finance_user = User.objects.create_user(
            username='refund-finance',
            password='password123',
            role=User.Role.FINANCE,
        )
        student_user = User.objects.create_user(username='refund-student', password='password123')
        student = Student.objects.create(user=student_user, student_id='S-REFUND')
        session, _ = AcademicSession.objects.get_or_create(name='2026/2027')
        invoice = Invoice.objects.create(student=student, session=session, total_amount=Decimal('100.00'))
        payment = Payment.objects.create(
            invoice=invoice,
            student=student,
            amount=Decimal('100.00'),
            payment_method=Payment.PaymentMethod.CASH,
            status=Payment.Status.COMPLETED,
            processed_by=finance_user,
        )
        refund = PaymentRefund.objects.create(
            payment=payment,
            amount=Decimal('40.00'),
            reason='Duplicate payment',
            requested_by=finance_user,
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal('100.00'))
        refund.status = PaymentRefund.Status.APPROVED
        refund.reviewed_by = finance_user
        refund.save()
        invoice.refresh_from_db()
        self.assertEqual(invoice.amount_paid, Decimal('60.00'))
