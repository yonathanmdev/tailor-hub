from datetime import date, datetime, time, timedelta, timezone as tz
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone, translation

from .ethiopian import EthiopianDateField, format_date, input_date, to_ethiopian, to_gregorian
from .models import Branch, Customer, Order, Shop, User


class CalendarTests(SimpleTestCase):
    def test_calendar_boundaries(self):
        field = EthiopianDateField()
        for gregorian, ethiopian in (
            (date(2000, 1, 1), "22/04/1992"),
            (date(2023, 9, 11), "06/13/2015"),
            (date(2023, 9, 12), "01/01/2016"),
            (date(2024, 2, 29), "21/06/2016"),
            (date(2024, 9, 10), "05/13/2016"),
            (date(2024, 9, 11), "01/01/2017"),
            (date(2026, 12, 16), "07/04/2019"),
            (date(2100, 9, 12), "01/01/2093"),
            (date.max, "21/02/9992"),
        ):
            with self.subTest(ethiopian=ethiopian):
                self.assertEqual(input_date(gregorian), ethiopian)
                self.assertEqual(field.clean(ethiopian), gregorian)
                self.assertEqual(field.clean(gregorian.isoformat()), gregorian)
        self.assertEqual(field.clean("1/1/2016"), date(2023, 9, 12))
        self.assertIsNone(EthiopianDateField(required=False).clean(""))

    def test_every_day_across_two_complete_cycles(self):
        for day in range(2922):
            value = date(2019, 9, 12) + timedelta(days=day)
            self.assertEqual(to_gregorian(*to_ethiopian(value)), value)

    def test_impossible_dates_are_rejected_without_rolling_forward(self):
        field = EthiopianDateField()
        for raw in ("", "00/01/2016", "01/00/2016", "31/12/2016", "06/13/2016", "07/13/2015",
                    "01/14/2015", "01/01/0000", "22/02/9992", "12/01/9999", "01/01/16", "bad"):
            with self.subTest(value=raw), self.assertRaises(ValidationError):
                field.clean(raw)

    def test_timestamps_follow_addis_midnight_and_localized_month_names(self):
        instant = datetime(2023, 9, 11, 21, 0, tzinfo=tz.utc)
        self.assertEqual(input_date(instant), "01/01/2016")
        with translation.override("en"):
            self.assertEqual(format_date(instant), "Meskerem 1, 2016 E.C.")
        with translation.override("am"):
            self.assertEqual(format_date(instant), "መስከረም 1 ቀን 2016 ዓ.ም.")
            self.assertIn("ጳጉሜ 6", format_date(instant - timedelta(seconds=1)))


class OrderDateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk", status="active", plan="standard")
        cls.branch = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.staff = User.objects.create_user(username="sara", branch=cls.branch)
        cls.customer = Customer.objects.create(branch=cls.branch, full_name="Sara Taye")
        cls.add = reverse("order_add", args=[cls.customer.pk])
        cls.measure = reverse("measurement_add", args=[cls.customer.pk])
        cls.data = {
            "ordered_on": "05/13/2015", "garment": "shirt", "quantity": 1,
            "appointment_on": "06/13/2015", "appointment_time": "14:30", "delivery_on": "01/01/2016",
        }

    def setUp(self):
        # The fixture spans Pagume 6 and Meskerem 1. It is already the new year in Addis.
        self.enterContext(patch("django.utils.timezone.now", return_value=datetime(2023, 9, 11, 21, tzinfo=tz.utc)))
        self.client.force_login(self.staff)

    def test_ethiopian_forms_gregorian_records_and_immutable_snapshot(self):
        self.client.post(reverse("set_language"), {"language": "en"})
        for url in (self.measure, self.add):
            page = self.client.get(url)
            self.assertContains(page, f'value="{input_date(timezone.localdate())}"')
            self.assertNotContains(page, 'type="date"')
        response = self.client.post(self.measure, {"measured_on": "05/13/2015", "garment": "shirt",
                                                    "unit": "cm", "chest": "93"})
        record = self.customer.measurements.get()
        self.assertEqual(record.measured_on, date(2023, 9, 10))
        self.assertContains(self.client.get(response.url), "Pagume 5, 2015 E.C.")
        self.assertContains(self.client.get(self.measure, {"copy": record.pk}), "Pagume 5, 2015 E.C.")
        response = self.client.post(self.add, {**self.data, "measurement": record.pk})
        order = self.customer.orders.get()
        self.assertEqual(order.ordered_on, date(2023, 9, 10))
        self.assertEqual(order.appointment_on, date(2023, 9, 11))
        self.assertEqual(order.appointment_time, time(14, 30))
        self.assertEqual(order.delivery_on, date(2023, 9, 12))
        self.assertEqual(order.measurement_snapshot["measured_on"], "2023-09-10")
        for url in (response.url, reverse("customer_detail", args=[self.customer.pk]), reverse("order_list")):
            page = self.client.get(url)
            for text in ("Pagume 5, 2015 E.C.", "Pagume 6, 2015 E.C.", "14:30", "Meskerem 1, 2016 E.C."):
                self.assertContains(page, text)
        edit = reverse("order_edit", args=[order.pk])
        form_page = self.client.get(edit)
        for field in ("ordered_on", "appointment_on", "appointment_time", "delivery_on"):
            self.assertContains(form_page, f'value="{self.data[field]}"')
        self.assertContains(form_page, "Keep saved sizes · Pagume 5, 2015 E.C.")
        self.assertNotContains(form_page, "2023-09-10")
        self.client.post(reverse("set_language"), {"language": "am"})
        page = self.client.get(response.url)
        self.assertContains(page, "ጳጉሜ 5 ቀን 2015 ዓ.ም.", count=2)
        self.assertContains(page, "መስከረም 1 ቀን 2016 ዓ.ም.")

    def test_fitting_and_pickup_labels_match_the_saved_dates(self):
        detail = self.client.post(self.add, self.data).url
        for language, fitting, clock, pickup in (
            ("am", "የልብስ ሙከራ ቀን", "የሙከራ ሰዓት", "የቀጠሮ ቀን"),
            ("en", "Fitting date", "Fitting time", "Pickup date"),
        ):
            with self.subTest(language=language), translation.override(language):
                self.client.post(reverse("set_language"), {"language": language})
                form = self.client.get(self.add)
                for field, label in (("appointment_on", fitting), ("appointment_time", clock), ("delivery_on", pickup)):
                    self.assertContains(form, f'<label for="id_{field}">{label} ')
                page = self.client.get(detail)
                for label, value in (
                    (fitting, f"{format_date(date(2023, 9, 11))} · 14:30"),
                    (pickup, format_date(date(2023, 9, 12))),
                ):
                    self.assertContains(
                        page, f'<div class="order-date"><dt>{label}</dt><dd>{value}</dd></div>', html=True,
                    )

    def test_amharic_pickup_can_stand_alone_but_cannot_precede_a_fitting(self):
        data = {**self.data, "delivery_on": self.data["ordered_on"]}
        page = self.client.post(self.add, data, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "የቀጠሮ ቀን ከልብስ ሙከራው ቀን መቅደም አይችልም።")
        data.update(appointment_on="", appointment_time="")
        response = self.client.post(self.add, data, HTTP_ACCEPT_LANGUAGE="am")
        page = self.client.get(response.url, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "<dt>የቀጠሮ ቀን</dt>")
        self.assertNotContains(page, "የልብስ ሙከራ ቀን")

    def test_same_day_rescheduling_and_removing_dates(self):
        self.client.post(self.add, self.data)
        order = self.customer.orders.get()
        edit = reverse("order_edit", args=[order.pk])
        day = input_date(timezone.localdate() + timedelta(days=7))
        for appointment, delivery in ((day, day), (day, ""), ("", day), ("", "")):
            data = {**self.data, "appointment_on": appointment, "delivery_on": delivery, "appointment_time": ""}
            self.assertEqual(self.client.post(edit, data).status_code, 302)
            order.refresh_from_db()
            self.assertIsNone(order.appointment_time)
            self.assertEqual(bool(order.appointment_on), bool(appointment))
            self.assertEqual(bool(order.delivery_on), bool(delivery))

    def test_appointment_picker_and_manual_entry_share_the_30_day_limit(self):
        today = date(2023, 9, 12)
        first = today - timedelta(days=30)
        page = self.client.get(self.add, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, f'data-min="{input_date(first)}"', count=1)
        self.assertContains(page, "እስከ 30 ቀን")
        data = {**self.data, "ordered_on": input_date(first - timedelta(days=5)), "delivery_on": ""}
        too_old = first - timedelta(days=1)
        for raw, language, message in (
            (input_date(too_old), "am", "እስከ 30 ቀን"),
            (too_old.isoformat(), "en", "at most 30 days"),
        ):
            self.client.post(reverse("set_language"), {"language": language})
            page = self.client.post(self.add, {**data, "appointment_on": raw})
            self.assertContains(page, message)
            self.assertIn(message, page.context["form"].errors["appointment_on"][0])
        self.assertFalse(self.customer.orders.exists())
        for day in (first, today - timedelta(days=1), today, today + timedelta(days=365)):
            with self.subTest(day=day):
                response = self.client.post(self.add, {**data, "appointment_on": input_date(day)})
                self.assertEqual(response.status_code, 302)
                self.assertTrue(self.customer.orders.filter(appointment_on=day).exists())

    def test_old_appointment_can_be_kept_but_not_replaced_by_another_old_date(self):
        ordered = date(2023, 7, 1)
        old = date(2023, 8, 1)
        with patch("django.utils.timezone.now", return_value=datetime(2023, 8, 1, 12, tzinfo=tz.utc)):
            order = self.customer.orders.create(ordered_on=ordered, garment="shirt", appointment_on=old)
        page = self.client.get(reverse("schedule"), {"day": input_date(old)})
        self.assertContains(page, order.number)
        self.assertNotContains(page, "data-min=")
        edit = reverse("order_edit", args=[order.pk])
        data = {"ordered_on": input_date(ordered), "appointment_on": input_date(old),
                "quantity": 2, "garment": "shirt", "notes": "Updated"}
        self.assertEqual(self.client.post(edit, data).status_code, 302)
        order.refresh_from_db()
        self.assertEqual((order.appointment_on, order.notes), (old, "Updated"))
        changed = old + timedelta(days=1)
        page = self.client.post(edit, {**data, "appointment_on": input_date(changed)})
        self.assertIn("appointment_on", page.context["form"].errors)
        order.appointment_on = changed
        with self.assertRaises(ValidationError):
            order.save(update_fields=["appointment_on"])
        order.refresh_from_db()
        self.assertEqual(order.appointment_on, old)
        self.assertEqual(self.client.post(edit, {**data, "appointment_on": ""}).status_code, 302)
        order.refresh_from_db()
        self.assertIsNone(order.appointment_on)

    def test_invalid_dates_and_times_leave_order_unchanged(self):
        self.client.post(self.add, self.data)
        order = self.customer.orders.get()
        edit = reverse("order_edit", args=[order.pk])
        future = input_date(timezone.localdate() + timedelta(days=2))
        for field, value in (
            ("appointment_on", "04/13/2015"), ("appointment_on", "06/13/2016"),
            ("appointment_on", ""), ("appointment_time", "25:00"), ("delivery_on", "04/13/2015"),
            ("delivery_on", "05/13/2015"), ("delivery_on", "31/02/2016"), ("ordered_on", future),
        ):
            with self.subTest(field=field, value=value):
                page = self.client.post(edit, {**self.data, field: value}, HTTP_ACCEPT_LANGUAGE="am")
                self.assertRegex(str(page.context["form"].errors[field]), r"[\u1200-\u137f]")
        order.refresh_from_db()
        self.assertEqual(order.appointment_on, date(2023, 9, 11))
        self.assertEqual(order.delivery_on, date(2023, 9, 12))
        page = self.client.post(self.measure, {"measured_on": future, "garment": "shirt", "unit": "cm", "chest": 90})
        self.assertIn("measured_on", page.context["form"].errors)

    def test_date_order_is_checked_even_on_direct_writes(self):
        self.client.post(self.add, self.data)
        order = self.customer.orders.get()
        order.delivery_on = order.ordered_on
        with self.assertRaises(ValidationError):
            order.save(update_fields=["delivery_on"])
        for changes in ({"delivery_on": order.ordered_on}, {"appointment_on": None},
                        {"appointment_on": order.ordered_on - timedelta(days=1)}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Order.objects.filter(pk=order.pk).update(**changes)

    def test_direct_writes_accept_gregorian_dates_and_iso_strings_together(self):
        order = self.customer.orders.create(
            garment="shirt", ordered_on=date(2023, 9, 10),
            appointment_on="2023-09-11", delivery_on="2023-09-12",
        )
        self.assertEqual(order.appointment_on, date(2023, 9, 11))
        self.assertEqual(order.delivery_on, date(2023, 9, 12))
        for invalid in ("2023-09-10", "2023-09-31"):
            order.delivery_on = invalid
            with self.assertRaises(ValidationError) as error:
                order.save(update_fields=["delivery_on"])
            self.assertIn("delivery_on", error.exception.message_dict)

    def test_dashboard_counts_only_visible_active_events_for_today(self):
        today = timezone.localdate()
        other = Branch.objects.create(shop=self.shop, name="Piazza")
        customer = Customer.objects.create(branch=other, full_name="Selam")
        customer.orders.create(garment="shirt", appointment_on=today)
        self.customer.orders.create(garment="shirt", appointment_on=today, delivery_on=today)
        self.customer.orders.create(garment="skirt", delivery_on=today, is_archived=True)
        self.customer.orders.create(garment="dress", delivery_on=today + timedelta(days=1))
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.context["schedule"], {"appointments": 1, "deliveries": 1})
        self.assertContains(page, reverse("schedule"))
        self.assertContains(page, format_date(today))
