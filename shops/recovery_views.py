"""Shop password recovery and proof of ownership for personal contacts."""
import re

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.forms import SetPasswordForm, UsernameField
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _, gettext_lazy, ngettext
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from . import delivery, recovery
from .models import RecoveryCode, User


class ResetRequestForm(forms.Form):
    username = UsernameField(
        label=gettext_lazy("Username"), max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}),
    )
    channel = forms.ChoiceField(label=gettext_lazy("Send code by"))

    def __init__(self, data, channels):
        super().__init__(data)
        labels = {"email": _("Email"), "sms": _("Text message (SMS)")}
        self.fields["channel"].choices = [(name, labels[name]) for name in channels]


class CodeForm(forms.Form):
    code = forms.CharField(
        label=gettext_lazy("6-digit code"), max_length=6,
        widget=forms.PasswordInput(attrs={
            "type": "text", "inputmode": "numeric", "autocomplete": "one-time-code",
            "autofocus": True, "pattern": "[0-9]{6}",
        }),
    )

    def verify(self, request, *, contact=None):
        if not self.is_bound:
            return False
        # Even malformed attempts count. Never echo the submitted code.
        self.full_clean()
        if recovery.verify_code(request, self.cleaned_data.get("code", ""), contact=contact):
            return True
        if not self.errors:
            self.add_error("code", _("Invalid or expired code. Try again or request another code."))
        return False


class ContactForm(forms.Form):
    password = forms.CharField(
        label=gettext_lazy("Current password"), strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, data, user, channel, *, remove):
        super().__init__(data)
        self.user = user
        self.channel = channel
        if remove:
            return
        if channel == "email":
            self.fields["destination"] = forms.EmailField(
                label=_("Personal email"), max_length=254,
                widget=forms.EmailInput(attrs={"autocomplete": "email"}),
            )
        else:
            self.fields["destination"] = forms.CharField(
                label=_("Mobile number"), max_length=24,
                widget=forms.TextInput(attrs={
                    "type": "tel", "autocomplete": "tel", "placeholder": "0911 234 567",
                }),
            )
        self.order_fields(["destination", "password"])

    def clean_destination(self):
        value = self.cleaned_data["destination"]
        if self.channel == "email":
            return User.objects.normalize_email(value)
        number = re.sub(r"[ ()-]", "", value)
        match = re.fullmatch(r"(?:0|\+?251)([79][0-9]{8})", number)
        if not match:
            raise forms.ValidationError(_("Enter an Ethiopian mobile number, for example 0911 234 567."))
        return "+251" + match[1]

    def clean_password(self):
        key = f"recovery-password:{self.user.pk}"
        try:
            attempts = 1 if cache.add(key, 1, timeout=60) else cache.incr(key)
        except ValueError:  # The entry expired between the two cache operations.
            attempts = 1
        if attempts > 5:
            raise forms.ValidationError(_("Too many attempts. Please wait a minute and try again."))
        if not check_password(self.cleaned_data["password"], self.user.password):
            raise forms.ValidationError(_("Incorrect password."))
        cache.delete(key)
        return self.cleaned_data["password"]


def form_data(request):
    return request.POST if request.method == "POST" else None


def retry_message(wait):
    minutes, seconds = divmod(wait, 60)
    parts = []
    if minutes:
        parts.append(ngettext("%d minute", "%d minutes", minutes) % minutes)
    if seconds:
        parts.append(ngettext("%d second", "%d seconds", seconds) % seconds)
    return _("Try again in %(duration)s.") % {"duration": " ".join(parts)}


def reset_page(request, step, form):
    return render(request, "shops/password_reset.html", {
        "step": step, "form": form, "channels": delivery.available_channels(),
    })


