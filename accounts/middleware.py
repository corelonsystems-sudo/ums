"""Audit log middleware — records every authenticated write action."""
import logging
import ipaddress
from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.deprecation import MiddlewareMixin
from django_otp import devices_for_user

logger = logging.getLogger(__name__)


class PrivilegedMFARequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if (
            user.is_authenticated
            and (user.is_superuser or user.role in settings.MFA_REQUIRED_ROLES)
            and not user.is_verified()
        ):
            login_path = reverse('two_factor:login')
            setup_path = reverse('two_factor:setup')
            if not any(devices_for_user(user, confirmed=True)):
                if request.path != setup_path and not request.path.startswith('/account/two_factor/'):
                    return redirect('two_factor:setup')
            elif request.path != login_path:
                return redirect('two_factor:login')
        return self.get_response(request)


class AuditLogMiddleware(MiddlewareMixin):
    WRITE_METHODS = {'POST', 'PUT', 'PATCH', 'DELETE'}

    def process_response(self, request, response):
        if request.method not in self.WRITE_METHODS:
            return response
        if not hasattr(request, 'user') or not request.user.is_authenticated:
            return response
        # Only log successful mutations
        if response.status_code not in (200, 201, 204, 302):
            return response
        try:
            from accounts.models import AuditLog
            path = request.path
            details = {'content_type': request.content_type or ''}
            AuditLog.objects.create(
                user=request.user,
                action=f"{request.method} {path}",
                model_name=_extract_model(path),
                object_id=_extract_id(path),
                details=details,
                ip_address=_get_ip(request),
            )
        except Exception:
            logger.exception('Failed to write audit log for %s %s', request.method, request.path)
        return response


def _get_ip(request):
    remote_addr = request.META.get('REMOTE_ADDR')
    if remote_addr in settings.AUDIT_TRUSTED_PROXIES:
        x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded:
            try:
                return str(ipaddress.ip_address(x_forwarded.split(',')[0].strip()))
            except ValueError:
                logger.warning('Ignoring malformed X-Forwarded-For from trusted proxy %s', remote_addr)
    return remote_addr


def _extract_model(path):
    parts = [p for p in path.strip('/').split('/') if p]
    if len(parts) >= 2:
        return parts[1]
    return ''


def _extract_id(path):
    parts = [p for p in path.strip('/').split('/') if p]
    if len(parts) >= 3:
        return parts[2]
    return ''
