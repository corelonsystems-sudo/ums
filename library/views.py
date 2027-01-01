from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q, Sum
from accounts.decorators import role_required
from .models import Book, BookCategory, Borrowing, LibraryFine
from ums_core.pagination import paginate_list


@login_required
def catalog(request):
    books = Book.objects.select_related('category').all()
    search = request.GET.get('search')
    category_filter = request.GET.get('category')
    if search:
        books = books.filter(
            Q(title__icontains=search) |
            Q(author__icontains=search) |
            Q(isbn__icontains=search)
        )
    if category_filter:
        books = books.filter(category_id=category_filter)
    categories = BookCategory.objects.all()
    all_books = Book.objects.all()
    totals = all_books.aggregate(total_copies=Sum('total_copies'), available_copies=Sum('available_copies'))
    total_copies = totals['total_copies'] or 0
    available_copies = totals['available_copies'] or 0
    active_borrowings = Borrowing.objects.filter(status='borrowed')
    summary = {
        'total': all_books.count(),
        'available_titles': all_books.filter(available_copies__gt=0).count(),
        'total_copies': total_copies,
        'borrowed_copies': max(total_copies - available_copies, 0),
        'categories': categories.count(),
        'active_borrowings': active_borrowings.count(),
        'overdue': sum(1 for borrowing in active_borrowings[:500] if borrowing.is_overdue),
    }
    page_obj, per_page, query_params = paginate_list(request, books.order_by('title'))
    return render(request, 'library/catalog.html', {
        'books': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'categories': categories,
        'summary': summary,
        'recent_books': all_books.order_by('-added_date')[:5],
        'recent_borrowings': Borrowing.objects.select_related('book', 'borrower')[:5],
        'search': search or '',
        'category_filter': category_filter or '',
    })


@login_required
def book_detail(request, pk):
    book = get_object_or_404(Book, pk=pk)
    borrowings = Borrowing.objects.filter(book=book).order_by('-borrow_date')[:10]
    return render(request, 'library/book_detail.html', {
        'book': book,
        'borrowings': borrowings,
        'borrowed_count': book.total_copies - book.available_copies,
    })


@login_required
@role_required(['admin', 'librarian'])
def book_list(request):
    books = Book.objects.select_related('category').all()
    search = request.GET.get('search')
    category_filter = request.GET.get('category')
    if search:
        books = books.filter(
            Q(title__icontains=search) |
            Q(author__icontains=search) |
            Q(isbn__icontains=search)
        )
    if category_filter:
        books = books.filter(category_id=category_filter)
    categories = BookCategory.objects.all()
    copy_totals_qs = Book.objects.aggregate(total=Sum('total_copies'), available=Sum('available_copies'))
    copy_total = copy_totals_qs['total'] or 0
    copy_available = copy_totals_qs['available'] or 0
    copy_totals = {'total': copy_total, 'available': copy_available, 'borrowed': max(copy_total - copy_available, 0)}
    page_obj, per_page, query_params = paginate_list(request, books.order_by('title'))
    return render(request, 'library/book_list.html', {
        'directory_stats': [
            {'label': 'Total Books', 'value': books.count(), 'icon': 'bi-journal-bookmark', 'color': 'stat-blue', 'note': 'In the inventory'},
            {'label': 'Total Copies', 'value': copy_total, 'icon': 'bi-collection', 'color': 'stat-purple', 'note': 'Across all titles'},
            {'label': 'Available', 'value': copy_available, 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Ready to borrow'},
            {'label': 'Borrowed', 'value': copy_totals['borrowed'], 'icon': 'bi-arrow-repeat', 'color': 'stat-orange', 'note': 'Currently out'},
        ],
        'recent_items': Book.objects.order_by('-pk')[:5],

        'books': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'copy_totals': copy_totals,
        'categories': categories,
    })


@login_required
@role_required(['admin', 'librarian'])
def borrowing_list(request):
    borrowings = Borrowing.objects.select_related('book', 'borrower').all()
    status_filter = request.GET.get('status')
    if status_filter:
        borrowings = borrowings.filter(status=status_filter)
    page_obj, per_page, query_params = paginate_list(request, borrowings.order_by('-borrow_date'))
    return render(request, 'library/borrowing_list.html', {
        'directory_stats': [
            {'label': 'Total Records', 'value': borrowings.count(), 'icon': 'bi-arrow-repeat', 'color': 'stat-blue', 'note': 'All borrowings'},
            {'label': 'Borrowed', 'value': borrowings.filter(status='borrowed').count(), 'icon': 'bi-box-arrow-up', 'color': 'stat-orange', 'note': 'Currently out'},
            {'label': 'Overdue', 'value': borrowings.filter(status='overdue').count(), 'icon': 'bi-exclamation-circle', 'color': 'stat-pink', 'note': 'Past due date'},
            {'label': 'Returned', 'value': borrowings.filter(status='returned').count(), 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Completed'},
        ],
        'recent_items': Borrowing.objects.order_by('-pk')[:5],

        'borrowings': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
        'statuses': Borrowing.Status.choices,
    })


@login_required
@role_required(['admin', 'librarian'])
def issue_book(request):
    from django.http import JsonResponse
    if request.method == 'POST':
        from accounts.models import User
        book_id = request.POST.get('book')
        user_id = request.POST.get('borrower')
        due_date = request.POST.get('due_date')
        book = get_object_or_404(Book, pk=book_id)
        borrower = get_object_or_404(User, pk=user_id)

        if book.available_copies <= 0:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'message': 'No copies available.'})
            messages.error(request, 'No copies available.')
            return redirect('library:catalog')

        Borrowing.objects.create(
            book=book,
            borrower=borrower,
            due_date=due_date,
            issued_by=request.user,
        )
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'success': True,
                'message': f'Book issued to {borrower.get_full_name()}.',
                'redirect': '/library/borrowings/'
            })
        messages.success(request, f'Book issued to {borrower.get_full_name()}.')
        return redirect('library:borrowing_list')

    books = Book.objects.filter(available_copies__gt=0)
    from accounts.models import User
    users = User.objects.filter(is_active=True)

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render(request, 'library/issue_book_fragment.html', {'books': books, 'users': users})

    return render(request, 'library/issue_book.html', {'books': books, 'users': users})


