"""Private bilingual shop assistant. Qwen can select a topic, never a query or an account."""
import re

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone, translation
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import finance_llm
from .finance import PERIODS, period_range
from .finance_assistant import LABELS, answer_question, basic_intent, question_branch, question_parts
from .models import AssistantPolicy, Order
from .views import customer_search, customers_for, orders_for, selected_branch

TOPICS = {
    "breakdown": "number of orders grouped by status and branch",
    "overdue": "unfinished orders past their delivery date, late work, የዘገዩ",
    "ready": "finished orders waiting for pickup, የተዘጋጁ",
    "due_today": "unfinished orders due for delivery today, ዛሬ የሚረከቡ",
    "appointments": "today's appointments or fitting visits, የዛሬ ቀጠሮዎች",
    "open": "all current unfinished orders, ያልተጠናቀቁ",
}
SHORTCUTS = {
    "breakdown": ("Orders by status & branch", "ትዕዛዞች በሁኔታና በቅርንጫፍ"),
    "overdue": ("Overdue orders", "የዘገዩ ትዕዛዞች"),
    "due_today": ("Due today", "ዛሬ የሚረከቡ"),
    "ready": ("Ready for pickup", "ለርክክብ የተዘጋጁ"),
    "appointments": ("Today's appointments", "የዛሬ ቀጠሮዎች"),
    "open": ("Open orders", "ያልተጠናቀቁ ትዕዛዞች"),
    "paid": ("Payments today", "የዛሬ ገቢ"),
    "summary": ("This month's report", "የዚህ ወር ሪፖርት"),
    "debtors": ("Who owes us?", "ቀሪ ክፍያ ያለባቸው"),
}
DAYS = {"today": "today", "ዛሬ": "today", "yesterday": "yesterday", "ትናንት": "yesterday",
        "ትላንት": "yesterday", "this week": "this_week", "ይህ ሳምንት": "this_week",
        "last week": "last_week", "ባለፈው ሳምንት": "last_week", "this month": "month",
        "ይህ ወር": "month", "last month": "last_month", "ባለፈው ወር": "last_month"}
STATUS_WORDS = {
    "overdue": r"\b(overdue|late|delayed)\b|ዘገዩ|ዘገየ|ያለፈባቸው",
    "appointments": r"\b(appointments?|visits?)\b|ቀጠሮ",
    "ready": r"\bready\b|waiting (?:for (?:pickup|collection)|to be (?:collected|picked up))|ተዘጋጁ|ዝግጁ|የተጠናቀቁ|ለርክክብ",
    "open": r"\b(open|unfinished|outstanding orders)\b|ያልተጠናቀቁ",
    "due_today": r"\b(deliveries|due today|deliver today|delivery today)\b|የሚረከቡ|የሚደርሱ",
}


def local(en, am):
    return am if translation.get_language() == "am" else en


def limit_error():
    return ValidationError(local("This shop has reached today's question limit. Try again tomorrow.",
                                 "የሱቁ የዛሬ የጥያቄ ገደብ አልቋል። ነገ እንደገና ይሞክሩ።"))


def unknown():
    return ValidationError(local("Try one of the suggestions or enter an order number.",
                                 "ከታች ካሉት ጥያቄዎች ይምረጡ ወይም የትዕዛዝ ቁጥር ያስገቡ።"))


def classify(text, previous):
    clean = text.casefold().strip(" ?፧።.!").removeprefix("what about ").removesuffix("ስ")
    if clean in DAYS and previous in LABELS:
        return previous, DAYS[clean], False
    for topic, phrases in SHORTCUTS.items():
        if clean in (phrase.casefold().rstrip("?") for phrase in phrases):
            return topic, {"paid": "today", "summary": "month"}.get(topic), False
    terms, period = question_parts(text)
    matches = [topic for topic, pattern in STATUS_WORDS.items() if re.search(pattern, clean)]
    if len(matches) > 1:
        raise unknown()
    if matches and re.search(r"\b(money|paid|pay|payments?|balance|sales|deposit|price)\b|ክፍያ|ቀሪ|ብር|ሂሳብ", clean):
        raise unknown()
    if matches:
        return matches[0], period, False
    basic = basic_intent(terms)
    if basic:
        return basic, period, False
    prediction = finance_llm.predict(text, extra=TOPICS)
    if prediction == "final_payments" and not re.search(
            r"pay|paid|money|cash|amount|received|income|earn|birr|ብር|ክፍያ|ገቢ|ተከፈለ|kif|bir", clean):
        raise unknown()
    if prediction in TOPICS or prediction in LABELS:
        return prediction, period, True
    raise unknown()


