from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .ethiopian import input_date
from .models import Customer, Order, Shop, User


@override_settings(LANGUAGE_CODE="en")
class OrderPaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        main = shop.branches.create(name="Bole")
        other = shop.branches.create(name="Piazza")
        cls.owner = User.objects.create_user(username="owner", branch=other, is_owner=True)
        cls.staff = User.objects.create_user(username="staff", branch=main)
        cls.other_staff = User.objects.create_user(username="other", branch=other)
        cls.customer = Customer.objects.create(branch=main, full_name="Liya")
        cls.add = reverse("order_add", args=[cls.customer.pk])
        cls.data = {
            "ordered_on": input_date(timezone.localdate()), "garment": "shirt",
            "quantity": "3", "unit_price": "101.15", "deposit": "50.20",
        }

    def setUp(self):
        self.client.force_login(self.owner)

    def create(self, **changes):
        response = self.client.post(self.add, {**self.data, **changes})
        self.order = self.customer.orders.get()
        self.detail = reverse("order_detail", args=[self.order.pk])
        self.edit = reverse("order_edit", args=[self.order.pk])
        self.progress = reverse("order_progress", args=[self.order.pk])
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)

    def advance(self, status):
        response = self.client.post(self.progress, {"status": status})
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, status)

    def test_staff_deposit_and_delivery_owner_reopening(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.add), 'id="id_deposit"')
        self.create(amount_paid="300", balance_due="1", status="delivered")
        self.assertEqual(self.order.status, "pending")
        self.assertEqual(self.order.total, Decimal("303.45"))
        self.assertEqual(self.order.amount_paid, Decimal("50.20"))
        self.assertEqual(self.order.balance_due, Decimal("253.25"))
        page = self.client.get(self.detail)
        for text in ("Deposit", "50.20", "Balance due", "253.25"):
            self.assertContains(page, text)
        self.assertNotContains(page, "Paid in full")

        for status in ("cutting", "sewing", "ready", "delivered"):
            self.advance(status)
        self.assertEqual(self.order.deposit, Decimal("50.20"))
        self.assertEqual(self.order.amount_paid, self.order.total)
        self.assertEqual(self.order.balance_due, 0)
        self.assertContains(self.client.get(self.detail), "Paid in full")
        self.assertEqual(self.client.post(self.edit, self.data).status_code, 403)

        self.client.force_login(self.owner)
        self.advance("ready")
        self.assertEqual(self.order.amount_paid, Decimal("50.20"))
        self.assertEqual(self.order.balance_due, Decimal("253.25"))
        self.advance("delivered")
        self.assertEqual(self.order.balance_due, 0)

    def test_pending_quote_keeps_known_deposit_without_assuming_a_total(self):
        self.create(unit_price="")
        for status in ("pending", "delivered"):
            if status == "delivered":
                self.advance(status)
            self.assertIsNone(self.order.total)
            self.assertIsNone(self.order.balance_due)
            self.assertEqual(self.order.amount_paid, Decimal("50.20"))
            page = self.client.get(self.detail)
            self.assertContains(page, "Price pending")
            self.assertNotContains(page, "Paid in full")
        self.assertRedirects(self.client.post(self.edit, self.data), self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.amount_paid, Decimal("303.45"))
        self.assertEqual(self.order.balance_due, 0)

    def test_deposit_is_cumulative_omission_preserves_it_and_blank_clears_it(self):
        self.create()
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(self.edit, {**self.data, "deposit": "80"}), self.detail)
        data = self.data.copy()
        del data["deposit"]
        self.assertRedirects(self.client.post(self.edit, data), self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.deposit, Decimal("80"))
        self.assertRedirects(self.client.post(self.edit, {**data, "deposit": ""}), self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.deposit, 0)
        self.assertEqual(self.order.balance_due, self.order.total)

    def test_cancelled_orders_keep_deposit_without_counting_payments(self):
        self.create()
        before_cancel = Order.objects.get(pk=self.order.pk)
        self.advance("cancelled")
        self.assertIsNone(self.order.amount_paid)
        self.assertIsNone(self.order.balance_due)
        self.assertNotContains(self.client.get(self.detail), "Balance due")
        self.assertTrue(self.client.get(self.edit).context["form"].fields["deposit"].disabled)
        self.assertRedirects(self.client.post(self.edit, {**self.data, "deposit": "55"}), self.detail)
        self.order.refresh_from_db()
        self.assertEqual(self.order.deposit, Decimal("50.20"))
        before_cancel.deposit = 0
        with self.assertRaises(ValidationError):
            before_cancel.save(update_fields=["deposit"])
        self.advance("pending")
        self.assertEqual(self.order.amount_paid, Decimal("50.20"))

    def test_invalid_deposits_and_price_reductions_are_rejected(self):
        for deposit in ("-1", "303.46", "0.123", "NaN", "100000000000"):
            with self.subTest(deposit=deposit):
                page = self.client.post(self.add, {**self.data, "deposit": deposit})
                self.assertEqual(len(page.context["form"].errors["deposit"]), 1)
        self.assertFalse(Order.objects.exists())
        self.create()
        page = self.client.post(self.edit, {**self.data, "unit_price": "10"})
        self.assertIn("deposit", page.context["form"].errors)
        self.order.refresh_from_db()
        self.assertEqual(self.order.total, Decimal("303.45"))

    def test_model_and_database_validate_exact_cents_including_bulk_writes(self):
        order = self.customer.orders.create(garment="shirt", quantity="3", unit_price="0.29", deposit="0.87")
        self.assertEqual(order.balance_due, 0)
        order.full_clean()
        for changes in ({"deposit": "-0.01"}, {"deposit": "0.88"}, {"quantity": 2}, {"unit_price": "0.28"}):
            with self.subTest(changes=changes):
                order.refresh_from_db()
                for name, value in changes.items():
                    setattr(order, name, value)
                with self.assertRaises(ValidationError):
                    order.save(update_fields=changes.keys())
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Order.objects.filter(pk=order.pk).update(**changes)
        for invalid in ("0.001", "invalid", "Infinity"):
            with self.assertRaises(ValidationError):
                self.customer.orders.create(garment="shirt", deposit=invalid)

    def test_fully_deposited_order_does_not_change_workflow_and_other_branches_stay_blocked(self):
        self.create(quantity="999", unit_price="99999999.99", deposit="99899999990.01")
        self.assertEqual(self.order.balance_due, 0)
        self.assertEqual(self.order.status, "pending")
        self.assertContains(self.client.get(self.detail), "Paid in full")
        self.client.force_login(self.other_staff)
        self.assertEqual(self.client.get(self.detail).status_code, 404)
        self.assertEqual(self.client.post(self.edit, self.data).status_code, 404)
