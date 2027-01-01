from rest_framework.routers import DefaultRouter
from .api_views import BookCategoryViewSet, BookViewSet, BorrowingViewSet, LibraryFineViewSet

router = DefaultRouter()
router.register('categories', BookCategoryViewSet, basename='library-category')
router.register('books', BookViewSet, basename='library-book')
router.register('borrowings', BorrowingViewSet, basename='library-borrowing')
router.register('fines', LibraryFineViewSet, basename='library-fine')

urlpatterns = router.urls
