from django.http import Http404
from django.utils.translation import gettext_lazy as _

from .models import Order


STATUS_OPTIONS = (
    *Order.Status.choices,
    ("open", _("Open orders")),
    ("in_progress", _("In progress")),
    ("overdue", _("Overdue")),
    ("due_today", _("Due today")),
    ("delivered_today", _("Delivered today")),
)


def filter_orders(request, orders, today):
    """Narrow the already scoped directory without losing its search or archive filters."""
    status = request.GET.get("status", "")
    if status:
        if status not in dict(STATUS_OPTIONS):
            raise Http404
        orders = orders.filter(Order.status_filter(status, today))
        # Dashboard totals include active customers. Owners can still review a
        # customer's own history and the order archive after archiving a customer.
        if not request.GET.get("customer") and request.GET.get("archived") != "1":
            orders = orders.filter(customer__is_archived=False)

    user = request.user
    team = user.shop.active_users if user.is_owner else user.branch.members.filter(is_active=True)
    tailors = team.select_related("branch").only("full_name", "username", "branch__name").order_by(
        "full_name", "branch__name", "username"
    )
    tailor = request.GET.get("tailor", "")
    if tailor == "unassigned":
        orders = orders.filter(assigned_to__isnull=True)
    elif tailor:
        # Validate against the same visible people rendered in the dropdown.
        if not any(str(member.pk) == tailor for member in tailors):
            raise Http404
        orders = orders.filter(assigned_to_id=tailor)

    return orders, {
        "status_options": STATUS_OPTIONS, "status": status,
        "tailors": tailors, "tailor": tailor,
    }
