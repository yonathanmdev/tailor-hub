from contextlib import nullcontext
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_POST

from .forms import configure_size_fields
from .models import Measurement, SizeChart
from .views import owner_required


class SizeChartForm(forms.ModelForm):
    duplicate = _("This size already exists for the selected garment.")

    class Meta:
        model = SizeChart
        fields = ["garment", "size", "unit"]
        error_messages = {
            "garment": {"invalid_choice": _("Choose a garment from the list.")},
            "size": {"invalid_choice": _("Choose a size from the list.")},
            "unit": {"invalid_choice": _("Choose a unit from the list.")},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in Measurement.SIZE_FIELDS:
            # The measurement field's digit limits already cap values at 999.99.
            self.fields[name] = Measurement._meta.get_field(name).formfield(
                initial=self.instance.sizes.get(name), min_value=Decimal("0.01"),
            )
        configure_size_fields(self)

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        sizes = {
            name: str(data[name]) for name in Measurement.SIZE_FIELDS if data[name] is not None
        }
        if not sizes:
            raise forms.ValidationError(_("Enter at least one measurement."))
        self.instance.sizes = sizes
        siblings = self.instance.shop.size_charts.exclude(pk=self.instance.pk)
        if siblings.filter(garment=data["garment"], size=data["size"]).exists():
            self.add_error("size", self.duplicate)
        return data


@owner_required
def size_charts(request):
    charts = sorted(request.user.shop.size_charts.all(), key=lambda chart: (
        Measurement.Garment.values.index(chart.garment),
        Measurement.StandardSize.values.index(chart.size),
    ))
    for chart in charts:
        chart.preview = [
            (Measurement._meta.get_field(name).verbose_name, chart.sizes[name])
            for name in Measurement.SIZE_FIELDS if name in chart.sizes
        ][:2]
    return render(request, "shops/size_charts.html", {"charts": charts})


@owner_required
def size_chart_form(request, pk=None):
    shop = request.user.shop
    posting = request.method == "POST"
    with transaction.atomic() if posting else nullcontext():
        charts = shop.size_charts.select_for_update() if posting else shop.size_charts
        chart = get_object_or_404(charts, pk=pk) if pk else SizeChart(shop=shop)
        saved_label = f"{chart.get_garment_display()} · {chart.size}" if pk else ""
        form = SizeChartForm(request.POST if posting else None, instance=chart)
        if form.is_valid():
            try:
                form.save()
            except IntegrityError:  # Another owner may have just added the same size.
                form.add_error("size", form.duplicate)
            else:
                messages.success(request, _("Size saved."))
                return redirect("size_charts")
    return render(request, "shops/size_chart_form.html", {
        "form": form, "chart_id": pk, "saved_label": saved_label,
        "garment_fields": Measurement.GARMENT_FIELDS,
        "title": _("Edit size") if pk else _("Add size"),
    })


@owner_required
@require_POST
def size_chart_delete(request, pk):
    chart = get_object_or_404(request.user.shop.size_charts, pk=pk)
    if request.POST.get("confirm") != "1":
        return HttpResponseBadRequest(_("Confirm deletion"))
    chart.delete()
    messages.success(request, _("Size deleted."))
    return redirect("size_charts")
