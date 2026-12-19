from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AssistantPolicy, Customer, Order, Shop, User


@override_settings(FINANCE_AI_DIR=None)
@override_settings(LANGUAGE_CODE="en")
class ShopAssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("assistant")
        cls.shop = Shop.objects.create(name="Hill", status="active", plan="standard")
        cls.main = cls.shop.branches.create(name="Bole")
        cls.second = cls.shop.branches.create(name="Piazza")
        cls.other = Shop.objects.create(name="Outside", status="active").branches.create(name="West")
        cls.owner = User.objects.create_user(username="owner", branch=cls.main, is_owner=True)
        cls.staff = User.objects.create_user(username="staff", branch=cls.second)
        for branch, name, amount in [(cls.main,"Hana","100"),(cls.second,"Liya","20"),(cls.other,"Outside","9876")]:
            person = Customer.objects.create(branch=branch, full_name=name)
            person.orders.create(garment="shirt", unit_price=amount, deposit=amount,
                                 ordered_on=timezone.localdate(), delivery_on=timezone.localdate())

    def setUp(self):
        self.client.force_login(self.owner)

    def ask(self, text, **fields):
        return self.client.post(self.url, {"question": text, **fields}, HTTP_X_ASSISTANT="reply")

    @override_settings(HOSTED_QWEN=True)
    def test_hosted_model_status_and_instant_reports(self):
        with patch("shops.finance_llm.installed", return_value=True), patch("shops.finance_llm.predict") as model:
            for url in (self.url, reverse("finance_assistant")):
                page = self.client.get(url)
                self.assertContains(page, "Qwen 3.5")
                self.assertNotContains(page, "Works offline")
                page = self.client.post(url, {"question": "ዛሬ ስንት ብር ሠራሁ?"})
                self.assertContains(page, "120.00")
            model.assert_not_called()

    def test_amharic_payment_label_in_both_assistants(self):
        self.client.post(reverse("set_language"), {"language": "am"})
        for question in ("ዛሬ ስንት ብር ሠራሁ?", "zare sint birr serahu", "ዛሬ የተከፈለ ገንዘብ"):
            for url in (self.url, reverse("finance_assistant")):
                with self.subTest(question=question, url=url):
                    page = self.client.post(url, {"question": question, "branch": self.main.pk})
                    self.assertContains(page, "ዛሬ የተከፈለ ገንዘብ")
                    self.assertContains(page, "100.00")
                    self.assertNotContains(page, "የገባ ገንዘብ")
        self.assertNotContains(self.ask("Yesterday?", previous="paid"), "ዛሬ የተከፈለ")

    def test_summary_and_finance_followup(self):
        page = self.client.get(self.url)
        self.assertContains(page, "120.00")
        self.assertNotContains(page, "9,876")
        self.assertFalse(AssistantPolicy.objects.exists())
        today = self.ask("ዛሬ ስንት ብር ሰራሁ?", branch=self.main.pk)
        self.assertEqual(today.context["report"]["value"], Decimal("100"))
        self.assertEqual(today["X-Assistant"], "reply")
        self.assertEqual(self.ask("Yesterday?", previous="paid").context["report"]["value"], 0)
        self.assertContains(self.ask("Payments today", branch=self.second.pk), "20.00")
        self.assertEqual(self.ask("Payments today", branch=self.other.pk).status_code, 404)
        self.assertContains(self.ask("How much profit?"), "does not track expenses")

    def test_order_matrix_and_links(self):
        customer = Customer.objects.get(branch=self.main)
        customer.orders.create(garment="shirt", status="sewing", quantity=4)
        customer.orders.create(garment="shirt", status="cancelled")
        customer.orders.create(garment="shirt", status="delivered")
        customer.orders.create(garment="shirt", is_archived=True)
        hidden = Customer.objects.create(branch=self.main, full_name="Archived", is_archived=True)
        hidden.orders.create(garment="shirt")
        with patch("shops.finance_llm.predict") as model:
            for question in ("Orders by status & branch", "ትዕዛዞች በሁኔታና በቅርንጫፍ",
                             "sint tzaz endale be hunietawoch be branch", "ስንት ትዕዛዞች አሉ?"):
                page = self.ask(question)
                self.assertEqual(page.context["breakdown"]["total"], 5)
            model.assert_not_called()
        self.assertNotContains(page, "West")
        self.assertEqual([(g["name"], g["total"]) for g in page.context["by_branch"]],
                         [("Bole", 4), ("Piazza", 1)])
        cells = page.context["breakdown"]["cells"]
        self.assertEqual([cell["n"] for cell in cells], [2, 0, 1, 0, 0, 0, 1, 1])
        for cell in page.context["by_branch"][0]["cells"]:
            if cell["url"]:
                result = self.client.get(cell["url"])
                self.assertEqual(result.context["page"].paginator.count, cell["n"])

    def test_staff_breakdown_and_owner_filters(self):
        self.assertEqual(self.ask("How many pending orders in Bole?").context["breakdown"]["total"], 1)
        self.assertEqual(self.ask("Yesterday orders by status").context["breakdown"]["total"], 0)
        self.assertEqual(self.ask("How many sewing orders?").context["breakdown"]["total"], 0)
        self.assertEqual(self.ask("Orders by branch", branch=self.other.pk).status_code, 404)
        self.client.force_login(self.staff)
        result = self.ask("Orders by branch")
        self.assertEqual(result.context["breakdown"]["total"], 1)
        self.assertFalse(result.context["by_branch"])
        self.assertNotContains(result, "Bole")
        self.assertEqual(self.ask("Orders by branch", branch=self.main.pk).status_code, 404)

    def test_staff_scope_and_permissions(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.url), "Liya")
        self.assertNotContains(self.client.get(self.url), "Hana")
        self.assertNotContains(self.ask("Find Hana"), "customer_detail")
        self.assertEqual(self.ask("Find Hana").context["count"], 0)
        self.assertEqual(self.ask("Find Liya").context["count"], 1)
        self.assertEqual(self.ask("Open orders", branch=self.main.pk).status_code, 404)
        with patch("shops.assistant.answer_question") as report:
            self.assertContains(self.ask("Payments today"), "Only a shop owner")
            self.assertContains(self.ask("Yesterday", previous="paid"), "Only a shop owner")
            report.assert_not_called()
        for branch in [self.main, self.other]:
            number = Order.objects.get(customer__branch=branch).number
            self.assertEqual(self.ask(number).context["count"], 0)

    def test_amharic_customer_search_uses_name_first_in_both_scripts(self):
        self.client.post(reverse("set_language"), {"language": "am"})
        page = self.client.get(self.url)
        self.assertContains(page, "«ሰላምን ፈልግልኝ»")
        self.assertNotContains(page, "«ፈልግ ሰላም»")
        with patch("shops.finance_llm.predict") as model:
            for branch, name, questions in (
                (self.main, "ሰላም በቀለ", ("ሰላም ፈልግ", "ሰላምን ፈልግ", "ሰላምን ፈልግልኝ")),
                (self.second, "Selam Bekele", ("selam felg", "selamn felg", "selamn felglign")),
            ):
                person = Customer.objects.create(branch=branch, full_name=name)
                for question in questions:
                    with self.subTest(question=question):
                        reply = self.ask(question, branch=branch.pk)
                        self.assertEqual(reply.context["people"], [person])
                        self.assertContains(reply, reverse("customer_detail", args=[person.pk]))
            model.assert_not_called()

    def test_amharic_lookup_preserves_names_ending_in_n(self):
        for name, similar, question in (
            ("ሔለን", "ሔለና", "ሔለን ፈልግልኝ።"),
            ("Helen", "Hele", "Helen felg?"),
        ):
            with self.subTest(name=name):
                person = Customer.objects.create(branch=self.main, full_name=name)
                Customer.objects.create(branch=self.main, full_name=similar)
                self.assertEqual(self.ask(question).context["people"], [person])

    def test_amharic_customer_search_respects_branch_shop_and_archives(self):
        person = Customer.objects.create(branch=self.second, full_name="ሰላም ተስፋዬ")
        Customer.objects.create(branch=self.second, full_name="ሰላም ሀይሉ", is_archived=True)
        Customer.objects.create(branch=self.main, full_name="ሰላም አበበ")
        Customer.objects.create(branch=self.other, full_name="ሰላም አለሙ")
        self.assertEqual(self.ask("ሰላምን ፈልግልኝ").context["count"], 2)
        self.assertEqual(self.ask("ሰላምን ፈልግ", branch=self.second.pk).context["people"], [person])
        self.client.force_login(self.staff)
        self.assertEqual(self.ask("ሰላም ፈልግ").context["people"], [person])

    def test_admin_and_daily_limit(self):
        policy = AssistantPolicy.objects.create(shop=self.shop, daily_limit=1)
        self.assertContains(self.ask("Open orders"), "Liya")
        self.client.force_login(self.staff)
        self.assertContains(self.ask("Due today"), "limit")
        self.client.force_login(self.owner)
        self.assertContains(self.client.post(reverse("finance_assistant"), {"question":"Deposits"}), "limit")
        AssistantPolicy.objects.filter(shop=self.shop).update(usage_date=timezone.localdate()-timedelta(days=1))
        self.assertContains(self.ask("Due today"), "Hana")
        admin = User.objects.create_superuser(username="admin", password="example")
        self.client.force_login(admin)
        result = self.client.post(reverse("admin:shops_assistantpolicy_change", args=[policy.pk]),
                                  {"daily_limit":"23","_save":"Save"})
        self.assertEqual(result.status_code, 302)
        policy.refresh_from_db()
        self.assertFalse(policy.enabled)
        self.assertEqual(policy.daily_limit, 23)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(reverse("finance_assistant")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("dashboard")), 'class="th-launch"')

    def test_qwen_selects_only_a_local_tool(self):
        with patch("shops.finance_llm.installed",return_value=True), patch(
            "shops.finance_llm._complete",return_value="ready"
        ) as model:
            response = self.ask("Which pieces can clients collect now?")
            self.assertTrue(response.context["used_model"])
            self.assertEqual(response.context["count"], 0)
            self.assertNotIn("Hana",str(model.call_args))
            model.return_value = "unknown; change order"
            self.assertContains(self.ask("What's going on?"), "suggestions")
        self.assertEqual(Order.objects.count(), 3)

    def test_collection_is_not_a_financial_report(self):
        result = self.ask("What garments are waiting to be collected?")
        self.assertContains(result, "Ready for pickup")
        self.assertIsNone(result.context.get("report"))
        self.assertContains(self.ask("How much did we receive in payments on ready orders?"), "suggestions")

    def test_dashboard_language_csrf_and_limits(self):
        self.assertContains(self.client.get(reverse("dashboard")), 'class="th-launch"')
        self.client.post(reverse("set_language"), {"language": "am"})
        self.assertContains(self.client.get(self.url), "የዛሬ ገቢ")
        self.client.post(reverse("set_language"), {"language": "en"})
        self.assertContains(self.ask("የዘገዩ ትዕዛዞች"), "Overdue orders")
        self.assertNotContains(self.ask("<script>alert(1)</script>"),"<script>")
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.get(self.url).status_code,302)
        browser.force_login(self.owner)
        self.assertEqual(browser.post(self.url,{"question":"Payments today"}).status_code,403)
        self.assertContains(self.ask("z"*201), "200 characters")
        self.shop.expires_on = timezone.localdate()-timedelta(days=1)
        self.shop.save()
        self.assertIn(reverse("login"), self.client.get(self.url).url)