def active_orders(user, branch):
    rows = orders_for(user).filter(is_archived=False, customer__is_archived=False)
    if branch:
        rows = rows.filter(customer__branch=branch)
    return rows.defer("measurement_snapshot", "notes", "customer__notes", "customer__address")


STATUS_ALIASES = {
    "pending": r"\bpending\b|ያልተጀመር",
    "cutting": r"\bcutting\b|በመቁረጥ",
    "sewing": r"\bsewing\b|በመስፋት|በስፌት",
    "fitting": r"\bfitting\b|በመለካት|በሙከራ",
    "adjustment": r"\badjustments?\b|በማስተካከል",
    "ready": r"\bready\b|ዝግጁ|የተዘጋጁ",
    "delivered": r"\bdelivered\b|የተሰጡ|የተሰጠ|የተረከቡ|የተረከቡት",
    "cancelled": r"\bcancell?ed\b|የተሰረዙ|የተሰረዘ",
}


def order_scope(text):
    """Recognize count questions before the finance parser discards cancelled orders."""
    phrase = text.casefold()
    if re.search(r"\b(sales|revenue|value|deposit|paid|payments?|balance|profit|money|price|unpriced|unpaid)\b|ገቢ|ቀብድ|ዋጋ|ብር|ክፍያ|ሽያጭ", phrase):
        return None
    grouped = re.search(r"\b(status(?:es)?|branches|by branch|per branch|each branch|be branch|hunieta\w*|hu[nm]eta\w*)\b|ሁኔታ|በቅርንጫፍ|በየቅርንጫፉ", phrase)
    count = re.search(r"\b(how many|count|number of|total|sint|snt)\b|ስንት|ብዛት|ጠቅላላ", phrase)
    statuses = [key for key, pattern in STATUS_ALIASES.items() if re.search(pattern, phrase)]
    if not grouped and not (count and (statuses or re.search(r"\b(orders?|t[eiy]?za+z\w*)\b|ት[ዕእ]?ዛ[ዝዞ]", phrase))):
        return None
    if re.search(r"\b(open|unfinished|overdue|due today|late|appointments?|customers?|in progress)\b|ዘገዩ|ያልተጠናቀቁ|ቀጠሮ|ደንበኞች", phrase):
        return None
    if len(statuses) > 1:
        raise unknown()
    # Strip the grouping words only after the shop-scoped branch lookup.
    _, period = question_parts("orders " + re.sub(r"\bbranch\b|ቅርንጫፍ", " ", phrase))
    return period or "all", statuses[0] if statuses else None


def order_breakdown(ctx, user, orders, period="all", status=None):
    """One grouped query, including zeroes for visible branches without orders."""
    branch = ctx["branch"]
    visible = [branch] if branch else list(ctx["branches"])
    start, end = period_range(period, timezone.localdate())
    if start:
        orders = orders.filter(ordered_on__range=(start, end))
    choices = [(key, label) for key, label in Order.Status.choices if not status or key == status]
    if status:
        orders = orders.filter(status=status)
    totals = {key: 0 for key, _ in choices}
    buckets = {item.pk: totals.copy() for item in visible}
    grouped = orders.order_by().values("customer__branch_id", "status").annotate(n=Count("pk"))
    for row in grouped:
        key, code, n = row["customer__branch_id"], row["status"], row["n"]
        if key in buckets:
            buckets[key][code] = n
            totals[code] += n

    def group(item, values):
        cells = []
        for code, label in choices:
            query = {"status": code}
            if item and user.is_owner:
                query["branch"] = item.pk
            url = reverse("order_list", query=query) if not start and values[code] else ""
            cells.append({"code": code, "name": label, "n": values[code], "url": url})
        return {"name": item.name if item else "", "total": sum(values.values()), "cells": cells}

    ctx.update(topic="breakdown", breakdown=group(branch, totals),
               breakdown_period=PERIODS[period], filtered_status=Order.Status(status).label if status else "",
               by_branch=[] if branch else [group(item, buckets[item.pk]) for item in visible])


