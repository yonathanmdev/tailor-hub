import os
import re
import smtplib
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

import start

from .models import Branch, RecoveryCode, Shop, User
from .recovery import send_reserved_code


@override_settings(
    EMAIL_HOST="smtp.example.com", DEFAULT_FROM_EMAIL="tailor@example.com",
    EMAIL_PORT=587, EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="",
    SMS_API_URL="https://smsethiopia.et/api/sms/send", SMS_API_KEY="test",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
@override_settings(LANGUAGE_CODE="en")
class RecoveryContactTests(TestCase):
    password = "My-secret-490!"
    email = "personal@example.com"

    @classmethod
    def setUpTestData(cls):
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = Branch.objects.create(shop=shop, name="Bole", phone="0911000000")
        cls.user = User.objects.create_user(
            username="staff", full_name="Tigist Desta", branch=branch, password=cls.password,
        )
        cls.owner = User.objects.create_user(
            username="owner", full_name="Hana Ali", is_owner=True, branch=branch, password=cls.password,
        )

    def setUp(self):
        self.addCleanup(cache.delete, f"recovery-password:{self.user.pk}")
        self.client.force_login(self.user)
        self.profile = reverse("profile")
        self.verify = reverse("recovery_verify")
        self.add_email = reverse("recovery_contact", args=["email"])
        self.add_sms = reverse("recovery_contact", args=["sms"])
        self.remove = reverse("recovery_remove", args=["email"])

    def send_email(self):
        response = self.client.post(self.add_email, {
            "destination": self.email, "password": self.password, "user": self.owner.pk,
        })
        self.assertRedirects(response, self.verify)
        self.assertEqual(mail.outbox[-1].to, [self.email])
        return re.search(r"[0-9]{6}", mail.outbox[-1].body)[0]

    def test_verify_email_is_personal_and_required_before_reset(self):
        self.assertContains(self.client.get(self.profile), "Add email")
        code = self.send_email()
        self.client.post(self.profile, {"full_name": self.user.full_name, "recovery_email": self.email})
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_email, "")
        reset = {"username": self.user.username, "channel": "email"}
        with patch("shops.recovery.queue_reset") as queue:
            browser = Client()
            browser.post(reverse("password_reset"), reset)
            queue.assert_not_called()
            self.assertRedirects(self.client.post(self.verify, {"code": code}), self.profile)
            self.assertContains(self.client.get(self.profile), self.email)
            browser.post(reverse("password_reset"), reset)
            self.assertEqual(queue.call_args.args[:2], ("email", self.email))
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_email, self.email)
        self.assertEqual(self.user.email, "")
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(self.profile), self.email)
        self.assertNotContains(self.client.get(reverse("member_edit", args=[self.user.pk])), self.email)

    @patch("shops.delivery.send_code", return_value=True)
    def test_phone_normalized_and_verified_with_a_leading_zero_code(self, send):
        with patch("shops.recovery.secrets.randbelow", return_value=12):
            result = self.client.post(self.add_sms, {"destination": "07 11-23 45 67", "password": self.password})
        self.assertRedirects(result, self.verify)
        send.assert_called_once_with("sms", "+251711234567", "000012", verifying=True)
        page = self.client.post(self.verify, {"code": "001122"})
        self.assertNotContains(page, "001122")
        self.assertRedirects(self.client.post(self.verify, {"code": "000012"}), self.profile)
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_phone, "+251711234567")
        self.assertRedirects(self.client.post(self.verify, {"code": "000012"}), self.profile)

    @patch("shops.delivery.send_code", return_value=False)
    def test_invalid_phone_and_provider_errors_do_not_replace_a_saved_contact(self, send):
        User.objects.filter(pk=self.user.pk).update(recovery_phone="+251911234567")
        for number in ["0911", "0111234567", "09abcd1234", "+1251911234567"]:
            result = self.client.post(self.add_sms, {"destination": number, "password": self.password})
            self.assertIn("destination", result.context["form"].errors)
        send.assert_not_called()
        result = self.client.post(self.add_sms, {"destination": "+251 912345678", "password": self.password})
        self.assertContains(result, "could not send")
        self.assertEqual(RecoveryCode.objects.get().digest, "")
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_phone, "+251911234567")
        self.assertRedirects(self.client.get(self.verify), self.profile)

    @patch("shops.delivery.send_code", side_effect=[False, True])
    def test_failed_delivery_shows_remaining_cooldown_then_allows_retry_at_60_seconds(self, send):
        data = {"destination": self.email, "password": self.password}
        start = timezone.now()
        with patch("shops.recovery.timezone.now", return_value=start) as clock:
            self.assertContains(self.client.post(self.add_email, data), "We could not send")
            clock.return_value = start + timedelta(seconds=26)
            blocked = self.client.post(self.add_email, data)
            self.assertEqual(blocked.context["retry_seconds"], 34)
            self.assertIn("34 seconds", blocked.context["form"].non_field_errors()[0])
            send.assert_called_once()
            clock.return_value = start + timedelta(seconds=60)
            self.assertRedirects(self.client.post(self.add_email, data), self.verify)
            self.assertEqual(send.call_count, 2)

    @patch("shops.delivery.send_mail")
    def test_disconnect_during_submission_explains_retry_in_amharic_and_invalidates_code(self, send):
        send.side_effect = smtplib.SMTPServerDisconnected("private-provider-response")
        self.client.post(reverse("set_language"), {"language": "am", "next": self.profile})
        with self.assertLogs("shops.delivery", level="WARNING") as logs:
            result = self.client.post(self.add_email, {"destination": self.email, "password": self.password})
        self.assertIn("Stage=send", logs.output[0])
        self.assertContains(result, "ግንኙነቱ ተቋረጠ")
        self.assertContains(result, "data-retry-seconds=")
        self.assertNotContains(result, "private-provider-response")
        self.assertNotIn("verify_request", self.client.session)
        self.assertEqual(RecoveryCode.objects.get().digest, "")
        send.assert_called_once()

    @patch("shops.delivery.send_mail")
    def test_verification_explains_sender_auth_failure_in_amharic_without_leaking_smtp_details(self, send):
        send.side_effect = smtplib.SMTPAuthenticationError(535, b"private-provider-response")
        self.client.post(reverse("set_language"), {"language": "am", "next": self.profile})
        with self.assertLogs("shops.delivery", level="WARNING"):
            result = self.client.post(self.add_email, {"destination": self.email, "password": self.password})
        self.assertContains(result, "የላኪውን መግቢያ")
        self.assertContains(result, "እንደገና ለመሞከር የቀረው ጊዜ")
        self.assertContains(result, "data-retry-seconds=")
        self.assertNotContains(result, "private-provider-response")
        self.assertNotContains(result, self.password)
        self.assertNotIn("verify_request", self.client.session)
        self.assertEqual(RecoveryCode.objects.get().digest, "")
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_email, "")

    @patch("shops.delivery.send_code", return_value=True)
    def test_three_sends_show_time_until_first_request_leaves_the_window(self, send):
        data = {"destination": "0911 234 567", "password": self.password}
        start = timezone.now()
        with patch("shops.recovery.timezone.now", return_value=start) as clock:
            for elapsed in (0, 60, 120):
                clock.return_value = start + timedelta(seconds=elapsed)
                self.assertRedirects(self.client.post(self.add_sms, data), self.verify)
            clock.return_value = start + timedelta(seconds=125)
            blocked = self.client.post(self.add_sms, data)
            self.assertEqual(blocked.context["retry_seconds"], 775)
            message = blocked.context["form"].non_field_errors()[0]
            self.assertIn("12 minutes", message)
            self.assertIn("55 seconds", message)
            self.assertEqual(send.call_count, 3)

    @patch("shops.delivery.send_code", return_value=True)
    def test_ip_limit_displays_the_remaining_wait_and_expires_at_15_minutes(self, send):
        public = Client()
        data = {"destination": self.email, "password": self.password}
        start = timezone.now()
        with patch("shops.recovery.timezone.now", return_value=start) as clock:
            for number in range(10):
                public.post(reverse("password_reset"), {"username": f"missing{number}", "channel": "email"})
            clock.return_value = start + timedelta(seconds=899)
            blocked = self.client.post(self.add_email, data)
            self.assertRegex(blocked.context["form"].non_field_errors()[0], r"\b1 second\b")
            send.assert_not_called()
            clock.return_value = start + timedelta(seconds=900)
            self.assertRedirects(self.client.post(self.add_email, data), self.verify)
            send.assert_called_once()

    def test_current_password_is_required_and_throttled(self):
        for _ in range(5):
            self.client.post(self.add_email, {"destination": self.email, "password": "incorrect"})
        result = self.client.post(self.add_email, {"destination": self.email, "password": self.password})
        self.assertContains(result, "Too many attempts")
        self.assertFalse(mail.outbox)

    def test_second_contact_request_and_code_attempts_are_limited(self):
        code = self.send_email()
        response = self.client.post(self.add_email, {"destination": self.email, "password": self.password})
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(len(mail.outbox), 1)
        for invalid in ("x", "", "1", "1234567", "abcdef"):
            self.client.post(self.verify, {"code": invalid})
        self.assertEqual(RecoveryCode.objects.get(user=self.user).attempts, 5)
        self.client.post(self.verify, {"code": code})
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_email, "")

    def test_remove_requires_password_and_revokes_reset_even_if_email_disabled(self):
        User.objects.filter(pk=self.user.pk).update(recovery_email=self.email)
        with patch("shops.recovery.queue_reset", return_value=True):
            Client().post(reverse("password_reset"), {"username": self.user.username, "channel": "email"})
        with self.settings(EMAIL_HOST=""):
            self.assertContains(self.client.get(self.remove), self.email)
            self.client.post(self.remove, {"password": "bad"})
            self.user.refresh_from_db()
            self.assertEqual(self.user.recovery_email, self.email)
            self.assertRedirects(self.client.post(self.remove, {"password": self.password}), self.profile)
        self.user.refresh_from_db()
        self.assertEqual(self.user.recovery_email, "")
        self.assertEqual(RecoveryCode.objects.get().digest, "")

    def test_contact_ownership_and_csrf(self):
        admin = User.objects.create_superuser(username="admin", full_name="Admin")
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.owner)
        for path in (self.add_email, self.add_sms, self.verify, self.remove):
            self.assertEqual(Client().get(path).status_code, 302)
            self.assertEqual(secure.post(path).status_code, 403)
            self.client.force_login(admin)
            self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("recovery_contact", args=["other"])).status_code, 404)
        with self.settings(SMS_API_KEY=""):
            self.assertEqual(self.client.get(self.add_sms).status_code, 404)
            self.assertNotContains(self.client.get(self.profile), "Add phone")

    def test_amharic_profile_and_recovery_messages(self):
        self.client.post(reverse("set_language"), {"language": "am", "next": self.profile})
        self.assertContains(self.client.get(self.profile), "ኢሜይል ይጨምሩ")
        self.assertContains(self.client.get(self.add_sms), "የሞባይል ስልክ ቁጥር")
        self.send_email()
        self.assertIn("ማረጋገጫ ኮድ", mail.outbox[0].body)
        self.assertContains(self.client.post(self.verify, {"code": "bad"}), "የተሳሳተ")
        self.client.post(reverse("logout"))
        self.assertContains(self.client.get(reverse("login")), "የይለፍ ቃልዎን ረሱ?")
        self.assertContains(self.client.get(reverse("password_reset")), "አጭር መልዕክት")


