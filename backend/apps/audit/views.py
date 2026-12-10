from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render
from django.utils.timezone import is_aware
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .forms import AuditFilterForm
from .models import AuditEvent
from .permissions import can_view_audit_log

PAGE_SIZE = 50
CURSOR_SALT = "posrest.audit.list"


def _apply_cursor(events, token: str, filters: dict[str, str]):
    cursor = signing.loads(token, salt=CURSOR_SALT)
    if cursor["filters"] != filters:
        raise ValueError("Los filtros del cursor difieren.")
    occurred_at = datetime.fromisoformat(cursor["occurred_at"])
    if not is_aware(occurred_at):
        raise ValueError("El cursor carece de zona horaria.")
    event_id = cursor["id"]
    if type(event_id) is not int or event_id <= 0:
        raise ValueError("Identificador de cursor inválido.")
    return events.filter(Q(occurred_at__lt=occurred_at) | Q(occurred_at=occurred_at, id__lt=event_id))


def _filter_events(values):
    events = AuditEvent.objects.select_related("actor")
    day = values["date"]
    if day:
        zone = ZoneInfo(settings.TIME_ZONE)
        start = datetime.combine(day, time.min, tzinfo=zone)
        end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone)
        events = events.filter(occurred_at__gte=start, occurred_at__lt=end)
    if values["actor"]:
        events = events.filter(actor_id=values["actor"])
    if values["action"]:
        events = events.filter(action=values["action"])
    if values["order_id"]:
        events = events.filter(order_id=values["order_id"])
    return events


@never_cache
@login_required
@require_GET
def event_list_view(request):
    if not can_view_audit_log(request.user):
        raise PermissionDenied("No tienes permiso para consultar la auditoría.")

    form = AuditFilterForm(request.GET)
    context = {"form": form}
    if not form.is_valid():
        return render(request, "audit/event_list.html", context, status=400)

    filters = form.filter_values()
    try:
        events = _filter_events(form.cleaned_data)
        if token := form.cleaned_data["cursor"]:
            events = _apply_cursor(events, token, filters)
    except (signing.BadSignature, TypeError, ValueError, KeyError, OverflowError):
        form.add_error(None, "La fecha o el enlace de paginación no es válido para estos filtros.")
        return render(request, "audit/event_list.html", context, status=400)

    page = list(events[: PAGE_SIZE + 1])
    context["events"] = page[:PAGE_SIZE]
    if len(page) > PAGE_SIZE:
        last = page[PAGE_SIZE - 1]
        next_cursor = signing.dumps(
            {"occurred_at": last.occurred_at.isoformat(), "id": last.pk, "filters": filters},
            salt=CURSOR_SALT,
        )
        context["next_query"] = urlencode({**filters, "cursor": next_cursor})
    return render(request, "audit/event_list.html", context)
