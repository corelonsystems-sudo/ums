from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import models
from accounts.decorators import role_required
from .models import Hostel, Room, RoomAllocation, MaintenanceRequest
from ums_core.pagination import paginate_list


@login_required
@role_required(['admin', 'hostel_manager'])
def hostel_dashboard(request):
    hostels = Hostel.objects.filter(is_active=True)
    search = request.GET.get('search', '').strip()
    type_filter = request.GET.get('hostel_type', '')
    if search:
        hostels = hostels.filter(models.Q(name__icontains=search) | models.Q(code__icontains=search))
    if type_filter:
        hostels = hostels.filter(hostel_type=type_filter)
    total_capacity = sum(h.total_capacity for h in hostels)
    total_occupied = sum(h.occupied_beds for h in hostels)
    pending_maintenance = MaintenanceRequest.objects.filter(status='pending').count()
    active_allocations = RoomAllocation.objects.filter(is_active=True)
    page_obj, per_page, query_params = paginate_list(request, hostels.order_by('name'))
    return render(request, 'hostel/dashboard.html', {
        'hostels': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'total_capacity': total_capacity,
        'total_occupied': total_occupied,
        'available_beds': max(total_capacity - total_occupied, 0),
        'occupancy_rate': round((total_occupied / total_capacity * 100), 1) if total_capacity > 0 else 0,
        'pending_maintenance': pending_maintenance,
        'active_allocations_count': active_allocations.count(),
        'recent_allocations': active_allocations.select_related('student__user', 'room__hostel')[:5],
        'hostel_types': Hostel.HostelType.choices,
        'search': search,
        'type_filter': type_filter,
    })


@login_required
@role_required(['admin', 'hostel_manager'])
def hostel_detail(request, pk):
    hostel = get_object_or_404(Hostel, pk=pk)
    rooms = Room.objects.filter(hostel=hostel)
    allocations = RoomAllocation.objects.filter(room__hostel=hostel, is_active=True)
    return render(request, 'hostel/hostel_detail.html', {
        'hostel': hostel,
        'rooms': rooms,
        'allocations': allocations,
    })


@login_required
@role_required(['admin', 'hostel_manager'])
def room_list(request):
    rooms = Room.objects.select_related('hostel').all()
    hostel_filter = request.GET.get('hostel')
    available_only = request.GET.get('available')
    if hostel_filter:
        rooms = rooms.filter(hostel_id=hostel_filter)
    if available_only:
        rooms = rooms.filter(is_available=True, current_occupancy__lt=models.F('capacity'))
    page_obj, per_page, query_params = paginate_list(request, rooms.order_by('hostel__name', 'room_number'))
    return render(request, 'hostel/room_list.html', {
        'directory_stats': [
            {'label': 'Total Rooms', 'value': rooms.count(), 'icon': 'bi-door-open', 'color': 'stat-blue', 'note': 'In all hostels'},
            {'label': 'Available', 'value': rooms.filter(is_available=True).count(), 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Open for allocation'},
            {'label': 'Unavailable', 'value': rooms.filter(is_available=False).count(), 'icon': 'bi-x-circle', 'color': 'stat-pink', 'note': 'Not available'},
        ],
        'recent_items': Room.objects.order_by('-pk')[:5],

        'rooms': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'hostels': Hostel.objects.all(),
    })


@login_required
@role_required(['admin', 'hostel_manager'])
def allocate_room(request):
    from django.http import JsonResponse
    if request.method == 'POST':
        from students.models import Student
        from academics.models import AcademicSession
        student_id = request.POST.get('student')
        room_id = request.POST.get('room')
        student = get_object_or_404(Student, pk=student_id)
        room = get_object_or_404(Room, pk=room_id)
        session = AcademicSession.objects.filter(is_current=True).first()

        if room.is_full:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'message': 'Room is at full capacity.'})
            messages.error(request, 'Room is at full capacity.')
            return redirect('hostel:room_list')

        RoomAllocation.objects.create(
            student=student,
            room=room,
            session=session,
            allocated_by=request.user,
        )
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': True,
                'message': f'Room {room} allocated to {student}.',
                'redirect': '/hostel/'
            })
        messages.success(request, f'Room {room} allocated to {student}.')
        return redirect('hostel:dashboard')

    from students.models import Student
    students = Student.objects.filter(status='active')
    rooms = Room.objects.filter(is_available=True)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render(request, 'hostel/allocate_room_fragment.html', {
            'students': students,
            'rooms': rooms,
        })

    return render(request, 'hostel/allocate_room.html', {
        'students': students,
        'rooms': rooms,
    })


@login_required
@role_required(['admin', 'hostel_manager'])
def maintenance_list(request):
    requests_list = MaintenanceRequest.objects.select_related('room__hostel', 'reported_by').all()
    page_obj, per_page, query_params = paginate_list(request, requests_list.order_by('-created_at'))
    return render(request, 'hostel/maintenance_list.html', {
        'directory_stats': [
            {'label': 'Total Requests', 'value': requests_list.count(), 'icon': 'bi-tools', 'color': 'stat-blue', 'note': 'All requests'},
            {'label': 'Pending', 'value': requests_list.filter(status='pending').count(), 'icon': 'bi-hourglass-split', 'color': 'stat-orange', 'note': 'Awaiting action'},
            {'label': 'In Progress', 'value': requests_list.filter(status='in_progress').count(), 'icon': 'bi-gear', 'color': 'stat-purple', 'note': 'Being fixed'},
            {'label': 'Completed', 'value': requests_list.filter(status='completed').count(), 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Resolved'},
        ],
        'recent_items': MaintenanceRequest.objects.order_by('-pk')[:5],

        'requests': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
    })


@login_required
@role_required(['admin', 'hostel_manager'])
def maintenance_action(request, pk, action):
    from django.shortcuts import get_object_or_404, redirect
    from django.contrib import messages as dj_messages
    req = get_object_or_404(MaintenanceRequest, pk=pk)
    if request.method == 'POST':
        transitions = {'start': ('pending', 'in_progress', 'Request marked in progress.'),
                       'complete': ('in_progress', 'completed', 'Request marked completed.')}
        if action in transitions:
            expected, new_status, msg = transitions[action]
            if req.status == expected:
                req.status = new_status
                req.save()
                dj_messages.success(request, msg)
    return redirect('hostel:maintenance_list')
