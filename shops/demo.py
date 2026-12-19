"""A public sample shop. Only signed, short-lived browser data is used here."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .finance import PERIODS, period_range
from .finance_assistant import LABELS, interpret_question
from .models import Measurement

ORDERS = "mekes_demo_v1"
USAGE = "mekes_demo_daily"
IDLE_SECONDS = 30 * 60
QUESTION_LIMIT = 5
ORDER_LIMIT = 12

# Only these fictional profiles may be used. No visitor-supplied contact information.
CUSTOMERS = {
    "selam": ("Selam Bekele", "ሰላም በቀለ", (92, 74, 101, 38)),
    "dawit": ("Dawit Girma", "ዳዊት ግርማ", (102, 88, 104, 46)),
    "hana": ("Hana Tadesse", "ሀና ታደሰ", (96, 78, 106, 40)),
}
GARMENTS = [Measurement.Garment.DRESS, Measurement.Garment.SHIRT, Measurement.Garment.JACKET]


class SampleOrderForm(forms.Form):
    customer = forms.ChoiceField(choices=[(key, key) for key in CUSTOMERS], initial="selam")
    garment = forms.ChoiceField(label=gettext_lazy("Garment"), choices=[(g.value, g.label) for g in GARMENTS])
    quantity = forms.IntegerField(label=gettext_lazy("Quantity"), min_value=1, max_value=99, initial=1)
    unit_price = forms.DecimalField(label=gettext_lazy("Unit price (ETB)"), min_value=0,
                                    max_digits=7, decimal_places=2, initial=2200)
    deposit = forms.DecimalField(label=gettext_lazy("Deposit (ETB)"), min_value=0, max_digits=7,
                                decimal_places=2, required=False, initial=600)

    def clean(self):
        data = super().clean()
        if "deposit" in data:
            data["deposit"] = data["deposit"] or Decimal("0")
            if "unit_price" in data and "quantity" in data and data["deposit"] > data["unit_price"] * data["quantity"]:
                self.add_error("deposit", _("The deposit cannot exceed the order total."))
        return data


def _order(day, customer, garment, quantity, unit_price, deposit, ready=False, picked_up=None):
    return {
        "id": uuid4().hex, "customer": customer, "garment": garment, "quantity": quantity,
        "total": str(quantity * unit_price), "deposit": str(deposit), "ready": ready,
        "placed": day.isoformat(), "picked_up": picked_up.isoformat() if picked_up else "",
    }


def _samples(today):
    yesterday = today - timedelta(days=1)
    return [
        _order(yesterday, "selam", "dress", 1, 3000, 1000, ready=True),
        _order(today, "dawit", "shirt", 2, 850, 500),
        _order(yesterday, "hana", "jacket", 1, 2400, 800, ready=True, picked_up=today),
    ]


def _read(request, key, seconds):
    try:
        return signing.loads(request.COOKIES.get(key, ""), salt=key, max_age=seconds)
    except signing.BadSignature:
        return None


def _write(response, key, value, seconds):
    # No anonymous users, tenant rows or database sessions are needed for the demo.
    response.set_cookie(key, signing.dumps(value, salt=key, compress=True), max_age=seconds,
                        path=reverse("demo"), httponly=True, secure=settings.SESSION_COOKIE_SECURE, samesite="Lax")


def _rows(orders, names):
    for order in orders:
        total, deposit = Decimal(order["total"]), Decimal(order["deposit"])
        yield {
            **order, "name": names[order["customer"]], "item": Measurement.Garment(order["garment"]).label,
            "total": total, "deposit": deposit, "due": 0 if order["picked_up"] else total - deposit,
            "placed": date.fromisoformat(order["placed"]),
            "picked_up": date.fromisoformat(order["picked_up"]) if order["picked_up"] else None,
        }


def _figures(rows, period, today):
    start, end = period_range(period, today)
    placed = [r for r in rows if not start or start <= r["placed"] <= end]
    pickups = [r for r in rows if r["picked_up"] and (not start or start <= r["picked_up"] <= end)]
    deposits = sum(r["deposit"] for r in placed)
    final = sum(r["total"] - r["deposit"] for r in pickups)
    total = sum(r["total"] for r in placed)
    owed = {}
    for row in placed:
        if row["due"]:
            owed[row["name"]] = owed.get(row["name"], 0) + row["due"]
    return {
        "paid": deposits + final, "deposits": deposits, "final_payments": final,
        "delivered": sum(r["total"] for r in pickups), "total": total, "count": len(placed),
        "balance": sum(owed.values()), "debtors": owed, "unpriced": 0,
        "average": (total / len(placed)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if placed else None,
    }


def _answer(question, rows, today, ready_prompt):
    if question.casefold().strip(" ?፧።.!") in {
        ready_prompt.casefold().strip(" ?፧።.!"), "ready", "ready for pickup",
        "how many orders are ready for pickup", "ስንት ትዕዛዞች ለርክክብ ዝግጁ ናቸው",
    }:
        return {"intent": "count", "label": _("Ready"),
                "value": sum(1 for r in rows if r["ready"] and not r["picked_up"])}
    # Match against the assistant's local examples. Never send public prompts to Qwen.
    intent, period = interpret_question(question)
    period = period or "all"
    figures = _figures(rows, period, today)
    key = {"summary": "paid", "debtors": "balance"}.get(intent, intent)
    return {"intent": intent, "label": LABELS[key], "period": PERIODS[period],
            "value": figures[key], "figures": figures}


@login_not_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "HEAD", "POST"])
def demo(request):
    if settings.CUSTOMER_MODE:
        raise Http404
    if request.user.is_authenticated:
        return redirect("dashboard")
    am = translation.get_language() == "am"
    today = timezone.localdate()
    names = {key: data[1 if am else 0] for key, data in CUSTOMERS.items()}
    orders = _read(request, ORDERS, IDLE_SECONDS) or _samples(today)
    usage = _read(request, USAGE, 86400)
    used = usage["used"] if usage and usage["day"] == today.isoformat() else 0
    action = request.POST.get("action") if request.method == "POST" else None
    form = SampleOrderForm(request.POST if action == "order" else None)
    changed = False
    if action == "reset":
        orders = _samples(today)
        changed = True
    elif action == "order":
        if len(orders) < ORDER_LIMIT and form.is_valid():
            orders.insert(0, _order(today, **form.cleaned_data))
            changed = True
    elif action in {"ready", "pickup"}:
        order = next((o for o in orders if o["id"] == request.POST.get("order")), None)
        if not order or order["picked_up"] or order["ready"] != (action == "pickup"):
            return redirect("demo")
        if action == "ready":
            order["ready"] = True
        else:
            order["picked_up"] = today.isoformat()
        changed = True
    elif request.method == "POST" and action != "ask":
        raise Http404

    if changed:
        response = redirect(reverse("demo") + "#overview")
    else:
        rows = list(_rows(orders, names))
        ready_prompt = "ስንት ትዕዛዞች ለርክክብ ዝግጁ ናቸው?" if am else "How many orders are ready for pickup?"
        context = {
            "am": am, "today": today, "customers": [(k, names[k], data[2]) for k, data in CUSTOMERS.items()],
            "form": form, "orders": rows, "full": len(rows) >= ORDER_LIMIT,
            "receipts": _figures(rows, "today", today), "totals": _figures(rows, "all", today),
            "prompts": [_("How much did I make today?"), _("Who owes me?"), ready_prompt],
        }
        question = request.POST.get("prompt", request.POST.get("question", "")).strip()
        if action == "ask" and used < QUESTION_LIMIT:
            if 1 <= len(question) <= 200:
                used += 1
                try:
                    context["answer"] = _answer(question, rows, today, ready_prompt)
                except ValidationError as error:
                    context["error"] = error.message
            else:
                context["error"] = _("Enter a question of up to 200 characters.")
        context["remaining"] = QUESTION_LIMIT - used
        response = render(request, "shops/demo.html", context)
        if action == "ask":
            _write(response, USAGE, {"day": today.isoformat(), "used": used}, 86400)
    _write(response, ORDERS, orders, IDLE_SECONDS)
    return response
