from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import zip_longest

from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .ethiopian import EthiopianDateField, EthiopianDateInput, format_date
from .limits import TRIAL_DAYS
from .models import Branch, Customer, Measurement, Order, Shop, User, phone_digits, phone_number


class SignInForm(AuthenticationForm):
    """Slow repeated guesses on this single-computer server."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            placeholder=_("Enter your username"), autocomplete="username"
        )
        self.fields["password"].widget.attrs["placeholder"] = _("Enter your password")

    def clean(self):
        shop_login = self.request.resolver_match and self.request.resolver_match.view_name == "login"
        if shop_login:
            self.request.session.pop("trial_request", None)
        key = f"sign-in:{self.request.META.get('REMOTE_ADDR', 'local')}"
        if cache.get(key, 0) >= 8:
            raise forms.ValidationError(_("Too many attempts. Please wait a minute and try again."))
        try:
            data = super().clean()
        except forms.ValidationError:
            # Only a correct password can reveal a shop's registration status.
            if getattr(self.request, "subscription_error", None):
                owner = getattr(self.request, "expired_trial_owner", None)
                if owner and shop_login and not owner.shop.upgrade_requested_at:
                    # A short-lived permission to request a subscription, never a shop login.
                    self.request.session.cycle_key()
                    self.request.session["trial_request"] = {
                        "owner": str(owner.pk), "shop": str(owner.shop.pk), "auth": owner.get_session_auth_hash(),
                        "until": int(timezone.now().timestamp()) + 600,
                    }
                raise forms.ValidationError(self.request.subscription_error)
            status = getattr(self.request, "blocked_shop_status", None)
            if status:
                raise forms.ValidationError({
                    Shop.Status.PENDING: _("Your shop is pending approval. Sign in again after the Super Admin approves it."),
                    Shop.Status.REJECTED: _("Your shop registration was rejected. Contact the Super Admin for help."),
                    Shop.Status.SUSPENDED: _("Your shop is suspended. Contact the Super Admin to restore access."),
                }[status])
            cache.set(key, cache.get(key, 0) + 1, timeout=60)
            raise
        if self.get_user():
            cache.delete(key)
        return data


class RegistrationForm(UserCreationForm):
    shop_name = forms.CharField(max_length=100, label=_("Shop name"))
    branch_name = forms.CharField(max_length=80, label=_("First branch"), initial=_("Main"))

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["shop_name", "branch_name", "full_name", "username"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["shop_name"].widget.attrs["autofocus"] = True

    @transaction.atomic
    def register(self, *, status=Shop.Status.PENDING, free_trial=False):
        owner = self.save(commit=False)  # Hash the password before taking SQLite's write lock.
        # expires_on is inclusive. The day the trial starts is day one.
        shop = Shop.objects.create(
            name=self.cleaned_data["shop_name"], status=Shop.Status.ACTIVE if free_trial else status,
            is_trial=free_trial,
            expires_on=timezone.localdate() + timedelta(days=TRIAL_DAYS - 1) if free_trial else None,
        )
        branch = Branch.objects.create(shop=shop, name=self.cleaned_data["branch_name"])
        owner.branch = branch
        owner.is_owner = True
        owner.save()
        return owner


def validate_contact_number(value):
    if len(phone_digits(value)) < 7:
        raise forms.ValidationError(_("Enter a phone number, for example 0911 234 567."))


class SubscriptionRequestForm(forms.Form):
    phone = forms.CharField(
        label=_("Shop phone number"), max_length=24, validators=[phone_number, validate_contact_number],
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel", "placeholder": "0911 234 567"}),
    )


class ShopForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if settings.CUSTOMER_MODE:
            self.fields["name"].disabled = True  # The issuer signs the shop name.
        if self.instance.upgrade_requested_at:
            self.fields["phone"].required = True
            self.fields["phone"].validators.append(validate_contact_number)

    class Meta:
        model = Shop
        fields = ["name", "phone"]


class BranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "address", "phone"]

    def clean_name(self):
        name = self.cleaned_data["name"]
        matches = self.instance.shop.branches.filter(name__iexact=name)
        if matches.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(_("Your shop already has a branch with this name."))
        return name


class NewMemberForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["full_name", "username", "branch"]

    def __init__(self, *args, shop, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = shop.branches.all()
        self.fields["username"].widget.attrs.pop("autofocus", None)


class MemberForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "branch"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = self.instance.shop.branches.all()


class ProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name"]


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ["full_name", "phone", "branch", "address", "notes"]
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "off"}),
            "phone": forms.TextInput(attrs={
                "type": "tel", "autocomplete": "off", "placeholder": "0911 234 567",
            }),
            "address": forms.TextInput(attrs={"autocomplete": "off"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if user.is_owner:
            self.fields["branch"].queryset = user.shop.branches.all()
        else:
            # A staff member's branch always comes from their signed-in account.
            del self.fields["branch"]


SIZE_ERROR = _("Enter a number from 0.01 to 999.99 with up to two decimal places.")


def configure_size_fields(form):
    form.fields["garment"].choices = [("", _("Choose a garment")), *Measurement.Garment.choices]
    size_errors = dict.fromkeys(
        ("invalid", "min_value", "max_value", "max_digits", "max_decimal_places", "max_whole_digits"),
        SIZE_ERROR,
    )
    for name in Measurement.SIZE_FIELDS:
        form.fields[name].error_messages.update(size_errors)
        form.fields[name].widget.attrs.update(
            inputmode="decimal", min="0.01", max="999.99", step="0.01"
        )
    form.groups = [
        (_("Body"), [form[name] for name in Measurement.BODY]),
        (_("Arms and sleeves"), [form[name] for name in Measurement.ARMS]),
        (_("Legs and trousers"), [form[name] for name in Measurement.LEGS]),
    ]


class MeasurementForm(forms.ModelForm):
    measured_on = EthiopianDateField(label=_("Measurement date"), widget=EthiopianDateInput(through_today=True))

    class Meta:
        model = Measurement
        fields = ["garment", "measured_on", "unit", "fit", "standard_size", *Measurement.SIZE_FIELDS, "notes"]
        error_messages = {
            "garment": {"invalid_choice": _("Choose a garment from the list.")},
            "unit": {"invalid_choice": _("Choose a unit from the list.")},
            "fit": {"invalid_choice": _("Choose a fit from the list.")},
            "standard_size": {"invalid_choice": _("Choose a size from the list.")},
        }
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, charts=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.charts = charts or {}
        self.fields["fit"].choices = [("", _("Unspecified")), *Measurement.Fit.choices]
        self.fields["standard_size"].choices = [("", _("Manual entry")), *Measurement.StandardSize.choices]
        configure_size_fields(self)
        if self.is_bound:
            pairs = zip_longest(self._values("custom_name"), self._values("custom_value"), fillvalue="")
        else:
            pairs = self.initial.get("custom_sizes", self.instance.custom_sizes).items()
        self.custom_rows = [{"name": str(name).strip(), "value": str(value).strip()} for name, value in pairs]

    def _values(self, key):
        if hasattr(self.data, "getlist"):
            return self.data.getlist(key)
        values = self.data.get(key, [])
        return values if isinstance(values, (tuple, list)) else [values]

    def apply_size(self):
        """Preview a chart without JavaScript. Only an explicit save writes the fitting."""
        chart = self.charts.get(self.data.get("garment"), {}).get(self.data.get("standard_size"))
        if not chart:
            if not self.has_error("standard_size"):
                self.add_error("standard_size", _("Choose a size from the list."))
            return
        values = self.data.copy()
        for name, raw in chart["sizes"].items():
            value = Decimal(raw)
            if chart["unit"] != values.get("unit"):
                factor = Decimal("2.54")
                value = value * factor if chart["unit"] == "in" else value / factor
                value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if not Decimal("0.01") <= value <= Decimal("999.99"):
                self.add_error("standard_size", SIZE_ERROR)
                return
            values[name] = str(value)
        self.data = values

    def clean(self):
        data = super().clean()
        garment = data.get("garment")
        size = data.get("standard_size")
        # Keep historical labels even if an owner has retired the original chart.
        previous = (self.initial.get("garment"), self.initial.get("standard_size"))
        if garment and size and (garment, size) != previous and size not in self.charts.get(garment, {}):
            self.add_error("standard_size", _("This size is unavailable for this garment."))

        number = forms.DecimalField(
            max_digits=5, decimal_places=2, min_value=Decimal("0.01"), max_value=Decimal("999.99")
        )
        custom = {}
        seen = set()
        for row in self.custom_rows:
            name, value = row["name"], row["value"]
            if not name and not value:
                continue
            key = " ".join(name.casefold().split())
            if not name or not value:
                row["error"] = _("Enter both a name and a measurement.")
            elif len(name) > 60 or key in seen:
                row["error"] = _("Use a unique name of up to 60 characters.")
            else:
                try:
                    custom[name] = str(number.clean(value))
                except forms.ValidationError:
                    row["error"] = SIZE_ERROR
            seen.add(key)
        if any("error" in row for row in self.custom_rows):
            self.add_error(None, _("Check the custom measurements below."))
        self.instance.custom_sizes = custom
        return data


def tailor_field(branch_id):
    field = forms.ModelChoiceField(
        label=_("Tailor"), required=False, empty_label=_("Unassigned"),
        queryset=User.objects.filter(branch_id=branch_id, is_active=True, is_superuser=False).order_by(
            "full_name", "username"
        ),
        error_messages={"invalid_choice": _("Choose an active tailor in this branch.")},
    )
    field.label_from_instance = lambda member: (
        f"{member.full_name} ({member.username})" if member.full_name else member.username
    )
    return field


class OrderProgressForm(forms.Form):
    status = forms.ChoiceField(
        label=_("Order status"), error_messages={"invalid_choice": _("Choose an available order status.")},
    )
    note = forms.CharField(
        label=_("Progress note"), max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )
    revision = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, order, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.order = order
        self.user = user
        self.initial.update(status=order.status, revision=order.updated_at.isoformat())
        if user.is_owner:
            self.fields["status"].choices = Order.Status.choices
            self.fields["assigned_to"] = tailor_field(order.customer.branch_id)
            self.initial["assigned_to"] = order.assigned_to_id
        else:
            choices = (order.status, *Order.NEXT_STATUSES.get(order.status, ()))
            self.fields["status"].choices = [(status, Order.Status(status).label) for status in choices]

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["revision"] and data["revision"] != self.initial["revision"]:
            raise forms.ValidationError(_("This order has changed. Reload it before updating progress."))
        if not self.user.is_owner or "assigned_to" not in self.data:
            data["assigned_to"] = self.order.assigned_to
        if data["status"] == self.order.status and data["assigned_to"] == self.order.assigned_to:
            raise forms.ValidationError(_("Select a different status or tailor.") if self.user.is_owner
                                        else _("Select a different status."))
        return data

    def save(self):
        self.order.status = self.cleaned_data["status"]
        self.order.assigned_to = self.cleaned_data["assigned_to"]
        self.order.save(
            actor=self.user, progress_note=self.cleaned_data["note"],
            update_fields=["status", "assigned_to", "updated_at"],
        )


class OrderForm(forms.ModelForm):
    ordered_on = EthiopianDateField(label=_("Order date"), widget=EthiopianDateInput(through_today=True))
    appointment_on = EthiopianDateField(
        label=_("Fitting date"), required=False, widget=EthiopianDateInput(minimum=Order.earliest_appointment),
    )
    delivery_on = EthiopianDateField(label=_("Pickup date"), required=False)
    appointment_time = forms.TimeField(
        label=_("Fitting time"), required=False, input_formats=["%H:%M"],
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        error_messages={"invalid": _("Enter a valid time in HH:MM format.")},
    )

    class Meta:
        model = Order
        fields = [
            "garment", "ordered_on", "measurement", "quantity", "unit_price", "deposit", "fabric",
            "appointment_on", "appointment_time", "delivery_on", "notes",
        ]
        widgets = {
            "quantity": forms.NumberInput(attrs={"min": 1, "max": 999, "inputmode": "numeric"}),
            "unit_price": forms.NumberInput(attrs={
                "min": "0", "max": "99999999.99", "step": "0.01", "inputmode": "decimal",
            }),
            "deposit": forms.NumberInput(attrs={
                "min": "0", "max": "99999999999.99", "step": "0.01", "inputmode": "decimal",
                "placeholder": "0.00", "aria-describedby": "id_deposit_help",
            }),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        error_messages = {
            "garment": {"invalid_choice": _("Choose a garment from the list.")},
            "measurement": {"invalid_choice": _("Choose measurements for the selected garment.")},
            "quantity": dict.fromkeys(
                ("invalid", "min_value", "max_value"), _("Enter a whole number from 1 to 999.")
            ),
            "unit_price": dict.fromkeys(
                ("invalid", "min_value", "max_digits", "max_decimal_places", "max_whole_digits"),
                _("Enter a price from 0 to 99,999,999.99 with up to two decimal places."),
            ),
            "deposit": dict.fromkeys(
                ("invalid", "min_value", "max_digits", "max_decimal_places", "max_whole_digits"),
                _("Enter a nonnegative deposit with up to two decimal places."),
            ),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and user.is_owner and self.instance._state.adding:
            self.fields["assigned_to"] = tailor_field(self.instance.customer.branch_id)
        if self.instance._state.adding:
            self.initial.setdefault("deposit", None)
        self.fields["deposit"].disabled = self.instance.status == Order.Status.CANCELLED
        field = self.fields["measurement"]
        garment = self["garment"].value()
        # The saved copy belongs to the original garment even if someone later
        # edits or archives the customer's source fitting.
        self.saved_sizes = self.instance.measurement_snapshot
        saved_id = self.saved_sizes.get("id")
        records = self.instance.customer.measurements
        self.available_measurements = records.filter(Q(is_archived=False) | Q(pk=saved_id))
        matches = Q(garment=garment) & ~Q(pk=saved_id)
        if saved_id and self.saved_sizes["garment"] == garment:
            matches |= Q(pk=saved_id)
        field.queryset = self.available_measurements.filter(matches) if garment else records.none()
        field.empty_label = _("No measurements")
        field.label_from_instance = self.measurement_label

    def measurement_options(self):
        """Only include option IDs and labels for this customer's accessible fittings."""
        groups = {}
        for record in self.available_measurements.defer("notes"):
            saved = self.saved_sizes.get("id") == str(record.pk)
            garment = self.saved_sizes["garment"] if saved else record.garment
            groups.setdefault(garment, []).append((str(record.pk), self.measurement_label(record)))
        return groups

    def clean_deposit(self):
        if self.add_prefix("deposit") not in self.data:
            return self.instance.deposit
        return self.cleaned_data["deposit"] or Decimal("0")

    def save(self, commit=True):
        if "assigned_to" in self.cleaned_data:
            self.instance.assigned_to = self.cleaned_data["assigned_to"]
        return super().save(commit=commit)

    def measurement_label(self, record):
        saved = self.saved_sizes
        if saved.get("id") == str(record.pk):
            return _("Keep saved sizes") + f" · {format_date(saved['measured_on'])} · {saved['unit']}"
        sizes = ", ".join(f"{label} {value}" for label, value in record.sizes[:2])
        style = " · ".join(filter(None, [record.standard_size, record.get_fit_display()]))
        return " · ".join(filter(None, [str(record), style, f"{sizes} {record.unit}"]))
