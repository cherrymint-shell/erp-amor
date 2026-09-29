from django import template
from expenses.permissions import has_role, can_request_payment
register = template.Library()

@register.filter
def in_role(user, roles):
    return has_role(user, *roles.split(','))

@register.simple_tag
def can_elevate(user, expense):
    return can_request_payment(user, expense)

@register.simple_tag(takes_context=True)
def page_query(context, page):
    query = context['request'].GET.copy()
    query['page'] = page
    return query.urlencode()
