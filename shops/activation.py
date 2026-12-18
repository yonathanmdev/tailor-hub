"""First installation and renewal on the computer running the customer edition."""
from datetime import date, datetime

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy
from django.views.decorators.debug import sensitive_post_parameters

from .licensing import LicenseError, MAX_LICENSE_BYTES, device_id
from .limits import EXPIRED, subscription_error, verify_device_file
from .models import Branch, Shop, User


def is_local(request):
    return request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")


def customer_login(sign_in):
    @login_not_required
    def login(request):
        shop = Shop.objects.first()
        if not shop or subscription_error(shop):
            return redirect("license")
        return sign_in(request)
    return login


class LicenseForm(forms.Form):
    license_file = forms.FileField(
        label=gettext_lazy("License file"),
        widget=forms.FileInput(attrs={"accept": ".thlicense"}),
    )

    def clean_license_file(self):
        data = self.cleaned_data["license_file"].read(MAX_LICENSE_BYTES + 1)
        try:
            self.payload = verify_device_file(data)
        except LicenseError as error:
            if error.code == "wrong_device":
                raise ValidationError(_("This license is for another computer."))
            if error.code == "expired":
                raise ValidationError(EXPIRED)
            raise ValidationError(_("Invalid license. Request a new file from your administrator."))
        return data


class SetupForm(LicenseForm, UserCreationForm):
    branch_name = forms.CharField(max_length=80, label=gettext_lazy("First branch"), initial=gettext_lazy("Main"))

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["license_file", "branch_name", "full_name", "username"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Start at the device code even on small screens.
        self.fields["username"].widget.attrs.pop("autofocus", None)


@transaction.atomic
def apply_license(form, setup):
    data = form.payload
    issued = datetime.fromisoformat(data["issued_at"].replace("Z", "+00:00"))
    shop = Shop.objects.select_for_update().first()
    if setup != (shop is None):
        raise ValidationError(_("Setup has changed. Reload this page."))
    if setup:
        shop = Shop(pk=data["shop_id"], status=Shop.Status.ACTIVE)
    elif str(shop.pk) != data["shop_id"]:
        raise ValidationError(_("This license belongs to a different shop."))
    elif shop.license_issued_at and issued <= shop.license_issued_at:
        raise ValidationError(_("Choose a newer license file."))

    shop.name = data["shop_name"]
    shop.plan = data["plan"]
    shop.max_branches = data["max_branches"]
    shop.max_users = data["max_users"]
    shop.expires_on = date.fromisoformat(data["expires_on"]) if data["expires_on"] else None
    shop.offline_license = form.cleaned_data["license_file"]
    shop.license_issued_at = issued
    shop.full_clean()
    shop.save()
    if setup:
        owner = form.save(commit=False)
        owner.branch = Branch.objects.create(shop=shop, name=form.cleaned_data["branch_name"])
        owner.is_owner = True
        owner.save()
    else:
        User.objects.filter(branch__shop=shop).update(session_version=F("session_version") + 1)


@login_not_required
@sensitive_post_parameters()
def activate(request):
    if not settings.CUSTOMER_MODE:
        raise Http404
    if not is_local(request):
        return render(request, "shops/license.html", {"remote": True}, status=403)
    shop = Shop.objects.first()
    error = subscription_error(shop) if shop else None
    # An expired or damaged license must be recoverable without signing in.
    if shop and not error:
        if not request.user.is_authenticated:
            return redirect_to_login(request.path)
        if not request.user.is_owner:
            raise PermissionDenied
    try:
        code = device_id()
    except LicenseError:
        return render(request, "shops/license.html", {"device_error": True}, status=503)
    setup = shop is None
    form_type = SetupForm if setup else LicenseForm
    form = form_type(request.POST, request.FILES) if request.method == "POST" else form_type()
    if form.is_valid():
        try:
            apply_license(form, setup)
        except ValidationError as exc:
            form.add_error(None, exc.messages)
        else:
            return redirect("login")
    return render(request, "shops/license.html", {
        "form": form, "shop": shop, "device": code, "error": error,
    })
