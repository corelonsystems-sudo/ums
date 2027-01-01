"""Shared list-pagination helpers for module directory pages."""
from django.core.paginator import Paginator

PER_PAGE_OPTIONS = {'7', '10', '25', '50', '100'}
DEFAULT_PER_PAGE = '7'


def paginate_list(request, queryset):
    """Paginate a queryset using the shared 7/10/25/50/100 entries selector.

    Returns (page_obj, per_page, query_params) where query_params preserves
    the active filters but drops pagination parameters.
    """
    per_page = request.GET.get('per_page', DEFAULT_PER_PAGE)
    if per_page not in PER_PAGE_OPTIONS:
        per_page = DEFAULT_PER_PAGE
    page_obj = Paginator(queryset, int(per_page)).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    query.pop('per_page', None)
    return page_obj, per_page, query.urlencode()
