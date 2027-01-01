from django.urls import path
from .api_views import (
    DashboardReportAPIView, AcademicReportAPIView, FinancialReportAPIView, AttendanceReportAPIView,
)

urlpatterns = [
    path('dashboard/', DashboardReportAPIView.as_view(), name='dashboard'),
    path('academic/', AcademicReportAPIView.as_view(), name='academic'),
    path('financial/', FinancialReportAPIView.as_view(), name='financial'),
    path('attendance/', AttendanceReportAPIView.as_view(), name='attendance'),
]
