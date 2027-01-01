from celery import shared_task
from .services import deliver_sms_log


@shared_task
def deliver_sms(log_id):
    return deliver_sms_log(log_id)
