from django import template

from shops.ethiopian import format_date

register = template.Library()
register.filter("ethiopian_date", format_date)
