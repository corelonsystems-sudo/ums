from rest_framework.routers import DefaultRouter
from .api_views import (
    HostelViewSet, RoomViewSet, RoomAllocationViewSet, MaintenanceRequestViewSet,
)

router = DefaultRouter()
router.register('hostels', HostelViewSet, basename='hostel')
router.register('rooms', RoomViewSet, basename='hostel-room')
router.register('allocations', RoomAllocationViewSet, basename='room-allocation')
router.register('maintenance', MaintenanceRequestViewSet, basename='maintenance-request')

urlpatterns = router.urls
