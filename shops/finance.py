"""Owner reports for the orders in one shop, including its archived sales."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import BigIntegerField, Count, F, Q, Sum
from django.db.models.functions import Cast, Round
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .ethiopian import to_ethiopian
from .models import Order

PERIODS = {
    "all": _("All time"),
    "today": _("Today"),
    "yesterday": _("Yesterday"),
    "this_week": _("This week"),
    "last_week": _("Last week"),
    "month": _("This month (E.C.)"),
    "last_month": _("Last month (E.C.)"),
}


def _cents(field):
    # SQLite stores some decimal values as floats. Round each price to integer
    # cents before multiplying, comparing or aggregating across orders.
    return Cast(Round(F(field) * 100), BigIntegerField())


def sales(shop, branch_id=None):
    orders = (
        Order.objects.filter(customer__branch__shop=shop)
        .exclude(status=Order.Status.CANCELLED)
        .annotate(value_cents=_cents("unit_price") * F("quantity"), deposit_cents=_cents("deposit"))
    )
    if branch_id:
        orders = orders.filter(customer__branch_id=branch_id)
    return orders


def _month_start(day):
    return day - timedelta(days=to_ethiopian(day)[2] - 1)


def period_range(period, today):
    """Return inclusive local dates using Monday weeks and Ethiopian months."""
    if period == "all":
        return None, None
    if period == "today":
        return today, today
    if period == "yesterday":
        yesterday = today - timedelta(days=1)
        return yesterday, yesterday
    if period in ("this_week", "last_week"):
        monday = today - timedelta(days=today.weekday())
        if period == "last_week":
            return monday - timedelta(days=7), monday - timedelta(days=1)
        return monday, today
    if period == "month":
        return _month_start(today), today
    if period == "last_month":
        end = _month_start(today) - timedelta(days=1)
        return _month_start(end), end
    raise Http404


def filter_by_state(orders, state):
    delivered = Q(status=Order.Status.DELIVERED)
    if state == "open":
        return orders.exclude(delivered)
    if state == "delivered":
        return orders.filter(delivered)
    if state == "due":
        return orders.exclude(delivered).filter(value_cents__gt=F("deposit_cents"))
    if state == "pending":
        return orders.filter(unit_price__isnull=True)
    if state:
        raise Http404
    return orders


def _date_filters(start, end):
    picked_up = Q(status=Order.Status.DELIVERED)
    if not start:
        return Q(), picked_up
    # Use local midnight boundaries so MySQL needs no named time zone tables.
    first = timezone.make_aware(datetime.combine(start, time.min))
    stop = timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min))
    return Q(ordered_on__range=(start, end)), picked_up & Q(delivered_at__gte=first, delivered_at__lt=stop)


def ledger_orders(orders, basis, start, end):
    """Select the orders behind each figure, including pickups of older orders."""
    placed, picked_up = _date_filters(start, end)
    if basis == "orders":
        return orders.filter(placed)
    if basis == "pickups":
        return orders.filter(picked_up).order_by("-delivered_at", "-pk")
    if basis == "payments":
        deposit = placed & Q(deposit_cents__gt=0)
        final = picked_up & Q(value_cents__gt=F("deposit_cents"))
        return orders.filter(deposit | final).annotate(has_deposit=deposit, has_final=final)
    raise Http404


def finance_summary(orders, start=None, end=None):
    """Count deposits at placement and the unpaid portion at actual pickup."""
    placed, picked_up = _date_filters(start, end)
    if start:
        orders = orders.filter(placed | picked_up)
    remaining = F("value_cents") - F("deposit_cents")
    sums = orders.aggregate(
        count=Count("pk", filter=placed),
        unpriced=Count("pk", filter=placed & Q(unit_price__isnull=True)),
        total=Sum("value_cents", filter=placed, default=0),
        balance=Sum(remaining, filter=placed & ~Q(status=Order.Status.DELIVERED), default=0),
        deposits=Sum("deposit_cents", filter=placed, default=0),
        pickups=Count("pk", filter=picked_up),
        unpriced_pickups=Count("pk", filter=picked_up & Q(unit_price__isnull=True)),
        delivered=Sum("value_cents", filter=picked_up, default=0),
        final_payments=Sum(remaining, filter=picked_up, default=0),
    )
    sums["paid"] = sums["deposits"] + sums["final_payments"]
    for key in ("total", "delivered", "deposits", "final_payments", "balance", "paid"):
        sums[key] = Decimal(sums[key]).scaleb(-2)
    return sums
