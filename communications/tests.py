from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from .models import Message, SMSLog
from .services import deliver_sms_log


User = get_user_model()


class MessagePrivacyTests(TestCase):
    def test_unrelated_user_cannot_read_message_by_id(self):
        sender = User.objects.create_user(username='sender', password='password123')
        recipient = User.objects.create_user(username='recipient', password='password123')
        stranger = User.objects.create_user(username='stranger', password='password123')
        message = Message.objects.create(
            sender=sender,
            recipient=recipient,
            subject='Private',
            body='Private message body',
        )
        self.client.force_login(stranger)

        response = self.client.get(f'/communications/message/{message.pk}/')

        self.assertEqual(response.status_code, 404)


class SMSDeliveryTests(TestCase):
    @override_settings(
        SMS_PROVIDER='twilio',
        TWILIO_ACCOUNT_SID='',
        TWILIO_AUTH_TOKEN='',
        TWILIO_FROM_NUMBER='',
    )
    def test_unconfigured_provider_does_not_mark_sms_sent(self):
        sms_log = SMSLog.objects.create(
            recipient_phone='+256700000000',
            message='Test',
        )

        self.assertFalse(deliver_sms_log(sms_log.pk))
        sms_log.refresh_from_db()
        self.assertEqual(sms_log.status, SMSLog.Status.FAILED)
