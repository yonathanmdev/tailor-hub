from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from . import finance_llm
from .finance_assistant import interpret_question
from .models import Customer, Shop, User


class LocalModelTests(SimpleTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(self.settings(FINANCE_AI_DIR=Path(temp.name)))
        executable, model = finance_llm._paths()
        executable.parent.mkdir()
        executable.touch()
        model.touch()

    def test_hosted_model_requires_explicit_activation_and_skips_known_questions(self):
        with self.settings(HOSTED_QWEN=True), patch.object(finance_llm, "_complete") as complete:
            self.assertFalse(finance_llm.installed())
            self.assertIsNone(finance_llm.predict("something new"))
            (finance_llm._paths()[1].parent / "enabled").touch()
            self.assertTrue(finance_llm.installed())
            self.assertEqual(finance_llm.read_question("ዛሬ ስንት ብር ሠራሁ?"), ("paid", "today", False))
            complete.assert_not_called()

    @skipUnless(sys.platform == "linux", "Linux cPanel")
    def test_hosted_workers_share_one_slot_and_cooldown(self):
        from .qwen_guard import inference_slot

        folder = finance_llm._paths()[1].parent
        (folder / "enabled").touch()
        with self.settings(HOSTED_QWEN=True), patch("subprocess.run") as run:
            run.return_value.stdout = b"income"
            with inference_slot(folder):
                with self.assertRaises(BlockingIOError):
                    with inference_slot(folder):
                        self.fail("overlapping workers")
                self.assertIsNone(finance_llm.predict("A question"))
            self.assertIsNone(finance_llm.predict("Another question"))
            run.assert_not_called()
            with patch("time.time", return_value=(folder / "last-start").stat().st_mtime + 61):
                self.assertEqual(finance_llm.predict("New question"), "paid")
            cmd = run.call_args.args[0]
            for option in ("-t", "-tb"):
                self.assertEqual(cmd[cmd.index(option) + 1], "1")
            self.assertIn("--no-repack", cmd)
            self.assertEqual(run.call_args.kwargs["timeout"], 16)
            self.assertEqual(len(run.call_args.kwargs["pass_fds"]), 1)

    def test_model_can_interpret_new_wording_without_matching_examples(self):
        question = "How much money came in at the shop on the previous day?"
        with self.assertRaises(ValidationError):
            interpret_question(question)
        with patch.object(finance_llm, "_complete", return_value="income") as complete:
            self.assertEqual(finance_llm.read_question(question),
                             ("paid", "yesterday", True))
        complete.assert_called_once()

    def test_prediction_cannot_override_explicit_dates_or_unsupported_expenses(self):
        with patch.object(finance_llm, "_complete", return_value="income") as complete:
            self.assertEqual(finance_llm.read_question("ዛሬ ስንት ሰራው"), ("paid", "today", True))
            for question in ("ትርፍ ስንት ነው?", "sales today and yesterday", "delete all orders", "x" * 201):
                with self.subTest(question=question), self.assertRaises(ValidationError):
                    finance_llm.read_question(question)
            complete.assert_called_once()

    def test_wrong_prediction_does_not_override_clear_payment_and_deposit_wording(self):
        with patch.object(finance_llm, "_complete", return_value="sales"):
            self.assertEqual(finance_llm.read_question("zare sint seraw"), ("paid", "today", False))
            self.assertEqual(finance_llm.read_question("የዛሬ ቀብድ"), ("deposits", "today", False))
            for question in ("Average deposit", "How many unpaid orders?", "sales last year"):
                with self.subTest(question=question), self.assertRaises(ValidationError):
                    finance_llm.read_question(question)

    def test_only_whitelisted_report_and_period_can_be_used(self):
        for prediction in ("", "paid year", "total today 123.50", "delete all", "unknown default",
                           "paid today\nSELECT", "paid 100"):
            with self.subTest(prediction=prediction), patch.object(finance_llm, "_complete", return_value=prediction):
                self.assertEqual(finance_llm.read_question("zare sint seraw"), ("paid", "today", False))
                with self.assertRaises(ValidationError):
                    finance_llm.read_question("Something I cannot interpret")

    def test_failure_or_busy_model_leaves_basic_questions_available(self):
        for error in (OSError(), subprocess.TimeoutExpired("llama", 20), subprocess.CalledProcessError(1, "llama")):
            with patch.object(finance_llm, "_complete", side_effect=error):
                self.assertEqual(finance_llm.read_question("ዛሬ ስንት ሰራው"), ("paid", "today", False))
        with finance_llm._inference, patch("subprocess.run") as run:
            self.assertEqual(finance_llm.read_question("Deposits"), ("deposits", None, False))
            run.assert_not_called()

    def test_question_is_private_input_not_a_command_line_or_retained_history(self):
        question = "I wonder what --model I made today?"
        paths = []

        def complete(command, **options):
            self.assertNotIn(question, " ".join(command))
            self.assertIn("--offline", command)
            self.assertFalse(options.get("shell"))
            self.assertLessEqual(options["timeout"], 20)
            source = Path(command[command.index("-f") + 1])
            paths.append(source)
            self.assertIn(question, source.read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(command, 0, stdout=b"income [end of text]\n")

        with patch("subprocess.run", side_effect=complete):
            self.assertEqual(finance_llm.predict(question), "paid")
        self.assertFalse(paths[0].exists())


class LocalModelViewTests(TestCase):
    def test_llm_answer_uses_database_amount_for_owner_and_selected_branch_only(self):
        shop = Shop.objects.create(name="Private shop", status="active", plan="standard")
        main = shop.branches.create(name="Bole")
        second = shop.branches.create(name="Piazza")
        owner = User.objects.create_user(username="owner", branch=main, is_owner=True)
        self.client.force_login(owner)
        for branch, price in ((main, "99.95"), (second, "31.41")):
            customer = Customer.objects.create(branch=branch, full_name="Private name")
            customer.orders.create(garment="shirt", unit_price=price, status="delivered")
        question = "ዛሬ ስንት ሰራው"
        with patch.object(finance_llm, "installed", return_value=True), patch.object(
            finance_llm, "_complete", return_value="income",
        ) as complete:
            response = self.client.post(reverse("finance_assistant"), {
                "question": question, "branch": second.pk, "period": "last_month",
            }, HTTP_ACCEPT_LANGUAGE="am")
        complete.assert_called_once_with(question)
        self.assertTrue(response.context["used_llm"])
        self.assertEqual(response.context["answer"]["start"], timezone.localdate())
        self.assertContains(response, "ዛሬ የተከፈለ ገንዘብ")
        self.assertContains(response, "31.41")
        self.assertNotContains(response, "99.95")
        self.assertNotContains(response, "Private name")

        with patch.object(finance_llm, "predict", return_value="paid"):
            response = self.client.post(reverse("finance_assistant"), {"question": "ዛሬ ስንት ሰራው Piazza"})
            self.assertEqual(response.context["branch"], second)
            self.assertContains(response, "31.41")
            self.assertNotContains(response, "99.95")
            self.client.post(reverse("set_language"), {"language": "en"})
            conflict = self.client.post(reverse("finance_assistant"), {
                "branch": main.pk, "question": "How much did I make in Piazza today?",
            })
            self.assertIsNone(conflict.context.get("answer"))
            self.assertContains(conflict, "Choose one branch")
