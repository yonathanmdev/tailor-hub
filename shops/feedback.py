"""A shop user can manage their own feedback, including permission to quote it."""
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from .models import Feedback


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ("message", "allow_public", "display_name")
        widgets = {
            "message": forms.Textarea(attrs={"rows": 5}),
            "display_name": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        am = translation.get_language() == "am"
        self.fields["message"].label = "አስተያየትዎ" if am else "Your feedback"
        self.fields["display_name"].label = "ለሕዝብ የሚታይ ስም" if am else "Public display name"


@sensitive_post_parameters()
@require_http_methods(["GET", "HEAD", "POST"])
def feedback(request):
    if settings.CUSTOMER_MODE:
        raise Http404
    if not request.user.branch_id or request.user.is_superuser:
        raise PermissionDenied

    am = translation.get_language() == "am"
    own = Feedback.objects.filter(author=request.user)
    data = None
    if request.method == "POST":
        if request.POST.get("action") == "delete":
            if request.POST.get("confirm") != "1":
                return HttpResponseBadRequest(_("Confirm deletion"))
            own.delete()
            messages.success(request, "አስተያየትዎ ተሰርዟል።" if am else "Feedback deleted.")
            return redirect("feedback")

        data = request.POST.copy()
        # Only an explicit opt-in may send a display name for review.
        if data.get("allow_public") not in ("on", "1", "true"):
            data["allow_public"] = ""
            data["display_name"] = ""

    entry = own.first()
    form = FeedbackForm(data, instance=entry)
    if form.is_valid():
        if form.has_changed():
            Feedback.objects.update_or_create(author=request.user, defaults=form.cleaned_data)
        messages.success(request, "አስተያየትዎ ተቀምጧል። እናመሰግናለን!" if am else "Feedback saved. Thank you!")
        return redirect("feedback")
    return render(request, "shops/feedback.html", {"form": form, "entry": entry, "am": am})
