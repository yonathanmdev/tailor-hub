from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .licensing import LicenseError
from .models import Branch, Customer, Order, Shop, User


class FinanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("finance")
        cls.dashboard = reverse("dashboard")
        cls.shop = Shop.objects.create(name="Silk Studio", status="active", plan="standard")
        main = Branch.objects.create(shop=cls.shop, name="Bole")
        second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(username="hana", branch=main, full_name="Hana", is_owner=True)
        cls.staff = User.objects.create_user(username="abel", branch=second, full_name="Abel")
        cls.customer = Customer.objects.create(branch=main, full_name="Liya")
        cls.second = Customer.objects.create(branch=second, full_name="Selam")
        outside = Shop.objects.create(name="Cotton House", status="active")
        foreign = Branch.objects.create(shop=outside, name="West")
        cls.foreign = Customer.objects.create(branch=foreign, full_name="Outside customer")

    def setUp(self):
        self.client.force_login(self.owner)

    def order(self, price=None, deposit="0", *, customer=None, **fields):
        return Order.objects.create(
            customer=customer or self.customer, garment="shirt", deposit=Decimal(deposit),
            unit_price=Decimal(price) if price is not None else None, **fields,
        )

    def report(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response.context

    def test_overview_and_report_count_deposits_once_and_preserve_archived_business(self):
        open_order = self.order("19.95", "9.83", quantity=3)
        delivered = self.order("31.40", "7.10", quantity=2, status="delivered", is_archived=True)
        awaiting_price = self.order(None, "3.16", customer=self.second)
        delivered_unpriced = self.order(None, "4.27", customer=self.second, status="delivered")
        self.second.is_archived = True
        self.second.save(update_fields=["is_archived"])
        free = self.order("0.00")
        self.order("130.00", status="cancelled")
        outside = self.order("567.00", "113.00", customer=self.foreign)

        overview = self.client.get(self.dashboard)
        report = self.client.get(self.url)
        self.assertContains(overview, self.url)
        self.assertNotContains(report, outside.number)
        self.assertNotContains(report, self.foreign.full_name)
        self.assertContains(report, reverse("order_detail", args=[delivered.pk]))
        self.assertContains(report, "Paid in full")
        self.assertCountEqual(report.context["page"], [open_order, delivered, awaiting_price, delivered_unpriced, free])
        for response in (overview, report):
            for text in ("Total order value", "122.65", "80.06", "50.02", "Price pending"):
                self.assertContains(response, text)
            summary = response.context["finance"]
            self.assertEqual(summary["count"], 5)
            self.assertEqual(summary["unpriced"], 2)
            for key, amount in (
                ("total", "122.65"), ("paid", "80.06"), ("balance", "50.02"),
                ("delivered", "62.80"), ("deposits", "24.36"),
            ):
                with self.subTest(url=response.request["PATH_INFO"], key=key):
                    self.assertIsInstance(summary[key], Decimal)
                    self.assertEqual(summary[key], Decimal(amount))

    def test_delivery_reopening_and_cancellation_follow_the_current_status(self):
        order = self.order("15.12", "5.00", quantity=2, status="ready")
        progress = reverse("order_progress", args=[order.pk])
        for stage, paid, balance, deposits in (
            ("delivered", "30.24", "0", "5"),
            ("ready", "5", "25.24", "5"),
            ("cancelled", "0", "0", "0"),
            ("pending", "5", "25.24", "5"),
        ):
            with self.subTest(stage=stage):
                self.assertEqual(self.client.post(progress, {"status": stage}).status_code, 302)
                totals = self.report()["finance"]
                self.assertEqual(totals["count"], int(stage != "cancelled"))
                self.assertEqual(totals["paid"], Decimal(paid))
                self.assertEqual(totals["balance"], Decimal(balance))
                self.assertEqual(totals["deposits"], Decimal(deposits))
                self.assertEqual(totals["delivered"], Decimal("30.24") if stage == "delivered" else 0)
                self.assertEqual(totals["total"], Decimal("30.24") if stage != "cancelled" else 0)

    def test_state_filters_distinguish_unpriced_from_due_and_fully_prepaid(self):
        due = self.order("0.07", "0.20", quantity=3, status="cutting")
        prepaid = self.order("0.07", "0.21", quantity=3)
        free = self.order("0")
        delivered = self.order("54", "2", status="delivered")
        unknown = self.order(None, "23", status="ready")
        handed_over = self.order(None, "7", status="delivered")
        self.order(status="cancelled")
        for state, orders in (
            ("open", [due, prepaid, free, unknown]),
            ("delivered", [delivered, handed_over]),
            ("pending", [unknown, handed_over]),
            ("due", [due]),
        ):
            with self.subTest(state=state):
                result = self.report(state=state)
                self.assertCountEqual(result["page"], orders)
                self.assertEqual(result["finance"]["count"], len(orders))
        self.assertEqual(self.report(state="due")["finance"]["balance"], Decimal("0.01"))
        pending = self.report(state="pending")["finance"]
        self.assertEqual((pending["paid"], pending["total"], pending["balance"]), (30, 0, 0))

    def test_period_uses_addis_ababa_order_date_and_ethiopian_month_boundaries(self):
        # 00:30 local time on Pagume 6, 2015. Delivery today does not change an older order's period.
        instant = datetime(2023, 9, 10, 21, 30, tzinfo=UTC)
        previous = self.order("100", ordered_on=date(2023, 9, 5), status="delivered", delivered_at=instant)
        first = self.order("20", ordered_on=date(2023, 9, 6))
        today = self.order("3", ordered_on=date(2023, 9, 11))
        with patch("django.utils.timezone.now", return_value=instant) as clock:
            self.assertEqual(list(self.report(period="today")["page"]), [today])
            month = self.report(period="month")
            self.assertCountEqual(month["page"], [first, today])
            self.assertEqual(month["finance"]["total"], 23)
            self.assertCountEqual(self.report(period="all")["page"], [previous, first, today])
            clock.return_value = instant + timedelta(days=1)
            new_year = self.order("7", ordered_on=date(2023, 9, 12))
            self.assertEqual(list(self.report(period="month")["page"]), [new_year])

    def test_branch_and_period_and_state_filter_the_whole_report_before_pagination(self):
        today = timezone.localdate()
        rows = [self.order("12.34", "0.01", customer=self.second, ordered_on=today) for _ in range(21)]
        self.order("41", customer=self.second, ordered_on=today - timedelta(days=1))
        self.order("95", customer=self.second, ordered_on=today, status="delivered")
        self.order("80", ordered_on=today)
        params = {"branch": self.second.branch_id, "period": "today", "state": "due"}
        first, last = self.report(**params), self.report(**params, page=2)
        self.assertEqual((len(first["page"]), len(last["page"])), (20, 1))
        self.assertCountEqual([*first["page"], *last["page"]], rows)
        for result in (first, last):
            totals = result["finance"]
            self.assertEqual(totals["count"], 21)
            self.assertEqual(totals["total"], Decimal("259.14"))
            self.assertEqual(totals["balance"], Decimal("258.93"))
            self.assertEqual(totals["paid"], Decimal("0.21"))

    def test_invalid_filters_and_foreign_branch_are_rejected(self):
        for params in ({"branch": self.foreign.branch_id}, {"branch": "bad"}, {"period": "week"}, {"state": "bad"}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 404)

    def test_staff_cannot_see_the_shop_summary(self):
        self.assertIn(reverse("login"), Client().get(self.url).url)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        overview = self.client.get(self.dashboard)
        self.assertNotContains(overview, self.url)
        self.assertNotContains(overview, "Total order value")
        self.assertIsNone(overview.context.get("finance"))

    def test_summary_is_translated_on_both_pages(self):
        for url in (self.dashboard, self.url):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="am")
            self.assertContains(response, "ጠቅላላ ዋጋ")
            self.assertNotContains(response, "Total order value")

    def test_report_requires_current_subscription_and_valid_offline_license(self):
        with self.settings(CUSTOMER_MODE=True), patch(
            "shops.limits.verify_device_file", side_effect=LicenseError("wrong_device"),
        ):
            self.assertIn(reverse("login"), self.client.get(self.url).url)
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        self.assertIn(reverse("login"), self.client.get(self.url).url)