@override_settings(
    EMAIL_HOST="smtp.example.com", DEFAULT_FROM_EMAIL="tailor@example.com", EMAIL_PORT=587,
    EMAIL_HOST_USER="sender@example.com", EMAIL_HOST_PASSWORD="test-password", SMS_API_KEY="",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ShopEmailSetupTests(TestCase):
    def test_from_super_admin_only_to_working_shop_recovery(self):
        admin = User.objects.create_superuser(
            username="platform", email="admin@example.com", full_name="Super Admin", password="Admin-only-784!"
        )
        self.client.force_login(admin)
        home = reverse("admin:index")
        page = self.client.get(home, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "No active shop accounts")
        self.assertContains(page, "Email settings loaded")
        with self.settings(EMAIL_HOST=""):
            self.assertContains(self.client.get(home), "Email delivery is off")

        public = Client()
        public.post(reverse("set_language"), {"language": "en"})
        start = reverse("password_reset")
        code_page = reverse("password_reset_code")
        self.assertContains(public.get(start), "Shop owners and staff")
        with patch("shops.recovery.queue_reset", side_effect=send_reserved_code) as queue:
            self.assertRedirects(public.post(start, {"username": admin.username, "channel": "email"}), code_page)
            queue.assert_not_called()
            self.assertFalse(mail.outbox)

            password = "Original-pattern-134!"
            result = self.client.post(reverse("admin:register_shop"), {
                "shop_name": "Silk Studio", "branch_name": "Main", "username": "owner",
                "full_name": "Hana Ali", "password1": password, "password2": password,
            })
            self.assertRedirects(result, reverse("admin:shops_shop_changelist"))
            self.assertContains(self.client.get(home), "0 of 1")
            self.assertTrue(public.login(username="owner", password=password))
            enroll = reverse("recovery_contact", args=["email"])
            self.assertContains(public.get(reverse("dashboard")), enroll)
            address = "owner@example.com"
            verify = reverse("recovery_verify")
            self.assertRedirects(public.post(enroll, {"destination": address, "password": password}), verify)
            self.assertEqual(mail.outbox[0].to, [address])
            code = re.search(r"[0-9]{6}", mail.outbox[0].body)[0]
            self.assertRedirects(public.post(verify, {"code": code}), reverse("profile"))
            self.assertNotContains(public.get(reverse("dashboard")), enroll)
            page = self.client.get(home)
            self.assertContains(page, "1 of 1")
            self.assertNotContains(page, address)
            public.post(reverse("logout"))
            self.assertRedirects(public.post(start, {"username": "owner", "channel": "email"}), code_page)
            self.assertEqual(len(mail.outbox), 2)
            self.assertEqual(mail.outbox[-1].to, [address])
            reset_code = re.search(r"[0-9]{6}", mail.outbox[-1].body)[0]
            change = reverse("password_reset_confirm")
            self.assertRedirects(public.post(code_page, {"code": reset_code}), change)
            new_password = "Updated-pattern-134!"
            self.assertRedirects(public.post(change, {
                "new_password1": new_password, "new_password2": new_password,
            }), reverse("login"))
            self.assertTrue(public.login(username="owner", password=new_password))

    def test_staff_can_find_email_setup_only_when_available(self):
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = Branch.objects.create(shop=shop, name="Bole")
        staff = User.objects.create_user(
            username="staff", full_name="Staff", branch=branch, password="Test-only-354!"
        )
        self.client.force_login(staff)
        page = self.client.get(reverse("dashboard"), HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "ኢሜይልዎን ያረጋግጡ")
        with self.settings(EMAIL_HOST_PASSWORD=""):
            self.assertNotContains(self.client.get(reverse("dashboard")), reverse("recovery_contact", args=["email"]))


class GmailLauncherTests(SimpleTestCase):
    def test_launcher_drops_delivery_exports_before_starting_children(self):
        old = {"TAILOR_EMAIL_PORT": "587", "TAILOR_EMAIL_PASSWORD": "old", "SMS_API_KEY": "old",
               "SMS_API_URL": "old", "TAILOR_HOST": "127.0.0.1"}
        children = []

        def capture(command, *, check):
            children.append((command, dict(os.environ)))

        with (
            patch.dict(os.environ, old, clear=True),
            patch("sys.argv", ["start.py"]),
            patch("start.os.chdir"), patch("start.os.umask"),
            patch("start.Path.exists", return_value=True),
            patch("start.subprocess.run", side_effect=capture), patch("builtins.print"),
        ):
            start.main()
        self.assertEqual(len(children), 3)
        for command, environment in children:
            self.assertEqual(environment, {"TAILOR_HOST": "127.0.0.1"})
        self.assertEqual(children[-1][0][-1], "config.wsgi:application")

    @override_settings(EMAIL_HOST="smtp.example.com", EMAIL_HOST_PASSWORD="previous")
    def test_gmail_prompt_keeps_credentials_inside_waitress(self):
        from waitress.runner import run

        with patch.dict(os.environ, {}, clear=True), \
             patch("builtins.input", return_value=" sender@gmail.com "), \
             patch("start.getpass", return_value="abcd efgh ijkl mnop"), \
             patch("sys.path", list(start.sys.path)):
            result = run(["waitress", "--call", "start:gmail_application"], _serve=lambda app, **kw: None)
            self.assertEqual(result, 0)
            self.assertEqual(settings.EMAIL_HOST, "smtp.gmail.com")
            self.assertEqual(settings.EMAIL_HOST_USER, "sender@gmail.com")
            self.assertEqual(settings.DEFAULT_FROM_EMAIL, "sender@gmail.com")
            self.assertEqual(settings.EMAIL_HOST_PASSWORD, "abcdefghijklmnop")
            self.assertEqual(settings.EMAIL_PORT, 465)
            self.assertTrue(settings.EMAIL_USE_SSL)
            self.assertFalse(settings.EMAIL_USE_TLS)
            self.assertNotIn("TAILOR_EMAIL_PASSWORD", os.environ)

    def test_invalid_gmail_input_stops_before_launch(self):
        with patch("builtins.input", return_value="bad"), patch("start.getpass") as prompt:
            with self.assertRaisesRegex(SystemExit, "Gmail address"):
                start.gmail_application()
            prompt.assert_not_called()
        with patch("builtins.input", return_value="sender@gmail.com"), patch("start.getpass", return_value="short"):
            with self.assertRaisesRegex(SystemExit, "16-character"):
                start.gmail_application()
