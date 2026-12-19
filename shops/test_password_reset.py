from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.db.models import F
from django.core import mail
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from .licensing import LicenseError
from .models import Branch, RecoveryCode, Shop, User
from .recovery import queue_reset


@override_settings(
    EMAIL_HOST="smtp.example.com", DEFAULT_FROM_EMAIL="help@example.com",
    EMAIL_PORT=587, EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="",
    SMS_API_URL="https://smsethiopia.et/api/sms/send", SMS_API_KEY="testing",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PasswordResetTests(TestCase):
    password = "Needle-hill-52!"
    new_password = "Velvet-643-patch!"
    passwords = {"new_password1": new_password, "new_password2": new_password}

    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        cls.branch = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Abebe", branch=cls.branch, is_owner=True,
            password=cls.password, recovery_email="hana@example.com", recovery_phone="+251911234567",
        )
        cls.staff = User.objects.create_user(
            username="sami", full_name="Sami Ali", branch=cls.branch, password=cls.password,
            email="unverified@example.com", recovery_phone="+251711234567",
        )

    def setUp(self):
        def accept(channel, destination, code, request_id):
            RecoveryCode.objects.filter(pk=request_id).update(sent=True)
            return True

        self.queue = self.enterContext(patch("shops.recovery.queue_reset", side_effect=accept))
        self.start = reverse("password_reset")
        self.verify = reverse("password_reset_code")
        self.confirm = reverse("password_reset_confirm")

    def request_code(self, username="hana", channel="email", *, browser=None, **extra):
        browser = browser or self.client
        response = browser.post(self.start, {"username": username, "channel": channel, **extra})
        self.assertRedirects(response, self.verify, fetch_redirect_response=False)

    def issued_code(self):
        code = self.queue.call_args.args[2]
        self.assertRegex(code, r"^[0-9]{6}$")
        return code

    def verify_code(self):
        response = self.client.post(self.verify, {"code": self.issued_code()})
        self.assertRedirects(response, self.confirm)

    def age_requests(self, seconds):
        RecoveryCode.objects.update(created_at=F("created_at") - timedelta(seconds=seconds))

    def test_email_reset_validates_password_and_revokes_old_sessions(self):
        signed_in = Client()
        signed_in.force_login(self.owner)
        self.request_code(destination="someone@example.com")
        self.assertEqual(self.queue.call_args.args[:2], ("email", self.owner.recovery_email))
        code = self.issued_code()
        self.assertNotEqual(RecoveryCode.objects.get().digest, code)
        self.assertNotIn(repr(code), repr(dict(self.client.session)))
        self.assertNotContains(self.client.get(self.verify), self.owner.recovery_email)
        self.verify_code()
        for first, second in (("123", "123"), (self.new_password, "mismatch")):
            page = self.client.post(self.confirm, {"new_password1": first, "new_password2": second})
            self.assertTrue(page.context["form"].errors)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.password))
        self.assertRedirects(self.client.post(self.confirm, self.passwords), reverse("login"))
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertEqual(signed_in.get(reverse("profile")).status_code, 302)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.new_password))
        self.client.post(self.verify, {"code": code})
        self.assertRedirects(self.client.post(self.confirm, self.passwords), self.start)

    def test_sms_uses_only_staff_verified_number_and_resets_only_that_account(self):
        self.request_code("sami", "sms", phone=self.owner.recovery_phone)
        self.assertEqual(self.queue.call_args.args[:2], ("sms", self.staff.recovery_phone))
        self.verify_code()
        data = {**self.passwords, "username": self.owner.username, "user_id": self.owner.pk}
        self.assertRedirects(self.client.post(self.confirm, data), reverse("login"))
        self.owner.refresh_from_db()
        self.staff.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.password))
        self.assertTrue(self.staff.check_password(self.new_password))

    def test_code_is_bound_to_the_requesting_browser_and_cannot_skip_verification(self):
        self.request_code()
        code = self.issued_code()
        stranger = Client()
        stranger.post(self.verify, {"code": code, "username": self.owner.username})
        for browser in (stranger, self.client):
            self.assertRedirects(browser.post(self.confirm, self.passwords), self.start)
        self.verify_code()
        self.assertRedirects(stranger.post(self.confirm, self.passwords), self.start)

    @override_settings(LANGUAGE_CODE="en")
    def test_eligibility_is_private_and_unverified_contacts_never_receive_codes(self):
        User.objects.create_superuser(
            username="admin", full_name="Admin", password=self.password, recovery_email="admin@example.com",
        )
        for username in ("missing", "admin", "sami"):
            self.request_code(username)
            self.assertContains(self.client.get(self.verify), "Enter your code")
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.request_code()
        User.objects.filter(pk=self.owner.pk).update(is_active=True)
        for status in (Shop.Status.PENDING, Shop.Status.SUSPENDED, Shop.Status.REJECTED):
            Shop.objects.filter(pk=self.shop.pk).update(status=status)
            self.request_code()
        Shop.objects.filter(pk=self.shop.pk).update(
            status=Shop.Status.ACTIVE, expires_on=timezone.localdate() - timedelta(days=1),
        )
        self.request_code()
        self.queue.assert_not_called()

    def test_queue_full_does_not_reveal_account_or_leave_a_usable_code(self):
        self.queue.side_effect = None
        self.queue.return_value = False
        self.request_code()
        self.client.post(self.verify, {"code": self.issued_code()})
        self.assertRedirects(self.client.get(self.confirm), self.start)

    def test_provider_has_to_accept_the_code_before_it_can_be_used(self):
        self.queue.side_effect = None
        self.queue.return_value = True
        self.request_code()
        self.client.post(self.verify, {"code": self.issued_code()})
        self.assertRedirects(self.client.get(self.confirm), self.start)

    def test_repeated_requests_always_return_the_same_redirect_and_session_cookie(self):
        for username in ("hana", "missing"):
            browser = Client()
            for _ in range(2):
                result = browser.post(self.start, {"username": username, "channel": "email"})
                self.assertRedirects(result, self.verify, fetch_redirect_response=False)
                self.assertIn(settings.SESSION_COOKIE_NAME, result.cookies)
        self.assertEqual(self.queue.call_count, 1)

    def test_five_wrong_attempts_exhaust_the_code_without_locking_sign_in(self):
        self.request_code()
        code = self.issued_code()
        wrong = "000000" if code != "000000" else "111111"
        for attempt in ("", "too-long", wrong, wrong, wrong):
            response = self.client.post(self.verify, {"code": attempt})
            self.assertNotContains(response, f'value="{wrong}"')
        self.assertEqual(RecoveryCode.objects.get().attempts, 5)
        self.client.post(self.verify, {"code": code})
        self.assertRedirects(self.client.get(self.confirm), self.start)
        self.assertTrue(self.client.login(username=self.owner.username, password=self.password))

    def test_expired_code_cannot_authorize_a_password_change(self):
        self.request_code()
        self.age_requests(601)
        self.client.post(self.verify, {"code": self.issued_code()})
        self.assertRedirects(self.client.get(self.confirm), self.start)

    def test_duplicate_submit_preserves_first_code_and_grant_expires_with_it(self):
        self.request_code()
        self.request_code()
        self.assertEqual(self.queue.call_count, 1)
        self.verify_code()
        self.age_requests(601)
        self.assertRedirects(self.client.post(self.confirm, self.passwords), self.start)
        self.assertEqual(User.objects.get(pk=self.owner.pk).password, self.owner.password)

    def test_new_code_invalidates_previous_one_and_account_limit_spans_channels_and_ips(self):
        other = Client(REMOTE_ADDR="192.0.2.1")
        self.request_code()
        old = self.issued_code()
        self.request_code(channel="sms", browser=other)
        self.assertEqual(self.queue.call_count, 1)
        self.age_requests(61)
        self.request_code(channel="sms", browser=other)
        self.assertEqual(self.queue.call_count, 2)
        self.client.post(self.verify, {"code": old})
        self.assertRedirects(self.client.get(self.confirm), self.start)
        self.age_requests(61)
        self.request_code()
        self.age_requests(61)
        self.request_code(channel="sms", browser=other)
        self.assertEqual(self.queue.call_count, 3)
        self.age_requests(901)
        self.request_code()
        self.assertEqual(self.queue.call_count, 4)

    def test_shared_destination_has_one_limit_across_accounts(self):
        User.objects.filter(pk=self.staff.pk).update(recovery_email=self.owner.recovery_email)
        for username in ("hana", "sami", "hana", "sami"):
            self.request_code(username)
            self.age_requests(61)
        self.assertEqual(self.queue.call_count, 3)

    def test_ip_limit_includes_unknown_usernames_and_ignores_forwarded_for(self):
        for number in range(10):
            self.request_code(f"missing{number}")
        self.request_code(browser=Client(HTTP_X_FORWARDED_FOR="192.0.2.1"))
        self.queue.assert_not_called()
        self.request_code(browser=Client(REMOTE_ADDR="192.0.2.1"))
        self.assertEqual(self.queue.call_count, 1)

    def test_account_change_invalidates_a_pending_code(self):
        self.request_code()
        User.objects.filter(pk=self.owner.pk).update(recovery_email="changed@example.com")
        self.client.post(self.verify, {"code": self.issued_code()})
        self.assertRedirects(self.client.get(self.confirm), self.start)

    def test_changing_password_invalidates_a_verified_reset(self):
        self.request_code()
        self.verify_code()
        self.owner.set_password("Changed-in-another-browser-216!")
        self.owner.save(update_fields=["password"])
        self.assertRedirects(self.client.post(self.confirm, self.passwords), self.start)
        self.assertEqual(User.objects.get(pk=self.owner.pk).password, self.owner.password)

    def test_expiry_rechecked_when_saving_the_password(self):
        self.request_code()
        self.verify_code()
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        self.assertRedirects(self.client.post(self.confirm, self.passwords), self.start)
        self.assertEqual(User.objects.get(pk=self.owner.pk).password, self.owner.password)

    def test_customer_edition_checks_device_on_request_and_confirmation(self):
        self.request_code()
        self.verify_code()
        with self.settings(CUSTOMER_MODE=True), patch(
            "shops.limits.verify_device_file", side_effect=LicenseError("wrong_device"),
        ):
            self.assertRedirects(self.client.post(self.confirm, self.passwords), self.start)
            self.request_code("sami", "sms")
        self.assertEqual(self.queue.call_count, 1)
        self.assertEqual(User.objects.get(pk=self.owner.pk).password, self.owner.password)

    def test_csrf_required_at_each_step(self):
        browser = Client(enforce_csrf_checks=True)
        for url in (self.start, self.verify, self.confirm):
            self.assertEqual(browser.post(url).status_code, 403)
        self.queue.assert_not_called()

    @override_settings(EMAIL_HOST="", SMS_API_KEY="")
    @override_settings(LANGUAGE_CODE="en")
    def test_unconfigured_installation_offers_help_without_attempting_delivery(self):
        self.assertContains(self.client.get(reverse("login")), self.start)
        self.assertContains(self.client.get(self.start), "Ask your shop owner")
        self.client.post(self.start, {"username": "hana", "channel": "email"})
        self.queue.assert_not_called()


@override_settings(EMAIL_HOST="smtp.example.com", DEFAULT_FROM_EMAIL="help@example.com",
                   EMAIL_PORT=587, EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
class QueuedDeliveryTests(TransactionTestCase):
    def test_worker_preserves_language_and_only_activates_accepted_messages(self):
        for accepted in (True, False):
            record = RecoveryCode.objects.create(channel="email", source_hash="test", digest="pending")
            with ThreadPoolExecutor(max_workers=1) as workers, patch("shops.recovery._workers", workers):
                with translation.override("am"), self.settings(EMAIL_HOST="smtp.example.com" if accepted else ""):
                    self.assertTrue(queue_reset("email", "user@example.com", "000123", record.pk))
                    workers.shutdown(wait=True)
            record.refresh_from_db()
            self.assertEqual(record.sent, accepted)
            self.assertEqual(bool(record.digest), accepted)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("መቀየሪያ ኮድዎ 000123", mail.outbox[0].body)
