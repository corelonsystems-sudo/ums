from django.conf import settings
from django_otp import devices_for_user
from rest_framework import generics, permissions, serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView
from .api_permissions import AdminOnly
from .models import User
from .serializers import UserSerializer, UserCreateSerializer


class MFATokenObtainPairSerializer(TokenObtainPairSerializer):
    otp_token = serializers.CharField(required=False, allow_blank=True, write_only=True)

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user
        if user.is_superuser or user.role in settings.MFA_REQUIRED_ROLES:
            token = attrs.get('otp_token', '')
            devices = devices_for_user(user, confirmed=True)
            if not token or not any(device.verify_token(token) for device in devices):
                raise AuthenticationFailed('A valid authenticator token is required.')
        return data


class MFATokenObtainPairView(TokenObtainPairView):
    serializer_class = MFATokenObtainPairSerializer


class UserProfileAPIView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class UserListAPIView(generics.ListCreateAPIView):
    queryset = User.objects.all()
    permission_classes = [AdminOnly]

    def get_serializer_class(self):
        if self.request.method == 'POST':
            return UserCreateSerializer
        return UserSerializer
