import logging
from django.conf import settings
from django.utils import timezone
from twilio.rest import Client
from .models import SMSLog

logger = logging.getLogger(__name__)


def deliver_sms_log(log_id):
    sms_log = SMSLog.objects.filter(pk=log_id, status=SMSLog.Status.PENDING).first()
    if not sms_log:
        return False
    if (
        settings.SMS_PROVIDER != 'twilio'
        or not settings.TWILIO_ACCOUNT_SID
        or not settings.TWILIO_AUTH_TOKEN
        or not settings.TWILIO_FROM_NUMBER
    ):
        SMSLog.objects.filter(pk=log_id, status=SMSLog.Status.PENDING).update(status=SMSLog.Status.FAILED)
        logger.error('SMS %s was not sent because Twilio is not fully configured.', log_id)
        return False
    claimed = SMSLog.objects.filter(pk=log_id, status=SMSLog.Status.PENDING).update(
        status=SMSLog.Status.SENDING
    )
    if not claimed:
        return False
    try:
        message = Client(
            settings.TWILIO_ACCOUNT_SID,
            settings.TWILIO_AUTH_TOKEN,
        ).messages.create(
            body=sms_log.message,
            from_=settings.TWILIO_FROM_NUMBER,
            to=sms_log.recipient_phone,
        )
    except Exception:
        SMSLog.objects.filter(pk=log_id, status=SMSLog.Status.SENDING).update(
            status=SMSLog.Status.FAILED
        )
        logger.exception('Twilio delivery failed for SMS log %s.', log_id)
        return False
    SMSLog.objects.filter(pk=log_id, status=SMSLog.Status.SENDING).update(
        status=SMSLog.Status.SENT,
        sent_at=timezone.now(),
        provider_reference=message.sid,
    )
    return True
