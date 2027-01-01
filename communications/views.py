from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages as django_messages
from django.utils import timezone
from django.db.models import Q
from django.core.exceptions import ValidationError
from accounts.decorators import role_required
from .models import Announcement, Message, Notification
from ums_core.pagination import paginate_list


@login_required
def announcements(request):
    user = request.user
    announcements_qs = Announcement.objects.filter(
        is_published=True,
        publish_date__lte=timezone.now(),
    ).filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=timezone.now()))

    if user.is_student:
        from students.models import Student
        department_id = Student.objects.filter(user=user).values_list('programme__department_id', flat=True).first()
        announcements_qs = announcements_qs.filter(
            Q(target_audience__in=['all', 'students']) |
            Q(target_audience='department', target_department_id=department_id)
        )
    elif user.is_lecturer:
        from staff.models import StaffProfile
        department_id = StaffProfile.objects.filter(user=user).values_list('department_id', flat=True).first()
        announcements_qs = announcements_qs.filter(
            Q(target_audience__in=['all', 'staff', 'lecturers']) |
            Q(target_audience='department', target_department_id=department_id)
        )
    else:
        announcements_qs = announcements_qs.filter(target_audience__in=['all', 'staff'])

    search = request.GET.get('search', '').strip()
    audience_filter = request.GET.get('audience', '')
    priority_filter = request.GET.get('priority', '')
    if search:
        announcements_qs = announcements_qs.filter(Q(title__icontains=search) | Q(content__icontains=search))
    if audience_filter:
        announcements_qs = announcements_qs.filter(target_audience=audience_filter)
    if priority_filter:
        announcements_qs = announcements_qs.filter(priority=priority_filter)

    summary = {
        'total': announcements_qs.count(),
        'urgent': announcements_qs.filter(priority='urgent').count(),
        'high': announcements_qs.filter(priority='high').count(),
        'everyone': announcements_qs.filter(target_audience='all').count(),
        'departmental': announcements_qs.filter(target_audience='department').count(),
    }
    communication_activity = Message.objects.filter(
        Q(sender=user) | Q(recipient=user)
    ).select_related('sender', 'recipient')[:5]
    page_obj, per_page, query_params = paginate_list(request, announcements_qs.order_by('-publish_date'))
    return render(request, 'communications/announcements.html', {
        'announcements': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'summary': summary,
        'audiences': Announcement.TargetAudience.choices,
        'priorities': Announcement.Priority.choices,
        'search': search,
        'audience_filter': audience_filter,
        'priority_filter': priority_filter,
        'communication_activity': communication_activity,
    })


@login_required
@role_required(['admin', 'registrar', 'lecturer'])
def create_announcement(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        content = request.POST.get('content')
        target = request.POST.get('target_audience', 'all')
        priority = request.POST.get('priority', 'normal')
        target_department_id = request.POST.get('target_department') or None
        if target == Announcement.TargetAudience.DEPARTMENT and not target_department_id:
            messages.error(request, 'Choose a department for a department announcement.')
            return render(request, 'communications/create_announcement.html')

        Announcement.objects.create(
            title=title,
            content=content,
            author=request.user,
            target_audience=target,
            priority=priority,
            target_department_id=target_department_id,
        )
        django_messages.success(request, 'Announcement published successfully.')
        return redirect('communications:announcements')

    return render(request, 'communications/create_announcement.html')


@login_required
def inbox(request):
    received = Message.objects.filter(recipient=request.user).select_related('sender').order_by('-sent_at')
    unread_count = received.filter(is_read=False).count()
    page_obj, per_page, query_params = paginate_list(request, received)
    return render(request, 'communications/inbox.html', {
        'directory_stats': [
            {'label': 'Received', 'value': received.count(), 'icon': 'bi-inbox', 'color': 'stat-blue', 'note': 'Total messages'},
            {'label': 'Unread', 'value': unread_count, 'icon': 'bi-envelope', 'color': 'stat-orange', 'note': 'Need attention'},
        ],
        'recent_items': Message.objects.filter(recipient=request.user).order_by('-pk')[:5],

        'messages_list': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'unread_count': unread_count,
    })


@login_required
def sent_messages(request):
    sent = Message.objects.filter(sender=request.user).select_related('recipient').order_by('-sent_at')
    page_obj, per_page, query_params = paginate_list(request, sent)
    return render(request, 'communications/sent.html', {
        'directory_stats': [
            {'label': 'Sent Messages', 'value': sent.count(), 'icon': 'bi-send', 'color': 'stat-blue', 'note': 'Total sent'},
        ],
        'recent_items': Message.objects.filter(sender=request.user).order_by('-pk')[:5],

        'messages_list': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
    })


@login_required
def compose_message(request):
    if request.method == 'POST':
        from accounts.models import User
        recipient_id = request.POST.get('recipient')
        subject = request.POST.get('subject')
        body = request.POST.get('body')

        recipient = get_object_or_404(User, pk=recipient_id)
        Message.objects.create(
            sender=request.user,
            recipient=recipient,
            subject=subject,
            body=body,
        )
        Notification.objects.create(
            user=recipient,
            title='New Message',
            message=f'You have a new message from {request.user.get_full_name()}',
            link='/communications/inbox/',
        )
        django_messages.success(request, 'Message sent successfully.')
        return redirect('communications:inbox')

    from accounts.models import User
    users = User.objects.filter(is_active=True).exclude(id=request.user.id)
    return render(request, 'communications/compose.html', {'users': users})


@login_required
def read_message(request, pk):
    message = get_object_or_404(
        Message.objects.filter(Q(recipient=request.user) | Q(sender=request.user)),
        pk=pk,
    )
    if message.recipient == request.user and not message.is_read:
        message.is_read = True
        message.read_at = timezone.now()
        message.save()
    return render(request, 'communications/read_message.html', {'message': message})


@login_required
def notifications_view(request):
    notifications = Notification.objects.filter(user=request.user)
    unread = notifications.filter(is_read=False)
    if request.method == 'POST':
        unread.update(is_read=True)
        django_messages.success(request, 'All notifications marked as read.')
        return redirect('communications:notifications')
    page_obj, per_page, query_params = paginate_list(request, notifications.order_by('-created_at'))
    return render(request, 'communications/notifications.html', {
        'directory_stats': [
            {'label': 'Notifications', 'value': notifications.count(), 'icon': 'bi-bell', 'color': 'stat-blue', 'note': 'Total notifications'},
            {'label': 'Unread', 'value': unread.count(), 'icon': 'bi-bell-fill', 'color': 'stat-orange', 'note': 'Not yet read'},
        ],
        'recent_items': Notification.objects.filter(user=request.user).order_by('-pk')[:5],

        'notifications': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'unread_count': unread.count(),
    })