@login_required
@role_required(['admin', 'librarian'])
def return_book(request, borrowing_id):
    borrowing = get_object_or_404(Borrowing, pk=borrowing_id)
    was_overdue = borrowing.is_overdue
    if not borrowing.return_book():
        messages.info(request, 'This book has already been returned.')
        return redirect('library:borrowing_list')
    if was_overdue:
        from django.utils import timezone
        days_overdue = (timezone.now().date() - borrowing.due_date).days
        fine_amount = days_overdue * 50  # 50 per day fine
        LibraryFine.objects.create(
            borrowing=borrowing,
            user=borrowing.borrower,
            amount=fine_amount,
            reason=f'Overdue by {days_overdue} days'
        )
        messages.warning(request, f'Book returned. Fine of {fine_amount} applied for {days_overdue} days overdue.')
    else:
        messages.success(request, 'Book returned successfully.')
    return redirect('library:borrowing_list')


@login_required
def my_books(request):
    """Student's borrowed books."""
    borrowings = Borrowing.objects.filter(borrower=request.user).select_related('book')
    fines = LibraryFine.objects.filter(user=request.user, status='pending')
    return render(request, 'library/my_books.html', {
        'borrowings': borrowings,
        'fines': fines,
    })


@login_required
@role_required(['admin', 'librarian'])
def fine_list(request):
    fines = LibraryFine.objects.select_related('user', 'borrowing__book').all()
    page_obj, per_page, query_params = paginate_list(request, fines.order_by('-created_at'))
    return render(request, 'library/fine_list.html', {
        'directory_stats': [
            {'label': 'Total Fines', 'value': fines.count(), 'icon': 'bi-cash', 'color': 'stat-blue', 'note': 'All recorded fines'},
            {'label': 'Pending', 'value': fines.filter(status='pending').count(), 'icon': 'bi-hourglass-split', 'color': 'stat-orange', 'note': 'Awaiting payment'},
            {'label': 'Paid', 'value': fines.filter(status='paid').count(), 'icon': 'bi-check-circle', 'color': 'stat-green', 'note': 'Settled'},
            {'label': 'Waived', 'value': fines.filter(status='waived').count(), 'icon': 'bi-x-circle', 'color': 'stat-purple', 'note': 'Forgiven'},
        ],
        'recent_items': LibraryFine.objects.order_by('-pk')[:5],

        'fines': page_obj.object_list,
        'page_obj': page_obj,
        'per_page': per_page,
        'query_params': query_params,
    })


@login_required
@role_required(['admin', 'librarian'])
def fine_action(request, pk, action):
    from django.shortcuts import get_object_or_404, redirect
    from django.contrib import messages as dj_messages
    fine = get_object_or_404(LibraryFine, pk=pk)
    if request.method == 'POST' and fine.status == 'pending':
        if action == 'pay':
            fine.status = 'paid'
            from django.utils import timezone
            fine.paid_date = timezone.now()
            dj_messages.success(request, 'Fine marked as paid.')
        elif action == 'waive':
            fine.status = 'waived'
            dj_messages.info(request, 'Fine waived.')
        fine.save()
    return redirect('library:fine_list')
