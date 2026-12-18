"""Owner reports for the orders in one shop, including its archived sales."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import BigIntegerField, Count, F, Q, Sum
from django.db.models.functions import Cast, Round
from django.http import Http404

from .ethiopian import to_ethiopian
from .models import Order


def _cents(field):
    # SQLite stores some decimal values as floats. Round each price to integer
    # cents before multiplying, comparing or aggregating across orders.
    return Cast(Round(F(field) * 100), BigIntegerField())


def sales(shop):
    return (
        Order.objects.filter(customer__branch__shop=shop)
        .exclude(status=Order.Status.CANCELLED)
        .annotate(value_cents=_cents("unit_price") * F("quantity"), deposit_cents=_cents("deposit"))
    )


def filter_sales(orders, period, state, today):
    if period == "today":
        orders = orders.filter(ordered_on=today)
    elif period == "month":
        first = today - timedelta(days=to_ethiopian(today)[2] - 1)
        orders = orders.filter(ordered_on__range=(first, today))
    elif period != "all":
        raise Http404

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


def finance_summary(orders):
    """A priced delivery replaces the deposit with the full payment."""
    settled = Q(status=Order.Status.DELIVERED, unit_price__isnull=False)
    sums = orders.aggregate(
        count=Count("pk"),
        unpriced=Count("pk", filter=Q(unit_price__isnull=True)),
        total=Sum("value_cents", default=0),
        delivered=Sum("value_cents", filter=settled, default=0),
        deposits=Sum("deposit_cents", default=0),
        other_payments=Sum("deposit_cents", filter=~settled, default=0),
        balance=Sum(F("value_cents") - F("deposit_cents"), filter=~settled, default=0),
    )
    sums["paid"] = sums["delivered"] + sums.pop("other_payments")
    for key in ("total", "delivered", "deposits", "balance", "paid"):
        sums[key] = Decimal(sums[key]).scaleb(-2)
    return sums