def respond(ctx, user, text, previous):
    branch, today = ctx["branch"], timezone.localdate()
    orders = active_orders(user, branch)
    number = re.search(r"\bTH-[0-9a-f]{12}\b", text, re.I)
    if number:
        rows = orders.filter(number=number.group().upper())
        ctx.update(orders=list(rows), label=local("Order status", "የትዕዛዝ ሁኔታ"), count=len(rows))
        return
    name_first = re.fullmatch(
        r"(.{1,121}?)[\s፡]+(?:ፈልግ(?:ልኝ)?|feli?g(?:li?gn)?)", text.rstrip(" ?፧።.!"), re.I,
    )
    search = name_first or re.fullmatch(r"(?:find|customer|search|ፈልግ|ደንበኛ)[ :፡]+(.{1,120})", text, re.I)
    if search:
        query = search[1].strip()
        if not query:
            raise unknown()
        people = customers_for(user).filter(is_archived=False)
        if branch:
            people = people.filter(branch=branch)
        matches = people.filter(customer_search(query))
        count = matches.count()
        # Try the name as written first. A final ን or n may be part of the name.
        if name_first and not count and len(query) > 1 and query.endswith(("ን", "n", "N")):
            matches = people.filter(customer_search(query[:-1].rstrip()))
            count = matches.count()
        ctx.update(people=list(matches.order_by("full_name", "pk")[:8]), count=count,
                   label=local("Matching customers", "የተገኙ ደንበኞች"))
        return
    if user.is_owner:
        text, branch = question_branch(text, ctx["branches"], branch)
        ctx["branch"] = branch
        orders = active_orders(user, branch)
    scope = order_scope(text)
    if scope:
        return order_breakdown(ctx, user, orders, *scope)
    topic, period, ctx["used_model"] = classify(text, previous)
    if topic == "breakdown":
        return order_breakdown(ctx, user, orders, period or "all")
    if topic in TOPICS:
        if period and (period != "today" or topic not in ("due_today", "appointments")):
            raise unknown()
        if topic == "appointments":
            rows = orders.filter(Order.status_filter("open", today), appointment_on=today).order_by("appointment_time")
        else:
            rows = orders.filter(Order.status_filter(topic, today)).order_by("delivery_on", "number")
            query = {"status": topic}
            if branch and user.is_owner:
                query["branch"] = branch.pk
            ctx["more"] = reverse("order_list", query=query)
        ctx.update(orders=list(rows[:8]), count=rows.count(), label=local(*SHORTCUTS[topic]),
                   appointments=topic == "appointments")
        return
    if not user.is_owner:
        raise ValidationError(local("Only a shop owner can open financial reports.",
                                    "የፋይናንስ ሪፖርት ማየት የሚችለው የሱቁ ባለቤት ብቻ ነው።"))
    period = period or "all"
    ctx.update(topic=topic, period_label=PERIODS[period],
               report=answer_question(user.shop, branch.pk if branch else None, period, topic, today))


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def chat(request):
    user = request.user
    if not user.branch_id or not AssistantPolicy.available(user.shop):
        raise PermissionDenied
    params = request.POST if request.method == "POST" else request.GET
    branches = user.shop.branches.all() if user.is_owner else user.shop.branches.filter(pk=user.branch_id)
    branch = selected_branch(branches, params.get("branch"))
    if not user.is_owner:
        branch = user.branch
    ctx = {"branches": branches, "branch": branch, "model_ready": finance_llm.installed(),
           "hosted_qwen": settings.HOSTED_QWEN,
           "am": translation.get_language() == "am",
           "suggestions": [local(*pair) for key, pair in SHORTCUTS.items()
                           if key in TOPICS or user.is_owner]}
    if request.method == "GET":
        if params.get("view") == "breakdown":
            order_breakdown(ctx, user, active_orders(user, branch))
        elif user.is_owner:
            ctx.update(topic="summary", period_label=PERIODS["today"],
                       report=answer_question(user.shop, branch.pk if branch else None,
                                              "today", "summary", timezone.localdate()))
        else:
            respond(ctx, user, local(*SHORTCUTS["due_today"]), "")
    else:
        question = params.get("suggestion", params.get("question", "")).strip()
        ctx["question"] = question[:200]
        try:
            if not 1 <= len(question) <= 200:
                raise ValidationError(local("Enter 1–200 characters.", "ከ1 እስከ 200 ፊደላት ያስገቡ።"))
            if not AssistantPolicy.reserve(user.shop):
                raise limit_error()
            respond(ctx, user, question, params.get("previous", ""))
        except ValidationError as error:
            ctx["error"] = error.message
    policy = AssistantPolicy.objects.filter(shop=user.shop).first() or AssistantPolicy()
    used = policy.used if policy.usage_date == timezone.localdate() else 0
    ctx["limit"] = policy.limit_for(user.shop)
    ctx["remaining"] = max(0, ctx["limit"] - used)
    partial = request.method == "POST" and request.headers.get("X-Assistant") == "reply"
    response = render(request, "shops/assistant_reply.html" if partial else "shops/assistant.html", ctx)
    if partial:
        response["X-Assistant"] = "reply"
    return response
