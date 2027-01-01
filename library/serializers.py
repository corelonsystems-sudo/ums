from rest_framework import serializers
from django.utils import timezone
from .models import Book, BookCategory, Borrowing, LibraryFine


class BookCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = BookCategory
        fields = ['id', 'name', 'description']


class BookSerializer(serializers.ModelSerializer):
    class Meta:
        model = Book
        fields = [
            'id', 'title', 'isbn', 'author', 'publisher', 'publication_year',
            'edition', 'category', 'total_copies', 'available_copies',
            'shelf_location', 'cover_image', 'description', 'is_available',
            'added_date',
        ]
        read_only_fields = ['available_copies', 'is_available', 'added_date']


class BorrowingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Borrowing
        fields = [
            'id', 'book', 'borrower', 'borrow_date', 'due_date', 'return_date',
            'status', 'issued_by', 'notes',
        ]
        read_only_fields = ['borrow_date', 'return_date', 'status', 'issued_by']

    def validate(self, attrs):
        book = attrs.get('book', getattr(self.instance, 'book', None))
        if book and not self.instance and book.available_copies < 1:
            raise serializers.ValidationError({'book': 'No copies are available for borrowing.'})
        return attrs


class LibraryFineSerializer(serializers.ModelSerializer):
    class Meta:
        model = LibraryFine
        fields = ['id', 'borrowing', 'user', 'amount', 'reason', 'status', 'paid_date', 'created_at']
        read_only_fields = ['user', 'status', 'paid_date', 'created_at']
