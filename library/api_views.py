from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from accounts.api_permissions import RoleBasedPermission
from .models import Book, BookCategory, Borrowing, LibraryFine
from .serializers import (
    BookCategorySerializer, BookSerializer, BorrowingSerializer, LibraryFineSerializer,
)


class LibraryCatalogAccess(RoleBasedPermission):
    write_roles = ('librarian',)


class LibraryRecordAccess(RoleBasedPermission):
    read_roles = ('librarian', 'student')
    write_roles = ('librarian',)


class BookCategoryViewSet(viewsets.ModelViewSet):
    queryset = BookCategory.objects.all()
    serializer_class = BookCategorySerializer
    permission_classes = [LibraryCatalogAccess]


class BookViewSet(viewsets.ModelViewSet):
    queryset = Book.objects.select_related('category').all()
    serializer_class = BookSerializer
    permission_classes = [LibraryCatalogAccess]
    filterset_fields = ['category', 'is_available']
    search_fields = ['title', 'author', 'isbn']


class BorrowingViewSet(viewsets.ModelViewSet):
    queryset = Borrowing.objects.none()
    serializer_class = BorrowingSerializer
    http_method_names = ['get', 'post', 'head', 'options']
    permission_classes = [LibraryRecordAccess]
    filterset_fields = ['book', 'status']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return Borrowing.objects.none()
        queryset = Borrowing.objects.select_related('book', 'borrower', 'issued_by')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'librarian'):
            return queryset.all()
        return queryset.filter(borrower=self.request.user)

    def perform_create(self, serializer):
        serializer.save(issued_by=self.request.user)

    @action(detail=True, methods=['post'])
    def return_book(self, request, pk=None):
        borrowing = self.get_object()
        was_overdue = borrowing.is_overdue
        if not borrowing.return_book():
            return Response({'detail': 'Only borrowed books can be returned.'}, status=400)
        if was_overdue and not borrowing.fines.exists():
            from django.utils import timezone
            days_overdue = max(1, (timezone.now().date() - borrowing.due_date).days)
            LibraryFine.objects.create(
                borrowing=borrowing,
                user=borrowing.borrower,
                amount=days_overdue * 50,
                reason=f'Overdue by {days_overdue} days',
            )
        return Response({'status': borrowing.status})


class LibraryFineViewSet(viewsets.ModelViewSet):
    queryset = LibraryFine.objects.none()
    serializer_class = LibraryFineSerializer
    permission_classes = [LibraryRecordAccess]
    filterset_fields = ['status']

    def get_queryset(self):
        if getattr(self, 'swagger_fake_view', False):
            return LibraryFine.objects.none()
        queryset = LibraryFine.objects.select_related('user', 'borrowing')
        if self.request.user.is_superuser or self.request.user.role in ('admin', 'librarian'):
            return queryset.all()
        return queryset.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=serializer.validated_data['borrowing'].borrower)

    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        fine = self.get_object()
        if fine.status == LibraryFine.Status.PENDING:
            fine.status = LibraryFine.Status.PAID
            fine.paid_date = timezone.now()
            fine.save(update_fields=['status', 'paid_date'])
        return Response({'status': fine.status})
