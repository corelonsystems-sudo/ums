from rest_framework import serializers
from .models import Hostel, Room, RoomAllocation, MaintenanceRequest


class HostelSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hostel
        fields = [
            'id', 'name', 'code', 'hostel_type', 'total_rooms', 'total_capacity',
            'address', 'warden', 'amenities', 'is_active',
        ]


class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = [
            'id', 'hostel', 'room_number', 'floor', 'room_type', 'capacity',
            'current_occupancy', 'price_per_semester', 'has_bathroom',
            'is_available', 'condition',
        ]
        read_only_fields = ['current_occupancy']


class RoomAllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = RoomAllocation
        fields = [
            'id', 'student', 'room', 'session', 'allocation_date',
            'check_in_date', 'check_out_date', 'is_active', 'allocated_by',
        ]
        read_only_fields = ['allocation_date', 'allocated_by', 'is_active']

    def validate(self, attrs):
        room = attrs.get('room', getattr(self.instance, 'room', None))
        student = attrs.get('student', getattr(self.instance, 'student', None))
        session = attrs.get('session', getattr(self.instance, 'session', None))
        is_active = attrs.get('is_active', getattr(self.instance, 'is_active', True))
        if is_active and room:
            existing_occupancy = room.current_occupancy
            if self.instance and self.instance.is_active and self.instance.room_id == room.id:
                existing_occupancy -= 1
            if not room.is_available or existing_occupancy >= room.capacity:
                raise serializers.ValidationError({'room': 'The selected room is unavailable or full.'})
        if is_active and student and session:
            allocations = type(self.instance).objects.filter(student=student, session=session, is_active=True) if self.instance else student.room_allocations.filter(session=session, is_active=True)
            if self.instance:
                allocations = allocations.exclude(pk=self.instance.pk)
            if allocations.exists():
                raise serializers.ValidationError({'student': 'Student already has an active allocation for this session.'})
        return attrs


class MaintenanceRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaintenanceRequest
        fields = [
            'id', 'room', 'reported_by', 'issue', 'description', 'priority',
            'status', 'resolved_date', 'created_at',
        ]
        read_only_fields = ['reported_by', 'status', 'resolved_date', 'created_at']
