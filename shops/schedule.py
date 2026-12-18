from django import forms
from django.core.paginator import Paginator
from django.db.models import F, TimeField, Value
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .ethiopian import EthiopianDateField, input_date
from .models import Order
from .views import branch_filter, orders_for


class ScheduleFilter(forms.Form):
    day = EthiopianDateField(required=False, label=_("Ethiopian date"))


def schedule_events(orders, today, day, past):
    # Filter each date separately. An order may contribute two events, even on the same day.
    if not past and (day is None or day >= today):
        orders = orders.filter(Order.status_filter("open", today))
    orders = orders.order_by().only("number", "garment", "status", "customer__full_name", "customer__branch__name")
    lookup = "exact" if day else "lt" if past else "gte"
    appointments = orders.filter(**{f"appointment_on__{lookup}": day or today}).annotate(
        event_day=F("appointment_on"), event_time=F("appointment_time"), event_kind=Value("appointment"),
    )
    deliveries = orders.filter(**{f"delivery_on__{lookup}": day or today}).annotate(
        event_day=F("delivery_on"), event_time=Value(None, output_field=TimeField()), event_kind=Value("delivery"),
    )
    # Combine before paginating so the SQL limit applies to the full day's agenda.
    return appointments.union(deliveries, all=True).order_by(
        "-event_day" if past else "event_day", F("event_time").asc(nulls_last=True), "event_kind", "number",
    )


def schedule(request):
    orders = orders_for(request.user).filter(is_archived=False, customer__is_archived=False)
    branches, branch_id = branch_filter(request)
    if branch_id:
        orders = orders.filter(customer__branch_id=branch_id)
    today = timezone.localdate()
    form = ScheduleFilter(request.GET)
    day = form.cleaned_data["day"] if form.is_valid() else None
    past = not day and request.GET.get("past") == "1"
    events = orders.none() if form.errors else schedule_events(orders, today, day, past)
    page = Paginator(events, 20).get_page(request.GET.get("page"))
    return render(request, "shops/schedule.html", {
        "page": page, "form": form, "branches": branches, "branch_id": branch_id,
        "today": today, "today_input": input_date(today), "day": day, "past": past,
    })
