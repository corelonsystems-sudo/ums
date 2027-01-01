from django import template

register = template.Library()


@register.filter
def get_item(dictionary, key):
    """Return dictionary[key] in templates, or None."""
    if dictionary is None:
        return None
    try:
        return dictionary.get(key)
    except AttributeError:
        return None
