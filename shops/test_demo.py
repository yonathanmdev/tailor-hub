from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .demo import IDLE_SECONDS, ORDER_LIMIT, ORDERS, QUESTION_LIMIT
from .models import Customer, Order, Shop, User


class DemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("demo")
        shop = Shop.objects.create(name="Private shop", status="active")
        branch = shop.branches.create(name="Private branch")
        cls.owner = User.objects.create_user(username="owner", branch=branch, is_owner=True)
        person = Customer.objects.create(branch=branch, full_name="Real customer")
        person.orders.create(garment="shirt", unit_price="98765.43", deposit="98765.43")

    def add_order(self, **updates):
        data = {"action": "order", "customer": "hana", "quantity": "3", "garment": "shirt",
                "unit_price": "19.95", "deposit": "5.21"}
        return self.client.post(self.url, {**data, **updates}, follow=True)

    def ask(self, question):
        return self.client.post(self.url, {"action": "ask", "question": question})

    def test_public_demo_keeps_real_data_private_and_does_not_create_accounts(self):
        with self.assertNumQueries(0):
            page = self.client.get(self.url)
            self.assertContains(page, "ሰላም በቀለ")
            self.assertContains(page, reverse("trial"))
            self.assertContains(page, reverse("login"))
            self.assertIn("no-store", page["Cache-Control"])
            self.assertTrue(page.cookies[ORDERS]["httponly"])
            self.assertEqual(page.cookies[ORDERS]["path"], self.url)
            self.assertNotContains(page, "Real customer")
            self.assertNotContains(page, "Private shop")
            self.add_order()
            self.assertEqual(self.ask("ዛሬ ስንት ሰራው").context["answer"]["value"], Decimal("2105.21"))
        self.assertEqual((Shop.objects.count(), User.objects.count(), Order.objects.count()), (1, 1, 1))
        self.assertRedirects(self.client.get(reverse("dashboard")), "/login/?next=/dashboard/",
                             fetch_redirect_response=False)
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(self.url), reverse("dashboard"), fetch_redirect_response=False)
        with self.settings(CUSTOMER_MODE=True):
            self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_deposit_today_ready_pickup_and_previous_day_do_not_double_count(self):
        page = self.add_order()
        created, earlier = page.context["orders"][:2]
        self.assertEqual(created["due"], Decimal("54.64"))
        self.assertEqual(page.context["receipts"]["paid"], Decimal("2105.21"))
        for action, row, expected in [
            ("pickup", created, "2105.21"),  # Still sewing.
            ("ready", created, "2105.21"),
            ("pickup", created, "2159.85"),
            ("pickup", created, "2159.85"),  # Already settled.
            ("pickup", earlier, "4159.85"),
        ]:
            with self.subTest(action=action, order=row["id"]):
                page = self.client.post(self.url, {"action": action, "order": row["id"]}, follow=True)
                self.assertEqual(page.context["receipts"]["paid"], Decimal(expected))
        self.assertEqual(self.ask("Payments yesterday").context["answer"]["value"], 1800)
        self.assertEqual(self.ask("zare sint seraw").context["answer"]["value"], Decimal("4159.85"))
        self.assertEqual(self.ask("Who owes me?").context["answer"]["figures"]["debtors"], {"ዳዊት ግርማ": 1200})

    def test_visitors_have_independent_samples_and_automatic_idle_reset(self):
        client = Client()
        order = self.add_order().context["orders"][0]
        other = client.post(self.url, {"action": "ready", "order": order["id"]}, follow=True)
        self.assertEqual(other.context["totals"]["count"], 3)
        self.assertEqual(self.client.get(self.url).context["totals"]["count"], 4)
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + IDLE_SECONDS + 2):
            self.assertEqual(self.client.get(self.url).context["totals"]["count"], 3)
        self.add_order()
        self.client.cookies[ORDERS] = "bad-signature"
        self.assertEqual(self.client.get(self.url).context["totals"]["count"], 3)

    def test_local_daily_quota_survives_reset_and_language_change(self):
        self.add_order()
        self.client.post(reverse("set_language"), {"language": "en"})
        with patch("shops.finance_llm.predict") as model:
            for prompt in self.client.get(self.url).context["prompts"]:
                result = self.client.post(self.url, {"action": "ask", "prompt": prompt})
                self.assertIn("answer", result.context)
            self.assertIn("error", self.ask("How much profit?").context)
            self.assertEqual(self.ask("Orders today").context["remaining"], 0)
            self.assertEqual(QUESTION_LIMIT, 5)
            page = self.client.post(self.url, {"action": "reset"}, follow=True)
            self.assertEqual(page.context["totals"]["count"], 3)
            self.assertEqual(page.context["remaining"], 0)
            self.assertNotIn("answer", self.ask("Payments today").context)
            self.assertEqual(Client().get(self.url).context["remaining"], QUESTION_LIMIT)
            tomorrow = timezone.localdate() + timedelta(days=1)
            with patch("django.utils.timezone.localdate", return_value=tomorrow):
                self.assertEqual(self.ask("Payments today").context["remaining"], QUESTION_LIMIT - 1)
            model.assert_not_called()

    @override_settings(LANGUAGE_CODE="en")
    def test_csrf_invalid_inputs_and_bounded_order_list(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.url, {"action": "reset"}).status_code, 403)
        for data in ({"customer": "stranger"}, {"garment": "cloth"}, {"quantity": -1},
                     {"deposit": "100.00"}, {"unit_price": "nan"}, {"deposit": "1.111"}):
            with self.subTest(payload=data):
                page = self.add_order(**data)
                self.assertTrue(page.context["form"].errors)
                self.assertEqual(page.context["totals"]["count"], 3)
        for _ in range(ORDER_LIMIT):
            page = self.add_order()
        self.assertEqual(page.context["totals"]["count"], ORDER_LIMIT)
        self.assertTrue(page.context["full"])
        self.assertLess(len(page.cookies[ORDERS].OutputString()), 4096)