@login_not_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def password_reset(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = ResetRequestForm(form_data(request), delivery.available_channels())
    if form.is_valid():
        recovery.request_reset(request, **form.cleaned_data)
        return redirect("password_reset_code")
    return reset_page(request, "request", form)


@login_not_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def password_reset_code(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if "reset_request" not in request.session:
        return redirect("password_reset")
    form = CodeForm(form_data(request))
    if form.verify(request):
        return redirect("password_reset_confirm")
    return reset_page(request, "code", form)


@login_not_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def password_reset_confirm(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    user = recovery.authorized_user(request)
    if user:
        form = SetPasswordForm(user, form_data(request))
        if not form.is_valid():
            return reset_page(request, "password", form)

        # Hash outside the SQLite write lock, then check the grant again before saving.
        updated = form.save(commit=False)
        with transaction.atomic():
            current = recovery.authorized_user(request, lock=True)
            if current and current.pk == updated.pk:
                updated.save(update_fields=["password"])
                RecoveryCode.objects.filter(user=current).update(digest="")
                request.session.flush()
                messages.success(request, _("Password changed. Sign in with your new password."))
                return redirect("login")
    request.session.pop("reset_grant", None)
    messages.error(request, _("Request a new code to reset your password."))
    return redirect("password_reset")


@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
@sensitive_variables("code", "contact")
def recovery_contact(request, channel, remove=False):
    if not request.user.branch_id:
        raise PermissionDenied
    if channel not in recovery.CONTACT_FIELDS:
        raise Http404
    saved = getattr(request.user, recovery.CONTACT_FIELDS[channel])
    if (remove and not saved) or (not remove and channel not in delivery.available_channels()):
        raise Http404
    form = ContactForm(form_data(request), request.user, channel, remove=remove)
    retry_seconds = 0
    if remove:
        title = _("Remove email") if channel == "email" else _("Remove phone")
        subtitle = _("You will no longer receive reset codes at %(contact)s.") % {"contact": saved}
        if form.is_valid():
            with transaction.atomic():
                current = User.objects.select_for_update().filter(
                    pk=request.user.pk, password=request.user.password,
                    session_version=request.user.session_version, **{recovery.CONTACT_FIELDS[channel]: saved},
                ).first()
                if not recovery.eligible(current):
                    raise PermissionDenied
                recovery.save_contact(current, channel, "")
                messages.success(request, _("Recovery contact removed."))
                return redirect("profile")
    else:
        title = _("Verify email") if channel == "email" else _("Verify phone")
        subtitle = _("Use a private address or number that only you can access.")
        if channel == "email":
            subtitle = _("Enter your personal email and your current Tailor Hub password. Keep your email password private.")
        if form.is_valid():
            record, contact, code = recovery.issue_code(
                request, request.user.username, channel, contact=form.cleaned_data["destination"],
            )
            if code:
                try:
                    if recovery.send_reserved_code(channel, contact, code, record.pk, verifying=True):
                        request.session["verify_request"] = str(record.pk)
                        request.session["verify_contact"] = contact
                        return redirect("recovery_verify")
                except delivery.VerificationEmailError as error:
                    form.add_error(None, str(error))
                else:
                    form.add_error(None, _("We could not send the code. Check the contact or ask your administrator."))
            retry_seconds = recovery.verification_wait(record, request.user, contact)
            if retry_seconds:
                form.add_error(None, retry_message(retry_seconds))
            elif not code:
                form.add_error(None, _("Please reload the page and try again."))
    return render(request, "shops/edit.html", {
        "title": title, "form": form, "cancel": "profile", "subtitle": subtitle,
        "submit": title if remove else _("Send code"), "retry_seconds": retry_seconds,
    })


@require_http_methods(["GET", "POST"])
@sensitive_post_parameters()
def recovery_verify(request):
    if not request.user.branch_id:
        raise PermissionDenied
    contact = request.session.get("verify_contact")
    if not contact:
        return redirect("profile")
    form = CodeForm(form_data(request))
    if form.verify(request, contact=contact):
        request.session.pop("verify_contact")
        messages.success(request, _("Recovery contact verified."))
        return redirect("profile")
    return render(request, "shops/edit.html", {
        "form": form, "title": _("Enter your code"), "cancel": "profile", "submit": _("Verify code"),
        "subtitle": _("Enter the code sent to %(contact)s within 10 minutes. You have 5 attempts.") % {
            "contact": contact,
        },
    })
