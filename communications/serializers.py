from rest_framework import serializers
from .models import Announcement, Message, Notification, SMSLog


class AnnouncementSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.get_full_name', read_only=True)

    class Meta:
        model = Announcement
        fields = ['id', 'title', 'content', 'author', 'author_name',
                  'target_audience', 'target_department', 'priority', 'is_published',
                  'publish_date', 'expiry_date']
        read_only_fields = ['author', 'publish_date']

    def validate(self, attrs):
        target = attrs.get('target_audience', getattr(self.instance, 'target_audience', None))
        department = attrs.get('target_department', getattr(self.instance, 'target_department', None))
        if target == Announcement.TargetAudience.DEPARTMENT and not department:
            raise serializers.ValidationError({'target_department': 'Choose a department.'})
        if target != Announcement.TargetAudience.DEPARTMENT and department:
            raise serializers.ValidationError({'target_department': 'Only department announcements can target a department.'})
        expiry = attrs.get('expiry_date', getattr(self.instance, 'expiry_date', None))
        publish = attrs.get('publish_date', getattr(self.instance, 'publish_date', None))
        if expiry and publish and expiry < publish:
            raise serializers.ValidationError({'expiry_date': 'Expiry must be later than publication.'})
        return attrs


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source='sender.get_full_name', read_only=True)
    recipient_name = serializers.CharField(source='recipient.get_full_name', read_only=True)

    class Meta:
        model = Message
        fields = ['id', 'sender', 'sender_name', 'recipient', 'recipient_name',
                  'subject', 'body', 'is_read', 'read_at', 'sent_at']
        read_only_fields = ['sender', 'sender_name', 'recipient_name', 'is_read', 'read_at', 'sent_at']


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'user', 'title', 'message', 'notification_type',
                  'link', 'is_read', 'created_at']
        read_only_fields = ['user', 'is_read', 'created_at']


class SMSLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = SMSLog
        fields = ['id', 'recipient_phone', 'recipient_name', 'user', 'message',
                  'category', 'status', 'provider_reference', 'sent_at', 'created_at']
        read_only_fields = ['sent_at', 'created_at']
