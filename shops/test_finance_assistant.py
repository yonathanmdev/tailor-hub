from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import escape

from .finance_assistant import SUGGESTIONS, interpret_question
from .licensing import LicenseError
from .models import Customer, Shop, User


class FinanceQuestionTests(SimpleTestCase):
    def test_supported_questions_and_order_dates(self):
        for question, intent, period in (
            ("HOW much is due?", "balance", None),
            ("What are our takings for today?", "paid", "today"),
            ("How much do customers still owe me?", "balance", None),
            ("What is the payment due?", "balance", None),
            ("How much did customers pay in deposits?", "deposits", None),
            ("What have customers paid on today's orders?", "paid", "today"),
            ("Show me yesterday’s sales", "delivered", "yesterday"),
            ("How much are this week's orders worth?", "total", "this_week"),
            ("Which customer owes the most?", "debtors", None),
            ("How many orders are unpriced?", "unpriced", None),
            ("ባለፈው ሳምንት ስንት ብር ገባ?", "paid", "last_week"),
            ("የዚህ ወር ጠቅላላ ዋጋ ስንት ነው?", "total", "month"),
            ("ባለፈው ወር ቀብድ ስንት ተከፈለ?", "deposits", "last_month"),
            ("ደንበኞች ስንት ብር ይቀርባቸዋል?", "balance", None),
            ("ስንት ትዕዛዞች አሉ?", "count", None),
        ):
            with self.subTest(question=question):
                self.assertEqual(interpret_question(question), (intent, period))

    def test_all_suggested_questions_in_both_languages(self):
        for language in ("en", "am"):
            with translation.override(language):
                self.assertEqual(
                    [interpret_question(str(prompt))[0] for prompt in SUGGESTIONS],
                    ["summary", "debtors", "paid", "deposits", "delivered", "average", "unpriced"],
                )

    def test_do_not_silently_ignore_unsupported_qualifiers(self):
        for question in (
            "Average deposit", "How many unpaid orders?", "How much do I owe?", "Number of delivered orders",
            "How much did I pay?", "How much have we paid?",
            "Deposits last year", "Sales this week and last week", "Bole sales", "Selam's deposits",
            "What is the total in USD?", "Payments on 12/12/2016", "Sales minus expenses", "የዛሬ ትርፍ",
        ):
            with self.subTest(question=question), self.assertRaises(ValidationError):
                interpret_question(question)


