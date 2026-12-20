from contextlib import nullcontext
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.forms.models import model_to_dict
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from . import finance_llm
from .delivery import available_channels
from .finance import PERIODS, filter_by_state, finance_summary, ledger_orders, period_range, sales
from .finance_assistant import SUGGESTIONS, answer_question, interpret_question, question_branch
from .forms import (
    BranchForm, CustomerForm, MeasurementForm, MemberForm, NewMemberForm,
    OrderForm, OrderProgressForm, ProfileForm, RegistrationForm, ShopForm, SubscriptionRequestForm,
)
from .limits import TRIAL_DAYS, TRIAL_QUESTIONS
from .models import (
    AssistantPolicy, Branch, Customer, Feedback, LandingSettings, Measurement, Order, PublicContact,
    Shop, User, landing_counts, phone_digits,
)
from .order_filters import filter_orders
from .tracking_dashboard import tracking_summary


def owner_required(view):
    """Login is already enforced in settings. Only owners can manage a shop."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_owner:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapped


def shop_branches(shop):
    return shop.branches.annotate(member_count=Count("members")).order_by("name")


def shop_team(shop):
    return User.objects.filter(branch__shop=shop).select_related("branch").order_by(
        "-is_owner", "full_name", "username"
    )


def get_staff_member(shop, pk):
    return get_object_or_404(shop_team(shop), pk=pk, is_owner=False)


def customers_for(user):
    """Scope the directory before searching or looking up a customer UUID."""
    if not user.branch_id:
        raise PermissionDenied
    customers = Customer.objects.select_related("branch")
    if user.is_owner:
        return customers.filter(branch__shop_id=user.branch.shop_id)
    return customers.filter(branch_id=user.branch_id, is_archived=False)


@login_not_required
@sensitive_post_parameters()
@require_http_methods(["GET", "HEAD", "POST"])
def register(request, free_trial=False):
    if settings.CUSTOMER_MODE:
        raise Http404
    if request.user.is_authenticated:
        return redirect("dashboard")
    throttled = False
    if free_trial and request.method == "POST":
        key = f"trial-registration:{request.META.get('REMOTE_ADDR', 'local')}"
        try:
            attempts = 1 if cache.add(key, 1, timeout=60) else cache.incr(key)
        except ValueError:
            attempts = 1
        throttled = attempts > 8
    form = RegistrationForm(request.POST if request.method == "POST" and not throttled else None)
    if form.is_valid():
        try:
            owner = form.register(free_trial=free_trial)
        except IntegrityError:  # Another registration may have claimed the username.
            form.add_error("username", _("That username is taken. Try another one."))
        else:
            if free_trial:
                login(request, owner)
                return redirect("dashboard")
            return redirect("registration_pending")
    return render(request, "shops/register.html", {
        "form": form, "free_trial": free_trial, "trial_days": TRIAL_DAYS, "trial_questions": TRIAL_QUESTIONS,
        "throttled": throttled,
    }, status=429 if throttled else 200)


@login_not_required
@sensitive_post_parameters()
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def subscription_request(request):
    """Let an owner request activation, including just after an expired trial login."""
    if settings.CUSTOMER_MODE:
        raise Http404
    if request.user.is_authenticated:
        owner = request.user
        if not owner.is_owner:
            raise PermissionDenied
    else:
        grant = request.session.get("trial_request")
        if not grant or grant["until"] <= timezone.now().timestamp():
            return redirect("login")
        owner = User.objects.select_related("branch").filter(
            pk=grant["owner"], branch__shop_id=grant["shop"], is_owner=True, is_active=True,
        ).first()
        if not owner or owner.get_session_auth_hash() != grant["auth"]:
            return redirect("login")

    shop = get_object_or_404(
        Shop.objects.select_for_update(), pk=owner.branch.shop_id, status=Shop.Status.ACTIVE, is_trial=True,
    )
    form = SubscriptionRequestForm(
        request.POST if request.method == "POST" else None, initial={"phone": shop.phone},
    )
    if request.method == "POST" and (shop.upgrade_requested_at or form.is_valid()):
        if not shop.upgrade_requested_at:
            shop.phone = form.cleaned_data["phone"]
            shop.upgrade_requested_at = timezone.now()
            shop.save(update_fields=["phone", "upgrade_requested_at"])
        request.session.pop("trial_request", None)
        messages.success(request, _("Subscription requested. The administrator can now contact you by phone."))
        return redirect("dashboard" if request.user.is_authenticated else "login")
    return render(request, "shops/subscription_request.html", {"shop": shop, "form": form})


@login_not_required
def registration_pending(request):
    return render(request, "shops/pending.html")


@login_not_required
@require_http_methods(["GET", "HEAD"])
def public_page(request, page="landing"):
    if settings.CUSTOMER_MODE:
        raise Http404
    if page == "landing" and request.user.is_authenticated:
        return redirect("dashboard")
    context = {
        "contact": PublicContact.objects.first(),
        "trial_days": TRIAL_DAYS,
        "trial_questions": TRIAL_QUESTIONS,
    }
    if page == "landing" and LandingSettings.is_published():
        context["counts"] = landing_counts()
        context["testimonials"] = Feedback.public_quotes()
    return render(request, f"shops/{page}.html", context)


def dashboard(request):
    if request.user.is_superuser:
        return redirect("admin:index")
    shop = request.user.shop
    today = timezone.localdate()
    active_orders = orders_for(request.user).filter(is_archived=False, customer__is_archived=False)
    todays_orders = active_orders.filter(
        Order.status_filter("open", today), Q(appointment_on=today) | Q(delivery_on=today),
    )
    context = {
        "shop": shop,
        "today": today,
        "tracking": tracking_summary(active_orders, today),
        "suggest_email": not request.user.recovery_email and "email" in available_channels(),
        "schedule": todays_orders.aggregate(
            appointments=Count("pk", filter=Q(appointment_on=today)),
            deliveries=Count("pk", filter=Q(delivery_on=today)),
        ),
        "customer_count": customers_for(request.user).filter(is_archived=False).count(),
    }
    if request.user.is_owner:
        branches = shop_branches(shop)
        members = shop_team(shop)
        context.update(
            finance=finance_summary(sales(shop)),
            branch_count=shop.branches.count(),
            active_count=shop.active_users.count(),
            local_license=settings.CUSTOMER_MODE and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1"),
            member_count=members.count(),
            branches=branches[:4],
            members=members[:4],
        )
    return render(request, "shops/dashboard.html", context)


@owner_required
def shop_edit(request):
    form = ShopForm(request.POST or None, instance=request.user.shop)
    if form.is_valid():
        # A concurrent admin decision must never be overwritten by this form.
        form.instance.save(update_fields=["phone"] if settings.CUSTOMER_MODE else ["name", "phone"])
        messages.success(request, _("Shop details saved."))
        return redirect("dashboard")
    return render(request, "shops/edit.html", {"form": form, "title": _("Shop details")})


@owner_required
def branch_list(request):
    branches = shop_branches(request.user.shop)
    page = Paginator(branches, 20).get_page(request.GET.get("page"))
    return render(request, "shops/branches.html", {"page": page})


@owner_required
def branch_form(request, pk=None):
    shop = request.user.shop
    branch = get_object_or_404(shop.branches, pk=pk) if pk else Branch(shop=shop)
    form = BranchForm(request.POST or None, instance=branch)
    if form.is_valid():
        try:
            form.save()
        except ValidationError as error:
            form.add_error(None, error)
        except IntegrityError:
            form.add_error("name", _("This branch name is already in use."))
        else:
            messages.success(request, _("Branch saved."))
            return redirect("branch_list")
    return render(request, "shops/edit.html", {
        "form": form, "title": _("Edit branch") if pk else _("Add branch"),
        "cancel": "branch_list", "submit": _("Save changes") if pk else _("Add branch"),
    })


def query_uuid(value):
    try:
        return UUID(value)
    except ValueError:
        raise Http404 from None


def customer_search(query):
    match = Q(full_name__icontains=query)
    digits = phone_digits(query)
    if digits and all(c.isdigit() or c in "+- ()" for c in query):
        match |= Q(phone_digits__contains=digits)
        # A complete Ethiopian number can be entered locally or with +251.
        if len(digits) == 10 and digits.startswith("0"):
            match |= Q(phone_digits="251" + digits[1:])
        elif len(digits) == 12 and digits.startswith("251"):
            match |= Q(phone_digits="0" + digits[3:])
    return match


def selected_branch(branches, selected):
    if selected:
        return get_object_or_404(branches, pk=query_uuid(selected))


def branch_filter(request):
    if not request.user.is_owner:
        return None, None
    branches = request.user.shop.branches.all()
    branch = selected_branch(branches, request.GET.get("branch"))
    return branches, branch.pk if branch else None


@owner_required
def finance(request):
    branches, branch_id = branch_filter(request)
    orders = sales(request.user.shop, branch_id)
    period = request.GET.get("period", "all")
    state = request.GET.get("state", "")
    basis = request.GET.get("basis", "orders")
    start, end = period_range(period, timezone.localdate())
    orders = filter_by_state(orders, state)
    rows = ledger_orders(orders, basis, start, end)
    totals = finance_summary(orders, start, end)
    rows = rows.select_related("customer__branch").defer("notes", "measurement_snapshot")
    page = Paginator(rows, 20).get_page(request.GET.get("page"))
    if basis == "payments":
        for order in page.object_list:
            order.received_deposit = order.deposit if order.has_deposit else 0
            order.received_final = order.total - order.deposit if order.has_final else 0
            order.received = order.received_deposit + order.received_final
    return render(request, "shops/finance.html", {
        "finance": totals, "page": page, "branches": branches, "branch_id": branch_id,
        "period": period, "periods": PERIODS, "state": state, "basis": basis,
    })


@owner_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("question", "example")
def finance_assistant(request):
    asking = request.method == "POST"
    params = request.POST if asking else request.GET
    shop = request.user.shop
    if not AssistantPolicy.available(shop):
        raise PermissionDenied
    branches = shop.branches.all()
    branch = selected_branch(branches, params.get("branch"))
    period = params.get("period", "all")
    if period not in PERIODS:
        raise Http404

    context = {
        "branches": branches, "branch": branch, "periods": PERIODS, "suggestions": SUGGESTIONS,
        "llm_installed": finance_llm.installed(),
        "hosted_qwen": settings.HOSTED_QWEN,
    }
    if asking:
        question = params.get("example", params.get("question", "")).strip()
        try:
            if question and len(question) <= 200 and not AssistantPolicy.reserve(shop):
                from .assistant import limit_error
                raise limit_error()
            if "example" in params:
                intent, requested_period = interpret_question(question)
            else:
                text, branch = question_branch(question, branches, branch)
                context["branch"] = branch
                intent, requested_period, context["used_llm"] = finance_llm.read_question(text)
        except ValidationError as error:
            context["error"] = error.message
        else:
            period = requested_period or period
            context["answer"] = answer_question(
                shop, branch.pk if branch else None, period, intent, timezone.localdate(),
            )
        context["question"] = question[:200]
    context["period"] = period
    return render(request, "shops/finance_assistant.html", context)


def customer_list(request, choosing=False):
    user = request.user
    archived = not choosing and user.is_owner and request.GET.get("archived") == "1"
    customers = customers_for(user).filter(is_archived=archived)
    branches, branch_id = branch_filter(request)
    if branch_id:
        customers = customers.filter(branch_id=branch_id)
    query = request.GET.get("q", "").strip()[:120]
    if query:
        customers = customers.filter(customer_search(query))

    page = Paginator(customers.defer("notes", "address"), 20).get_page(request.GET.get("page"))
    return render(request, "shops/customers.html", {
        "page": page, "q": query, "archived": archived, "branches": branches,
        "branch_id": branch_id, "choosing": choosing,
    })


def customer_detail(request, pk):
    customer = get_object_or_404(customers_for(request.user), pk=pk)
    archived = request.user.is_owner and request.GET.get("archived") == "1"
    records = customer.measurements.filter(is_archived=archived).defer("notes")
    page = Paginator(records, 10).get_page(request.GET.get("page"))
    return render(request, "shops/customer_detail.html", {
        "customer": customer, "page": page, "archived": archived,
        "recent_orders": customer.orders.filter(is_archived=False).select_related("assigned_to").defer(
            "notes", "measurement_snapshot"
        )[:3],
    })


def customer_form(request, pk=None):
    user = request.user
    customers = customers_for(user).filter(is_archived=False)
    posting = request.method == "POST"
    # Recheck access when saving, in case the owner moved or archived this record.
    with transaction.atomic() if posting else nullcontext():
        if pk:
            if posting:
                customers = customers.select_for_update()
            customer = get_object_or_404(customers, pk=pk)
        else:
            customer = Customer(branch=user.branch, created_by=user)
        form = CustomerForm(request.POST if posting else None, instance=customer, user=user)
        if form.is_valid():
            form.save()
            messages.success(request, _("Customer saved."))
            return redirect("customer_detail", pk=customer.pk)
    return render(request, "shops/edit.html", {
        "title": _("Edit customer") if pk else _("Add customer"),
        "form": form, "cancel": "customer_list", "customer_id": pk,
        "subtitle": "" if user.is_owner else user.branch.name,
        "submit": _("Save changes") if pk else _("Add customer"),
    })


@owner_required
@require_POST
@transaction.atomic
def customer_status(request, pk, archived):
    customer = get_object_or_404(
        customers_for(request.user).select_for_update(), pk=pk, is_archived=not archived
    )
    customer.is_archived = archived
    customer.save(update_fields=["is_archived", "updated_at"])
    messages.success(request, _("Customer archived.") if archived else _("Customer restored."))
    return redirect("customer_detail", pk=pk)


def measurement_detail(request, customer_pk, pk):
    customer = get_object_or_404(customers_for(request.user), pk=customer_pk)
    records = customer.measurements.all()
    if not request.user.is_owner:
        records = records.filter(is_archived=False)
    measurement = get_object_or_404(records, pk=pk)
    return render(request, "shops/measurement_detail.html", {
        "customer": customer, "measurement": measurement,
    })


def measurement_form(request, customer_pk, pk=None):
    posting = request.method == "POST"
    source = None
    initial = {}
    with transaction.atomic() if posting else nullcontext():
        # Lock the customer while saving so a branch move or archive cannot race the edit.
        customers = customers_for(request.user)
        if posting:
            customers = customers.select_for_update()
        customer = get_object_or_404(customers, pk=customer_pk, is_archived=False)
        records = customer.measurements.filter(is_archived=False)
        if pk:
            measurement = get_object_or_404(records, pk=pk)
        else:
            measurement = Measurement(customer=customer, created_by=request.user)
            if request.GET.get("copy"):
                source_id = query_uuid(request.GET["copy"])
                source = get_object_or_404(records, pk=source_id)
                # A new fitting has its own date, notes and author.
                initial = model_to_dict(source, fields=[
                    "garment", "unit", "fit", "standard_size", *Measurement.SIZE_FIELDS,
                ])
                initial["custom_sizes"] = source.custom_sizes

        charts = {}
        for chart in request.user.shop.size_charts.all():
            charts.setdefault(chart.garment, {})[chart.size] = {"unit": chart.unit, "sizes": chart.sizes}
        form = MeasurementForm(
            request.POST if posting else None, instance=measurement, initial=initial, charts=charts,
        )
        if posting and "apply_size" in request.POST:
            form.apply_size()
        elif form.is_valid():
            form.save()
            messages.success(request, _("Measurements saved."))
            return redirect("measurement_detail", customer_pk=customer.pk, pk=measurement.pk)
    return render(request, "shops/measurement_form.html", {
        "customer": customer, "form": form, "source": source, "measurement_id": pk,
        "garment_fields": Measurement.GARMENT_FIELDS, "charts": charts, "custom_rows": form.custom_rows,
        "title": _("Edit measurements") if pk else _("Add measurements"),
    })


@owner_required
@require_POST
@transaction.atomic
def measurement_status(request, customer_pk, pk, archived):
    customer = get_object_or_404(
        customers_for(request.user).select_for_update(), pk=customer_pk, is_archived=False
    )
    measurement = get_object_or_404(customer.measurements, pk=pk, is_archived=not archived)
    measurement.is_archived = archived
    measurement.save(update_fields=["is_archived", "updated_at"])
    messages.success(request, _("Measurements archived.") if archived else _("Measurements restored."))
    return redirect("measurement_detail", customer_pk=customer.pk, pk=pk)


def orders_for(user):
    orders = Order.objects.filter(customer__in=customers_for(user)).select_related("customer__branch")
    return orders if user.is_owner else orders.filter(is_archived=False)


def order_list(request):
    user = request.user
    archived = user.is_owner and request.GET.get("archived") == "1"
    orders = orders_for(user).filter(is_archived=archived)
    customer = None
    if request.GET.get("customer"):
        customer = get_object_or_404(customers_for(user), pk=query_uuid(request.GET["customer"]))
        orders = orders.filter(customer=customer)
    branches, branch_id = branch_filter(request)
    if branch_id:
        orders = orders.filter(customer__branch_id=branch_id)
    query = request.GET.get("q", "").strip()[:120]
    if query:
        customers = customers_for(user).filter(customer_search(query))
        orders = orders.filter(Q(number__icontains=query) | Q(customer__in=customers))
    orders, filters = filter_orders(request, orders.select_related("assigned_to"), timezone.localdate())
    page = Paginator(orders.defer("notes", "measurement_snapshot"), 20).get_page(request.GET.get("page"))
    return render(request, "shops/orders.html", {
        "page": page, "q": query, "archived": archived, "branches": branches,
        "branch_id": branch_id, "customer": customer, **filters,
    })


def order_detail(request, pk):
    order = get_object_or_404(orders_for(request.user).select_related("assigned_to"), pk=pk)
    editable = not order.is_archived and not order.customer.is_archived
    form = None
    if editable and (request.user.is_owner or not order.is_closed):
        form = OrderProgressForm(order=order, user=request.user)
    return render_order(request, order, form)


def render_order(request, order, form):
    return render(request, "shops/order_detail.html", {
        "order": order, "customer": order.customer, "progress_form": form, "history": order.history.all(),
    })


@require_POST
@transaction.atomic
def order_progress(request, pk):
    order = get_object_or_404(
        orders_for(request.user).select_for_update(), pk=pk, is_archived=False, customer__is_archived=False,
    )
    if not request.user.is_owner and (
        order.is_closed or "assigned_to" in request.POST or request.POST.get("status") == Order.Status.CANCELLED
    ):
        raise PermissionDenied
    form = OrderProgressForm(request.POST, order=order, user=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, _("Order progress updated."))
        return redirect("order_detail", pk=order.pk)
    return render_order(request, order, form)


def order_form(request, customer_pk=None, pk=None):
    posting = request.method == "POST"
    initial = {}
    with transaction.atomic() if posting else nullcontext():
        if pk:
            orders = orders_for(request.user)
            if posting:
                orders = orders.select_for_update()
            order = get_object_or_404(orders, pk=pk, is_archived=False, customer__is_archived=False)
            if order.is_closed and not request.user.is_owner:
                raise PermissionDenied
            customer = order.customer
        else:
            customers = customers_for(request.user)
            if posting:
                customers = customers.select_for_update()
            customer = get_object_or_404(customers, pk=customer_pk, is_archived=False)
            order = Order(customer=customer, created_by=request.user)
            if not posting and request.GET.get("measurement"):
                source = get_object_or_404(
                    customer.measurements, pk=query_uuid(request.GET["measurement"]), is_archived=False
                )
                initial = {"garment": source.garment, "measurement": source.pk}
        # Without JavaScript the garment picker can refresh the list without
        # saving or validating the rest of a partially completed order.
        refreshing = posting and "show_measurements" in request.POST
        if refreshing:
            initial = request.POST.dict()
        form = OrderForm(request.POST if posting and not refreshing else None, instance=order, initial=initial, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, _("Order saved."))
            return redirect("order_detail", pk=order.pk)
    return render(request, "shops/order_form.html", {
        "form": form, "order_id": pk, "customer": customer,
        "title": _("Edit order") if pk else _("New order"),
    })


@owner_required
@require_POST
@transaction.atomic
def order_archive(request, pk, archived):
    order = get_object_or_404(
        orders_for(request.user).select_for_update(), pk=pk,
        is_archived=not archived, customer__is_archived=False,
    )
    order.is_archived = archived
    order.save(update_fields=["is_archived", "updated_at"])
    messages.success(request, _("Order archived.") if archived else _("Order restored."))
    return redirect("order_detail", pk=order.pk)


@owner_required
def team(request):
    members = shop_team(request.user.shop)
    page = Paginator(members, 20).get_page(request.GET.get("page"))
    return render(request, "shops/team.html", {"page": page})


@owner_required
@sensitive_post_parameters()
def member_form(request, pk=None):
    shop = request.user.shop
    if pk:
        member = get_staff_member(shop, pk)
        form = MemberForm(request.POST or None, instance=member)
    else:
        member = None
        form = NewMemberForm(request.POST or None, shop=shop, initial={"branch": request.user.branch})
    if form.is_valid():
        try:
            if member:
                member.save(update_fields=["full_name", "branch"])
            else:
                form.save()
        except ValidationError as error:
            form.add_error(None, error)
        except IntegrityError:
            form.add_error(None, _("Could not save this member. Check the username and branch."))
        else:
            messages.success(request, _("Team member saved."))
            return redirect("team")
    return render(request, "shops/edit.html", {
        "form": form, "title": _("Edit team member") if pk else _("Add team member"),
        "cancel": "team", "submit": _("Save changes") if pk else _("Add member"),
        "member": member,
    })


@owner_required
@require_POST
def member_status(request, pk):
    member = get_staff_member(request.user.shop, pk)
    state = request.POST.get("active")
    if state not in ("0", "1"):
        return HttpResponseBadRequest(_("Choose an account status."))
    member.is_active = state == "1"
    member.session_version = F("session_version") + 1
    try:
        member.save(update_fields=["is_active", "session_version"])
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("team")
    message = _("Account activated.") if member.is_active else _("Account deactivated.")
    messages.success(request, message)
    return redirect("team")


@owner_required
@sensitive_post_parameters()
def member_password(request, pk):
    member = get_staff_member(request.user.shop, pk)
    form = SetPasswordForm(member, request.POST or None)
    if form.is_valid():
        member = form.save(commit=False)
        member.save(update_fields=["password"])
        messages.success(request, _("Team member password updated."))
        return redirect("team")
    return render(request, "shops/edit.html", {
        "title": _("Reset password"), "form": form, "cancel": "team",
        "subtitle": _("Set a new password for %(name)s (@%(username)s).") % {
            "name": member.full_name, "username": member.username,
        },
        "submit": _("Reset password"),
    })


def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if form.is_valid():
        request.user.save(update_fields=["full_name"])
        messages.success(request, _("Profile saved."))
        return redirect("profile")
    return render(request, "shops/edit.html", {
        "form": form, "title": _("My profile"), "show_profile": True,
        "channels": available_channels(),
    })


@sensitive_post_parameters()
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if form.is_valid():
        user = form.save(commit=False)
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        messages.success(request, _("Password changed."))
        return redirect("profile")
    return render(request, "shops/edit.html", {
        "form": form, "title": _("Change password"), "cancel": "profile",
        "submit": _("Change password"),
    })
