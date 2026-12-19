from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.db import IntegrityError, transaction
from django.db.models import Count, F, OuterRef, Q, Subquery
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.views.decorators.debug import sensitive_post_parameters

from .delivery import available_channels
from .ethiopian import EthiopianDateField, format_date
from .forms import RegistrationForm, SignInForm
from .issuer import issue_license
from .licensing import LicenseError
from .limits import TRIAL_QUESTIONS
from .models import AssistantPolicy, Branch, Shop, User

UPGRADE_REQUESTED = Q(is_trial=True, upgrade_requested_at__isnull=False)


class SuperAdminLoginForm(SignInForm):
    """Use the same login throttling as the shop sign-in page."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not (user.is_staff and user.is_superuser):
            raise self.get_invalid_login_error()


class SuperAdminSite(admin.AdminSite):
    site_header = "MEKES Super Admin"
    site_title = "MEKES Admin"
    index_title = "Manage all shops"
    site_url = None
    login_form = SuperAdminLoginForm

    def has_permission(self, request):
        # Check every admin request, including existing shop sessions.
        return super().has_permission(request) and request.user.is_superuser

    def index(self, request, extra_context=None):
        counts = Shop.objects.aggregate(
            pending_count=Count("pk", filter=Q(status=Shop.Status.PENDING)),
            upgrade_count=Count("pk", filter=UPGRADE_REQUESTED),
        )
        # This site runs only on the management server. Never show personal addresses here.
        accounts = User.objects.filter(
            Q(branch__shop__expires_on__isnull=True, branch__shop__is_trial=False)
            | Q(branch__shop__expires_on__gte=timezone.localdate()),
            branch__shop__status=Shop.Status.ACTIVE, is_active=True, is_superuser=False,
        ).exclude(password__startswith=UNUSABLE_PASSWORD_PREFIX)
        return super().index(request, {
            **(extra_context or {}), **counts,
            "email_configured": "email" in available_channels(),
            "recovery_accounts": accounts.aggregate(
                total=Count("pk"), verified=Count("pk", filter=~Q(recovery_email="")),
            ),
        })

    def get_urls(self):
        return [
            path("register-shop/", self.admin_view(self.register_shop), name="register_shop"),
        ] + super().get_urls()

    @method_decorator(sensitive_post_parameters())
    def register_shop(self, request):
        """A Super Admin can register and approve a shop in one step."""
        form = RegistrationForm(request.POST if request.method == "POST" else None)
        if form.is_valid():
            try:
                with transaction.atomic():
                    owner = form.register(status=Shop.Status.ACTIVE)
                    self.get_model_admin(Shop).log_addition(request, owner.shop, "Registered and approved")
            except IntegrityError:
                form.add_error("username", "That username is taken. Try another one.")
            else:
                messages.success(request, f"{owner.shop.name} is active. The owner can sign in now.")
                return redirect("admin:shops_shop_changelist")
        return render(request, "shops/register.html", {"form": form, "admin_registration": True})


admin_site = SuperAdminSite()


class IssueLicenseForm(forms.Form):
    device = forms.RegexField(
        regex=r"^[0-9a-fA-F]{64}$", label="Device code",
        widget=forms.TextInput(attrs={"class": "vLargeTextField", "autocomplete": "off"}),
        error_messages={"invalid": "Paste all 64 characters from the customer's computer."},
    )


class ShopAdminForm(forms.ModelForm):
    expires_on = EthiopianDateField(
        required=False, label="Expires on",
        help_text="Last day of access in the Ethiopian calendar. Only subscriptions can have no expiry.",
    )

    def clean(self):
        data = super().clean()
        if self.instance.is_trial and not data.get("is_trial"):
            expiry = data.get("expires_on")
            if expiry and expiry < timezone.localdate():
                self.add_error("expires_on", "Choose a new subscription expiry or clear the date for no expiry.")
        return data


def local_timestamp(value):
    if value is None:
        return "—"
    local = timezone.localtime(value)
    return f"{format_date(local.date())} · {local:%H:%M}"


@admin.display(description="Created at", ordering="created_at")
def created_date(obj):
    return local_timestamp(obj.created_at)


@admin.register(AssistantPolicy, site=admin_site)
class AssistantAdmin(admin.ModelAdmin):
    list_display = ("shop", "enabled", "effective_limit", "used", "usage_date")
    list_filter = ("enabled",)
    search_fields = ("shop__name",)
    list_select_related = ("shop",)
    autocomplete_fields = ("shop",)

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "daily_limit":
            kwargs["help_text"] = (
                f"Questions per shop per local day. Free trials are capped at {TRIAL_QUESTIONS}. "
                "The configured limit applies in full after the shop upgrades."
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    @admin.display(description="Daily limit")
    def effective_limit(self, obj):
        return obj.limit_for(obj.shop)

    def get_readonly_fields(self, request, obj=None):
        return ("usage_date", "used", "shop") if obj else ("usage_date", "used")

    def has_delete_permission(self, request, obj=None):
        return False


class SubscriptionFilter(admin.SimpleListFilter):
    title = "subscription"
    parameter_name = "subscription"

    def lookups(self, request, model_admin):
        return [("requested", "Upgrade requested"), ("trial", "Free trial"), ("ended", "Expired trial")]

    def queryset(self, request, queryset):
        if self.value() == "requested":
            return queryset.filter(UPGRADE_REQUESTED)
        if self.value() == "trial":
            return queryset.filter(is_trial=True)
        if self.value() == "ended":
            return queryset.filter(is_trial=True).exclude(expires_on__gte=timezone.localdate())
        return queryset


@admin.register(Shop, site=admin_site)
class ShopAdmin(admin.ModelAdmin):
    form = ShopAdminForm
    list_display = (
        "name", "status", "owner", "plan", "trial_status", "expiry_date", "license_link", "phone", created_date,
    )
    list_filter = ("status", SubscriptionFilter, "plan")
    ordering = ("-created_at",)
    search_fields = ("name", "phone", "branches__members__username")
    readonly_fields = ("id", created_date, "upgrade_request", "license_link", "assistant_link")
    fieldsets = (
        (None, {"fields": ("name", "phone", "status", "id", created_date)}),
        ("Subscription", {
            "fields": ("upgrade_request", "is_trial", "plan", "max_branches", "max_users", "expires_on",
                       "license_link", "assistant_link"),
            "description": "Branches / active users by plan – Basic 1 / 3, Standard 3 / 10, "
                           "Premium 10 / 30, Enterprise unlimited. Save changes before issuing a license. "
                           f"Free trials allow one branch and up to {TRIAL_QUESTIONS} AI questions per day. "
                           "After confirming payment, clear Free trial, choose the plan and expiry, then save.",
        }),
    )
    actions = ("approve_shops", "reject_shops", "suspend_shops", "activate_shops")

    @admin.display(description="Trial")
    def trial_status(self, obj):
        if not obj.is_trial:
            return "—"
        if obj.upgrade_requested_at:
            return "Upgrade requested"
        return "Free trial" if obj.trial_days_remaining else "Expired trial"

    @admin.display(description="Upgrade requested")
    def upgrade_request(self, obj):
        return local_timestamp(obj.upgrade_requested_at)

    @admin.display(description="Expires on", ordering="expires_on")
    def expiry_date(self, obj):
        if obj.is_trial and not obj.expires_on:
            return "Missing trial expiry"
        return format_date(obj.expires_on) if obj.expires_on else "No expiry"

    def get_urls(self):
        return [
            path("<uuid:pk>/license/", self.admin_site.admin_view(self.download_license),
                 name="shops_shop_license"),
        ] + super().get_urls()

    @admin.display(description="AI assistant")
    def assistant_link(self, obj):
        if not obj or obj._state.adding:
            return "Save this shop to configure the assistant."
        policy = getattr(obj, "assistant_policy", None)
        if policy is None:
            url = reverse("admin:shops_assistantpolicy_add", query={"shop": obj.pk})
            return format_html('<a href="{}">Enabled by default · {} questions per day · Configure</a>',
                               url, AssistantPolicy().limit_for(obj))
        url = reverse("admin:shops_assistantpolicy_change", args=[obj.pk])
        return format_html('<a href="{}">{} · {} questions per day</a>', url,
                           "Enabled" if policy.enabled else "Disabled", policy.limit_for(obj))

    @admin.display(description="Offline license")
    def license_link(self, obj):
        if not obj or obj._state.adding or obj.status != Shop.Status.ACTIVE or obj.is_trial:
            return "—"
        url = reverse("admin:shops_shop_license", args=[obj.pk])
        return format_html('<a href="{}">Issue license</a>', url)

    @transaction.atomic
    def download_license(self, request, pk):
        shop = get_object_or_404(Shop.objects.select_for_update(), pk=pk, is_trial=False)
        form = IssueLicenseForm(request.POST if request.method == "POST" else None)
        if form.is_valid():
            device = form.cleaned_data["device"]
            try:
                data = issue_license(shop, device)
            except LicenseError as error:
                form.add_error(None, str(error))
            else:
                self.log_change(request, shop, f"Issued {shop.plan} license for device ending {device[-8:]}.")
                response = HttpResponse(data, content_type="application/octet-stream")
                response["Content-Disposition"] = f'attachment; filename="TailorHub-{shop.pk}.thlicense"'
                return response
        return render(request, "admin/shop_license.html", {
            **self.admin_site.each_context(request), "form": form, "shop": shop,
            "title": f"Issue offline license for {shop.name}",
        })

    def get_queryset(self, request):
        # Distinguish two applications with the same business name without per-row queries.
        owners = User.objects.filter(branch__shop=OuterRef("pk"), is_owner=True)
        first_owner = owners.order_by("date_joined").values("username")[:1]
        return super().get_queryset(request).annotate(owner_name=Subquery(first_owner))

    @admin.display(description="Owner username")
    def owner(self, obj):
        return obj.owner_name

    def save_model(self, request, obj, form, change):
        if not obj.is_trial:
            obj.upgrade_requested_at = None
        super().save_model(request, obj, form, change)
        if change and ({"expires_on", "is_trial"}.intersection(form.changed_data) or (
            "status" in form.changed_data and obj.status != Shop.Status.ACTIVE
        )):
            self.revoke_sessions([obj.pk])

    def revoke_sessions(self, shop_ids):
        # Reopening a shop must not revive old sessions or enable disabled staff.
        User.objects.filter(branch__shop_id__in=shop_ids).update(session_version=F("session_version") + 1)

    @transaction.atomic
    def change_status(self, request, queryset, source, target):
        shops = list(queryset.filter(status=source).select_for_update())
        if not shops:
            self.message_user(request, f"Select shops marked {source.label}.", messages.WARNING)
            return
        ids = [shop.pk for shop in shops]
        Shop.objects.filter(pk__in=ids).update(status=target)
        if target != Shop.Status.ACTIVE:
            self.revoke_sessions(ids)
        for shop in shops:
            self.log_change(request, shop, f"Status changed from {source.label} to {target.label}.")
        self.message_user(request, f"Changed {len(ids)} shop(s) from {source.label} to {target.label}.")

    @admin.action(description="Approve pending shops")
    def approve_shops(self, request, queryset):
        self.change_status(request, queryset, Shop.Status.PENDING, Shop.Status.ACTIVE)

    @admin.action(description="Reject pending shops")
    def reject_shops(self, request, queryset):
        self.change_status(request, queryset, Shop.Status.PENDING, Shop.Status.REJECTED)

    @admin.action(description="Suspend active shops")
    def suspend_shops(self, request, queryset):
        self.change_status(request, queryset, Shop.Status.ACTIVE, Shop.Status.SUSPENDED)

    @admin.action(description="Reactivate suspended shops")
    def activate_shops(self, request, queryset):
        self.change_status(request, queryset, Shop.Status.SUSPENDED, Shop.Status.ACTIVE)


@admin.register(Branch, site=admin_site)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "shop", "phone", "address")
    list_select_related = ("shop",)
    list_filter = ("shop",)
    search_fields = ("name", "shop__name", "phone")
    readonly_fields = ("id", created_date)


@admin.register(User, site=admin_site)
class AccountAdmin(UserAdmin):
    list_display = ("username", "full_name", "role", "shop", "branch", "is_active")
    list_filter = ("is_superuser", "is_owner", "is_active", "branch__shop")
    list_select_related = ("branch__shop",)
    search_fields = ("username", "full_name", "branch__name", "branch__shop__name")
    readonly_fields = ("id", "is_superuser", "login_date", "joined_date")
    fieldsets = (
        (None, {"fields": ("username", "password", "full_name", "email")}),
        ("Access", {"fields": ("branch", "is_owner", "is_active", "is_superuser")}),
        ("Account details", {"fields": ("id", "login_date", "joined_date")}),
    )
    # Use createsuperuser for platform accounts. The web form creates shop accounts.
    add_fieldsets = (
        (None, {"fields": ("username", "full_name", "branch", "is_owner")}),
        ("Password", {"fields": ("usable_password", "password1", "password2")}),
    )

    @admin.display(description="Last login")
    def login_date(self, obj):
        return local_timestamp(obj.last_login)

    @admin.display(description="Date joined")
    def joined_date(self, obj):
        return local_timestamp(obj.date_joined)

    @admin.display(description="Role")
    def role(self, obj):
        if obj.is_superuser:
            return "Super Admin"
        return "Owner" if obj.is_owner else "Staff"

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.is_superuser:
            return self.readonly_fields + ("branch", "is_owner")
        return self.readonly_fields

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Many shops can have a branch called "Main".
        if db_field.name == "branch":
            kwargs["queryset"] = Branch.objects.select_related("shop").order_by("shop__name", "name")
        field = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if db_field.name == "branch":
            field.label_from_instance = lambda branch: f"{branch.shop} / {branch.name}"
        return field

    def save_model(self, request, obj, form, change):
        if change and {"branch", "is_owner", "is_active"}.intersection(form.changed_data):
            obj.session_version = F("session_version") + 1
        super().save_model(request, obj, form, change)