@override_settings(FINANCE_AI_DIR=None)
class FinanceAssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("finance_assistant")
        cls.shop = Shop.objects.create(name="Silk Studio", status="active", plan="standard")
        main = cls.shop.branches.create(name="Bole")
        second = cls.shop.branches.create(name="Piazza")
        cls.owner = User.objects.create_user(username="hana", branch=main, is_owner=True)
        cls.staff = User.objects.create_user(username="abel", branch=second)
        cls.customer = Customer.objects.create(branch=main, full_name="Liya")
        cls.second = Customer.objects.create(branch=second, full_name="Selam")
        other = Shop.objects.create(name="Another shop", status="active")
        cls.foreign = other.branches.create(name="West")
        outsider = Customer.objects.create(branch=cls.foreign, full_name="Outside customer")
        outsider.orders.create(garment="shirt", unit_price="999", deposit="100")

    def setUp(self):
        self.client.force_login(self.owner)

    def ask(self, question, **filters):
        response = self.client.post(self.url, {"question": question, **filters})
        self.assertEqual(response.status_code, 200)
        return response.context["answer"]

    def test_only_owners_can_open_or_ask(self):
        for name in ("dashboard", "finance"):
            self.assertContains(self.client.get(reverse(name)), self.url)
        self.assertContains(self.client.get(self.url), 'name="question"')
        self.assertIn(reverse("login"), Client().get(self.url).url)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(reverse("dashboard")), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"question": "Deposits"}).status_code, 403)

    def test_post_requires_csrf_and_rechecks_license_and_subscription(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        data = {"question": "Balance due"}
        self.assertEqual(browser.post(self.url, data).status_code, 403)
        with self.settings(CUSTOMER_MODE=True), patch(
            "shops.limits.verify_device_file", side_effect=LicenseError("wrong_device"),
        ):
            self.assertIn(reverse("login"), self.client.post(self.url, data).url)
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        self.assertIn(reverse("login"), self.client.post(self.url, data).url)

    def test_bad_filters_cannot_fall_back_to_all_orders(self):
        for params in ({"branch": self.foreign.pk}, {"branch": "bad"}, {"period": "bad"}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 404)
                self.assertEqual(self.client.post(self.url, {"question": "Deposits", **params}).status_code, 404)

    def test_current_totals_include_archives_and_count_delivered_deposits_once(self):
        self.customer.orders.create(garment="shirt", unit_price="10.05", quantity=3, deposit="7.25")
        self.second.orders.create(
            garment="shirt", unit_price="31.40", deposit="8.10", status="delivered", is_archived=True,
        )
        self.second.orders.create(garment="shirt", deposit="2.18")
        self.customer.orders.create(garment="shirt", unit_price="90", status="cancelled")
        for question, intent, amount in (
            ("Total order value", "total", "61.55"), ("Amount paid", "paid", "40.83"),
            ("Balance due", "balance", "22.90"), ("Deposits", "deposits", "17.53"),
            ("Delivered sales", "delivered", "31.40"),
        ):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual(answer["intent"], intent)
                self.assertEqual(answer["value"], Decimal(amount))

    def test_unpriced_orders_have_known_deposits_but_unknown_balance_and_value(self):
        self.customer.orders.create(garment="shirt", deposit="2.18")
        self.assertIsNone(self.ask("Balance due")["value"])
        self.assertIsNone(self.ask("Total order value")["value"])
        self.assertEqual(self.ask("Amount paid")["value"], Decimal("2.18"))

    def test_amharic_income_question_includes_pickups_even_with_no_new_orders(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        earlier = self.second.orders.create(
            garment="shirt", unit_price="1000", deposit="300", ordered_on=yesterday,
            status="delivered", is_archived=True,
        )
        self.customer.orders.create(garment="shirt", unit_price="500", deposit="50", status="delivered")
        branch = self.second.branch_id
        response = self.client.post(self.url, {
            "question": "ዛሬ ስንት ሰራው", "branch": branch,
        }, HTTP_ACCEPT_LANGUAGE="am")
        answer = response.context["answer"]
        self.assertEqual(answer["value"], 700)
        self.assertContains(response, "700.00")
        self.assertContains(response, "ዛሬ የተከፈለ ገንዘብ")
        self.assertContains(response, "የተከፈለ ቀሪ ሂሳብ")
        self.assertNotContains(response, "አይመዘግብም")
        self.assertEqual(self.ask("Amount paid yesterday", branch=branch)["value"], 300)
        sale = self.ask("Delivered sales today", branch=branch)
        self.assertEqual(sale["value"], 1000)
        self.assertEqual(list(self.client.get(sale["report_url"]).context["page"]), [earlier])
        summary = self.client.post(self.url, {"question": "Financial summary today", "branch": branch})
        self.assertContains(summary, "700.00")
        self.assertContains(summary, "0 ትዕዛዞች ተመዝግበዋል")
        self.assertEqual(self.ask("ዛሬ ቀብድ ስንት ተቀበልኩ?")["value"], 50)
        self.assertEqual(self.ask("zare sint seraw")["value"], 1200)
        self.assertEqual(self.ask("ዛሬ ቀሪ ክፍያ ስንት ተከፈለ?")["value"], 1150)
        report = self.client.get(answer["report_url"]).context
        self.assertEqual(report["basis"], "payments")
        self.assertEqual(list(report["page"]), [earlier])
        self.assertEqual(report["branch_id"], branch)
        self.assertEqual(report["period"], "today")
        self.assertEqual(report["finance"]["paid"], answer["value"])

    def test_no_receipts_shows_zero_even_without_orders(self):
        for question in ("Payments today", "Deposits today", "Payments at pickup today"):
            with self.subTest(question=question):
                response = self.client.post(self.url, {"question": question})
                self.assertContains(response, "0.00")
                self.assertNotContains(response, "No orders match these filters.")

    def test_average_excludes_unknown_prices_includes_zero_and_rounds_to_cents(self):
        self.customer.orders.create(garment="shirt", deposit="5.35")
        self.assertIsNone(self.ask("Average order value")["value"])
        self.customer.orders.create(garment="shirt", unit_price="0")
        self.customer.orders.create(garment="shirt", unit_price="3.35", quantity=3)
        self.assertEqual(self.ask("Average order value")["value"], Decimal("5.03"))
        unpriced = self.ask("Orders without prices")
        self.assertEqual(unpriced["value"], 1)
        self.assertEqual(self.client.get(unpriced["report_url"]).context["state"], "pending")

    def test_largest_balances_group_by_customer_id_and_link_to_all_unpaid_orders(self):
        branch = self.customer.branch
        self.customer.orders.create(garment="shirt", unit_price="4.05", quantity=2, deposit="3.99")
        self.customer.orders.create(garment="shirt", unit_price="3.25", is_archived=True)
        self.customer.orders.create(garment="shirt", unit_price="30", status="delivered")
        self.second.orders.create(garment="shirt", unit_price="50")
        for price in range(1, 7):
            other = Customer.objects.create(branch=branch, full_name=self.customer.full_name)
            other.orders.create(garment="shirt", unit_price=price)
        answer = self.ask("Who still owes me money?", branch=branch.pk)
        self.assertEqual(answer["value"], Decimal("28.36"))
        self.assertEqual(answer["customers"][0]["id"], self.customer.pk)
        self.assertEqual([c["balance"] for c in answer["customers"]], [Decimal("7.36"), 6, 5, 4, 3])
        report = self.client.get(answer["report_url"]).context
        self.assertEqual(report["state"], "due")
        self.assertEqual(report["finance"]["count"], 8)
        self.assertEqual(report["finance"]["balance"], answer["value"])

    @override_settings(LANGUAGE_CODE="en")
    def test_empty_result_and_example_with_branch_still_display_scope(self):
        response = self.client.post(self.url, {
            "question": "Amount paid", "example": "Delivered sales", "branch": self.second.branch_id,
        })
        self.assertEqual(response.context["answer"]["intent"], "delivered")
        self.assertContains(response, "No orders match these filters.")
        self.assertContains(response, self.second.branch.name)

    def test_typed_month_and_branch_match_the_linked_report_across_pages(self):
        # Pagume 1–6. A Gregorian month filter would also include September 5.
        for _ in range(21):
            self.second.orders.create(garment="shirt", unit_price="12.34", ordered_on=date(2023, 9, 6))
        self.second.orders.create(garment="shirt", unit_price="50", ordered_on=date(2023, 9, 5))
        self.customer.orders.create(garment="shirt", unit_price="80", ordered_on=date(2023, 9, 11))
        with patch("django.utils.timezone.localdate", return_value=date(2023, 9, 11)):
            response = self.client.post(self.url, {
                "question": "Total order value this month", "branch": self.second.branch_id, "period": "all",
            })
            answer = response.context["answer"]
            self.assertContains(response, "259.14")
            self.assertContains(response, escape(answer["report_url"]))
            report = self.client.get(answer["report_url"]).context
            self.assertEqual(report["branch_id"], self.second.branch_id)
            self.assertEqual(report["period"], "month")
            self.assertEqual(report["finance"]["count"], 21)
            self.assertEqual(report["finance"]["total"], answer["value"])

    def test_amharic_question_and_selected_order_date(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        self.customer.orders.create(garment="shirt", unit_price="20.37", deposit="5.10", ordered_on=yesterday)
        self.customer.orders.create(garment="shirt", unit_price="50")
        response = self.client.post(self.url, {
            "question": "ቀሪ ሂሳብ ስንት ነው?", "period": "yesterday",
        }, HTTP_ACCEPT_LANGUAGE="am")
        self.assertEqual(response.context["answer"]["intent"], "balance")
        self.assertContains(response, "15.27")
        self.assertContains(response, "ብር")
        self.assertNotContains(response, "Balance due")

    def test_unsupported_or_invalid_questions_never_return_an_unrelated_total(self):
        self.customer.orders.create(garment="shirt", unit_price="57.61")
        script = "<script>alert(1)</script>"
        for question in (" ", "Deposits " * 100, "What is my net profit?", "Delete all orders", script):
            with self.subTest(question=question):
                response = self.client.post(self.url, {"question": question})
                self.assertIsNone(response.context.get("answer"))
                self.assertNotContains(response, "57.61")
                self.assertNotContains(response, script)
        self.assertEqual(self.customer.orders.count(), 1)


class OfflineAmharicTests(SimpleTestCase):
    def test_spoken_amharic_in_both_scripts(self):
        for question, intent, period in (
            ("ዛሬ ስንት ሰራው", "paid", "today"),
            ("ዛሬ ስንት ብር ሠራሁ?", "paid", "today"),
            ("ትላንትና ምን ያህል ገንዘብ ሰራን?", "paid", "yesterday"),
            ("በዚህ ሳምንት ስንት ሠርተናል?", "paid", "this_week"),
            ("ዛሬ ቀብድ ስንት ተቀበልኩ?", "deposits", "today"),
            ("ዛሬ ስንት ብር ሽያጭ ሰራን?", "delivered", "today"),
            ("ዛሬ ስንት ትዕዛዝ ሰራን?", "count", "today"),
            ("zare sint seraw", "paid", "today"),
            ("Zare snt birr serahu?", "paid", "today"),
            ("bezi wer sint bir geba?", "paid", "month"),
            ("balefew samint sint kebd geba?", "deposits", "last_week"),
            ("zare keri hisab sint new?", "balance", "today"),
            ("zare qeri kfiya sint tekefele?", "final_payments", "today"),
            ("ዛሬ የተከፈለ ቀሪ ሂሳብ ስንት ነው?", "final_payments", "today"),
            ("How much did customers pay at pickup today?", "final_payments", "today"),
            ("What was the till intake on the previous day?", "paid", "yesterday"),
            ("ዛሬ ቀሪ ክፍያ እና ቀብድ በድምሩ ስንት ነው?", "paid", "today"),
            ("ዛሬ ቀብድና ቀሪ ክፍያ ስንት ገባ?", "paid", "today"),
            ("zare kebd ena qeri kfiya sint new?", "paid", "today"),
        ):
            with self.subTest(question=question):
                self.assertEqual(interpret_question(question), (intent, period))

    def test_colloquial_questions_keep_scope_limits(self):
        for question in (
            "ቦሌ ዛሬ ስንት ሰራው?", "ዛሬ ስንት ብር ትርፍ ሰራው?", "zare sint wochi",
            "zare tilant sint seraw?", "zare bole sint seraw", "min deposit",
        ):
            with self.subTest(question=question), self.assertRaises(ValidationError):
                interpret_question(question)
