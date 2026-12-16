from django import template

from marketing.coverage import coverage_map as build

register = template.Library()


@register.inclusion_tag("marketing/_coverage_map.html")
def coverage_map():
    return {"map": build()}
