"""Ethiopian civil dates at the UI boundary. Models and signed data stay Gregorian."""
import re
from datetime import date, datetime

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# Meskerem 1, 2016 begins a four-year cycle of 365, 365, 365 and 366 days.
CYCLE_START = date(2023, 9, 12).toordinal()
MONTHS = (
    _("Meskerem"), _("Tikimt"), _("Hidar"), _("Tahsas"), _("Tir"), _("Yekatit"),
    _("Megabit"), _("Miazia"), _("Ginbot"), _("Sene"), _("Hamle"), _("Nehase"), _("Pagume"),
)
WEEKDAYS = (_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun"))


def to_gregorian(year, month, day):
    """Validate an Ethiopian year, month and day before converting to a date."""
    if year < 1 or not 1 <= month <= 13:
        raise ValueError("Invalid Ethiopian year or month")
    limit = (6 if year % 4 == 3 else 5) if month == 13 else 30
    if not 1 <= day <= limit:
        raise ValueError("Invalid Ethiopian day")
    years = year - 2016
    return date.fromordinal(CYCLE_START + years * 365 + years // 4 + (month - 1) * 30 + day - 1)


def to_ethiopian(value):
    """Return (year, month, day) for a Gregorian date, local timestamp or stored ISO date."""
    if isinstance(value, str):
        value = date.fromisoformat(value)
    if isinstance(value, datetime):
        value = timezone.localdate(value) if timezone.is_aware(value) else value.date()
    cycles, elapsed = divmod(value.toordinal() - CYCLE_START, 1461)
    year_index = min(elapsed // 365, 3)
    month, day = divmod(elapsed - year_index * 365, 30)
    return 2016 + cycles * 4 + year_index, month + 1, day + 1


def input_date(value):
    year, month, day = to_ethiopian(value)
    return f"{day:02d}/{month:02d}/{year:04d}"


def format_date(value):
    if not value:
        return ""
    year, month, day = to_ethiopian(value)
    return _("%(month)s %(day)d, %(year)d E.C.") % {"month": MONTHS[month - 1], "day": day, "year": year}


class EthiopianDateInput(forms.TextInput):
    template_name = "shops/widgets/ethiopian_date.html"

    class Media:
        css = {"all": ("shops/calendar.css",)}
        js = ("shops/calendar.js",)

    def __init__(self, *, through_today=False, minimum=None):
        super().__init__(attrs={
            "autocomplete": "off", "placeholder": _("DD/MM/YYYY"),
            "pattern": "[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}",
            "title": _("Ethiopian date in day/month/year order"),
        })
        self.through_today = through_today
        self.minimum = minimum

    def format_value(self, value):
        if isinstance(value, date):
            return input_date(value)
        if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            try:
                return input_date(value)
            except ValueError:
                pass
        return super().format_value(value)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        today = timezone.localdate()
        context.update(
            today=input_date(today), weekday=today.weekday(),
            minimum=input_date(self.minimum()) if self.minimum else None,
            maximum=input_date(today if self.through_today else date.max),
            months="|".join(map(str, MONTHS)), weekdays="|".join(map(str, WEEKDAYS)),
        )
        return context


class EthiopianDateField(forms.DateField):
    widget = EthiopianDateInput
    default_error_messages = {"invalid": _("Enter a valid Ethiopian date in DD/MM/YYYY format.")}

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, date):
            return super().to_python(value)
        raw = str(value).strip()
        try:
            if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", raw):
                day, month, year = map(int, raw.split("/"))
                return to_gregorian(year, month, day)
            # An already-open legacy form can still submit an ISO Gregorian date.
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
                result = date.fromisoformat(raw)
                if to_ethiopian(result)[0] >= 1:
                    return result
        except ValueError:
            pass
        raise forms.ValidationError(self.error_messages["invalid"], code="invalid")
