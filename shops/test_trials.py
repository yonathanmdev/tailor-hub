from datetime import timedelta

from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import AssistantPolicy, Shop, User


@override_settings(
    CUSTOMER_MODE=False, LANGUAGE_CODE="en", FINANCE_AI_DIR=None,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class TrialJourneyTests(TestCase):
    password = "Fabric-7819-Suite"
    registration = {
        "shop_name": "Selam Studio", "branch_name": "Bole", "full_name": "Selam Tesfaye",
        "username": "selam", "password1": password, "password2": password,
    }
    phone = "0911 234 567"

    def setUp(self):
        for key in ("trial-registration:127.0.0.1", "sign-in:127.0.0.1"):
            cache.delete(key)
            self.addCleanup(cache.delete, key)
        self.request_url = reverse("subscription_request")
        self.trial_url = reverse("trial")
        self.login_url = reverse("login")
        self.dashboard = reverse("dashboard")

    def start(self, **extra):
        response = self.client.post(self.trial_url, {**self.registration, **extra})
        self.assertRedirects(response, self.dashboard, fetch_redirect_response=False)
        self.owner = User.objects.get(username="selam")
        self.shop = self.owner.shop

    def expire(self):
        self.start()
        Shop.objects.filter(pk=self.shop.pk).update(expires_on=timezone.localdate() - timedelta(days=1))
        self.client = Client()

    def sign_in(self, username="selam", password=password):
        return self.client.post(self.login_url, {"username": username, "password": password})

    def test_first_visit_and_immediate_trial_with_server_selected_terms(self):
        landing = self.client.get(reverse("landing"))
        for name in ("login", "demo", "trial", "privacy", "terms"):
            self.assertContains(landing, 'href="%s"' % reverse(name))
        self.start(is_trial="", expires_on="2099-01-01", plan="enterprise", max_branches=10, is_superuser="on")
        self.assertTrue(self.owner.is_owner)
        self.assertFalse(self.owner.is_superuser)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.owner.pk))
        self.assertEqual(self.shop.status, Shop.Status.ACTIVE)
        self.assertTrue(self.shop.is_trial)
        self.assertEqual(self.shop.plan, Shop.Plan.BASIC)
        self.assertEqual(self.shop.expires_on, timezone.localdate() + timedelta(days=29))
        self.assertEqual(self.shop.branches.get().name, "Bole")
        for name in ("landing", "demo", "trial"):
            self.assertRedirects(self.client.get(reverse(name)), self.dashboard, fetch_redirect_response=False)
        self.client.post(self.trial_url, {**self.registration, "username": "another"})
        self.assertEqual(Shop.objects.count(), 1)

    def test_registration_approval_and_throttle_are_independent(self):
        self.assertEqual(Client(enforce_csrf_checks=True).post(self.trial_url, self.registration).status_code, 403)
        for _ in range(8):
            self.assertEqual(self.client.post(self.trial_url, {}).status_code, 200)
        self.assertContains(self.client.post(self.trial_url, self.registration), "Too many attempts", status_code=429)
        self.assertFalse(Shop.objects.exists())
        pending = self.client.post(reverse("register"), {**self.registration, "free_trial": "on", "status": "active"})
        self.assertRedirects(pending, reverse("registration_pending"))
        shop = Shop.objects.get()
        self.assertFalse(shop.is_trial)
        self.assertEqual(shop.status, Shop.Status.PENDING)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_reminders_and_request_are_for_the_owner_only(self):
        self.start()
        self.assertContains(self.client.get(self.dashboard), "Free trial · 30 days left")
        Shop.objects.filter(pk=self.shop.pk).update(expires_on=timezone.localdate())
        last_day = self.client.get(self.dashboard)
        self.assertContains(last_day, "trial-ending")
        self.assertContains(last_day, "Your free trial ends today")
        self.assertContains(last_day, self.request_url)
        self.client.post(reverse("set_language"), {"language": "am"})
        self.assertContains(self.client.get(self.dashboard), "የነፃ ሙከራ ጊዜዎ ዛሬ ያበቃል")
        staff = User.objects.create_user(username="staff", branch=self.owner.branch)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(self.dashboard), self.request_url)
        self.assertEqual(self.client.post(self.request_url, {"phone": self.phone}).status_code, 403)
        Shop.objects.filter(pk=self.shop.pk).update(is_trial=False)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.request_url).status_code, 404)
        self.assertNotContains(self.client.get(self.dashboard), "trial-notice")

    def test_one_shop_quota_across_both_assistants(self):
        self.start()
        policy = AssistantPolicy.objects.create(shop=self.shop, usage_date=timezone.localdate(), used=19)
        chat = reverse("assistant")
        self.assertEqual(self.client.get(chat).context["limit"], 20)
        reply = self.client.post(chat, {"question": "How much did I make today?"})
        self.assertEqual(reply.context["remaining"], 0)
        for url in (reverse("finance_assistant"), chat):
            result = self.client.post(url, {"question": "Payments today"})
            self.assertIn("question limit", result.context["error"])
        policy.refresh_from_db()
        self.assertEqual(policy.used, 20)

    def test_request_is_scoped_validated_and_idempotent(self):
        self.start()
        other = Shop.objects.create(name="Another shop", status="active", is_trial=True, expires_on=self.shop.expires_on)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        self.assertEqual(browser.post(self.request_url, {"phone": self.phone}).status_code, 403)
        for phone in ("", "1-----2", "not a number"):
            self.assertIn("phone", self.client.post(self.request_url, {"phone": phone}).context["form"].errors)
        response = self.client.post(self.request_url, {"phone": self.phone, "shop": other.pk}, follow=True)
        self.assertContains(response, "Subscription requested")
        self.assertNotContains(response, self.request_url)
        other.refresh_from_db()
        self.assertIsNone(other.upgrade_requested_at)
        expiry = self.shop.expires_on
        self.shop.refresh_from_db()
        requested = self.shop.upgrade_requested_at
        self.assertIsNotNone(requested)
        self.client.post(self.request_url, {"phone": "0999999999"})
        self.client.post(reverse("shop_edit"), {"name": self.shop.name, "phone": ""})
        self.shop.refresh_from_db()
        self.assertTrue(self.shop.is_trial)
        self.assertEqual(self.shop.expires_on, expiry)
        self.assertEqual(self.shop.upgrade_requested_at, requested)
        self.assertEqual(self.shop.phone, self.phone)

    def test_expired_owner_can_only_request_a_subscription(self):
        self.expire()
        result = self.sign_in()
        self.assertContains(result, "Your free trial has ended")
        self.assertContains(result, self.request_url)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.assertIn(self.login_url, self.client.get(self.dashboard).url)
        self.assertContains(self.client.get(self.request_url), self.shop.name)
        sent = self.client.post(self.request_url, {"phone": self.phone})
        self.assertRedirects(sent, self.login_url)
        self.assertNotIn("trial_request", self.client.session)
        self.assertRedirects(self.client.get(self.request_url), self.login_url)
        pending = self.sign_in()
        self.assertContains(pending, "Subscription requested")
        self.assertNotContains(pending, self.request_url)
        self.assertNotIn(SESSION_KEY, self.client.session)
        self.shop.refresh_from_db()
        self.assertTrue(self.shop.is_trial)
        self.assertEqual(self.shop.trial_days_remaining, 0)
        self.assertEqual(self.shop.phone, self.phone)

    def test_expired_trial_requires_active_owner_credentials(self):
        self.start()
        User.objects.create_user(username="staff", branch=self.owner.branch, password=self.password)
        Shop.objects.filter(pk=self.shop.pk).update(expires_on=timezone.localdate() - timedelta(days=1))
        self.assertIn(self.login_url, self.client.get(self.dashboard).url)
        self.client = Client()
        self.assertNotContains(self.sign_in("staff"), self.request_url)
        self.assertNotIn("trial_request", self.client.session)
        self.assertNotContains(self.sign_in(password="wrong"), "Your free trial has ended")
        self.assertRedirects(self.client.post(self.request_url, {"phone": self.phone}), self.login_url)
        self.sign_in()
        Shop.objects.filter(pk=self.shop.pk).update(status=Shop.Status.SUSPENDED)
        self.assertEqual(self.client.post(self.request_url, {"phone": self.phone}).status_code, 404)
        self.assertNotContains(self.sign_in(), self.request_url)
        self.assertNotIn("trial_request", self.client.session)
        self.shop.refresh_from_db()
        self.assertIsNone(self.shop.upgrade_requested_at)

    def test_grant_expires_and_is_invalid_after_password_change(self):
        self.expire()
        self.sign_in()
        session = self.client.session
        session["trial_request"]["until"] = 0
        session.save()
        self.assertRedirects(self.client.post(self.request_url, {"phone": self.phone}), self.login_url)
        self.sign_in()
        self.owner.set_password("New-Fabric-123")
        self.owner.save(update_fields=["password"])
        self.assertRedirects(self.client.post(self.request_url, {"phone": self.phone}), self.login_url)
        self.shop.refresh_from_db()
        self.assertIsNone(self.shop.upgrade_requested_at)

    @override_settings(CUSTOMER_MODE=True, ROOT_URLCONF="shops.test_activation")
    def test_customer_edition_has_no_public_signup_or_demo(self):
        for url in (self.trial_url, self.request_url, "/register/", "/demo/",
                    "/privacy/", "/terms/", "/admin/public-contact/", "/profile/feedback/", "/admin/landing-page/"):
            self.assertEqual(self.client.get(url).status_code, 404)
