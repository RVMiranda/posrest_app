from django import template

from ..permissions import can_view_recipes

register = template.Library()
register.simple_tag(can_view_recipes)
