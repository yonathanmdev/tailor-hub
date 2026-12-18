from django.db.models import Count, F, Q

from .models import Order
from .order_filters import STATUS_OPTIONS


METRICS = ("pending", "in_progress", "ready", "overdue", "due_today", "delivered_today")


def tracking_summary(orders, today):
    """Use the directory filters on the caller's visible, non-archived orders."""
    open_orders = Order.status_filter("open", today)
    counts = {key: Count("pk", filter=Order.status_filter(key, today)) for key in METRICS}
    counts["unassigned"] = Count("pk", filter=open_orders & Q(assigned_to__isnull=True))
    summary = orders.aggregate(**counts)
    labels = dict(STATUS_OPTIONS)
    summary["metrics"] = [(key, labels[key], summary[key]) for key in METRICS]
    # Keep this lazy. Only the owner dashboard renders the team breakdown.
    summary["workload"] = (
        orders.filter(open_orders, assigned_to__isnull=False)
        .values(
            "assigned_to_id",
            name=F("assigned_to__full_name"),
            username=F("assigned_to__username"),
            branch_id=F("customer__branch_id"),
            branch_name=F("customer__branch__name"),
        )
        .annotate(order_count=Count("pk"))
        .order_by("-order_count", "branch_name", "name", "username")
    )
    return summary
