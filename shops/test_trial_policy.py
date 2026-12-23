from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .issuer import issue_license
from .licensing import LicenseError
from .limits import BRANCH_FULL, LICENSE_REQUIRED, TRIAL_DAYS, TRIAL_EXPIRED, TRIAL_QUESTIONS, subscription_error
from .models import AssistantPolicy, Branch, Customer, Shop, User


@override_settings(CUSTOMER_MODE=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class TrialPolicyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.shop = Shop.objects.create(
            name="Silk Studio", status=Shop.Status.ACTIVE, is_trial=True,
            expires_on=cls.today + timedelta(days=TRIAL_DAYS - 1),
        )
        cls.branch = Branch.objects.create(shop=cls.shop, name="Main")
        cls.owner = User.objects.create_user(username="hana", branch=cls.branch, is_owner=True, password="password")
        cls.admin = User.objects.create_superuser(username="platform")
        cls.edit = reverse("admin:shops_shop_change", args=[cls.shop.pk])
        cls.data = {"name": cls.shop.name, "status": cls.shop.status, "plan": Shop.Plan.BASIC, "_save": "Save"}

    def test_expiry_is_inclusive_and_missing_trial_expiry_blocks_access(self):
        self.assertIsNone(Shop().trial_days_remaining)
        self.assertEqual(self.shop.trial_days_remaining, 30)
        with patch("django.utils.timezone.localdate", return_value=self.shop.expires_on) as clock:
            self.assertEqual(self.shop.trial_days_remaining, 1)
            self.assertIsNone(subscription_error(self.shop))
            clock.return_value += timedelta(days=1)
            self.assertEqual(self.shop.trial_days_remaining, 0)
            self.assertEqual(subscription_error(self.shop), TRIAL_EXPIRED)
        self.shop.expires_on = None
        self.assertEqual(self.shop.trial_days_remaining, 0)
        self.assertEqual(subscription_error(self.shop), TRIAL_EXPIRED)
        with self.assertRaises(ValidationError):
            self.shop.full_clean()
        self.client.force_login(self.admin)
        result = self.client.post(self.edit, {**self.data, "is_trial": "on", "expires_on": ""})
        self.assertContains(result, "Set the last day of the free trial.")
        self.shop.refresh_from_db()
        self.assertIsNotNone(self.shop.expires_on)

    def test_trial_caps_override_larger_plans_and_respect_lower_limits(self):
        self.shop.plan, self.shop.max_branches = Shop.Plan.ENTERPRISE, 50
        self.shop.save()
        self.assertEqual(self.shop.branch_limit, 1)
        with self.assertRaisesMessage(ValidationError, str(BRANCH_FULL)):
            Branch.objects.create(shop=self.shop, name="Second")
        policy = AssistantPolicy.objects.create(shop=self.shop, daily_limit=500, used=19, usage_date=self.today)
        self.assertEqual(policy.limit_for(self.shop), 20)
        self.assertTrue(AssistantPolicy.reserve(self.shop))
        self.assertFalse(AssistantPolicy.reserve(self.shop))
        policy.refresh_from_db()
        self.assertEqual(policy.used, TRIAL_QUESTIONS)
        policy.daily_limit = 1
        policy.usage_date = self.today - timedelta(days=1)
        policy.save()
        self.assertTrue(AssistantPolicy.reserve(self.shop))
        self.assertFalse(AssistantPolicy.reserve(self.shop))

    def test_trial_cannot_be_used_for_offline_activation(self):
        with self.settings(CUSTOMER_MODE=True):
            self.assertEqual(subscription_error(self.shop), LICENSE_REQUIRED)
        with self.assertRaisesMessage(LicenseError, "Free trials run online"):
            issue_license(self.shop, "01" * 32)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("admin:shops_shop_license", args=[self.shop.pk])).status_code, 404)

    def test_requested_upgrade_can_convert_an_expired_trial_without_losing_records(self):
        customer = Customer.objects.create(branch=self.branch, full_name="Liya")
        self.shop.phone = "0911111111"
        self.shop.upgrade_requested_at = timezone.now()
        self.shop.expires_on = self.today - timedelta(days=1)
        self.shop.save()
        policy = AssistantPolicy.objects.create(shop=self.shop, used=20, usage_date=self.today)
        Shop.objects.create(name="A different shop")
        browser = Client()
        browser.force_login(self.owner)
        self.assertIn(reverse("login"), browser.get(reverse("dashboard")).url)
        self.client.force_login(self.admin)
        home = self.client.get(reverse("admin:index"))
        self.assertContains(home, "<strong>1</strong> upgrade request")
        listing = reverse("admin:shops_shop_changelist")
        self.assertContains(home, listing + "?subscription=requested")
        for value in ("requested", "trial", "ended"):
            page = self.client.get(listing, {"subscription": value})
            self.assertEqual(list(page.context["cl"].result_list), [self.shop])
            self.assertContains(page, self.shop.phone)
        edit = self.client.get(self.edit)
        self.assertContains(edit, "20 questions per day")
        self.assertNotContains(edit, "Issue license")
        invalid = self.client.post(self.edit, {**self.data, "expires_on": self.shop.expires_on.isoformat()})
        self.assertIn("expires_on", invalid.context["adminform"].form.errors)
        renewal = self.today + timedelta(days=30)
        response = self.client.post(self.edit, {
            **self.data, "plan": Shop.Plan.STANDARD, "expires_on": renewal.isoformat(), "phone": self.shop.phone,
        })
        self.assertEqual(response.status_code, 302)
        self.shop.refresh_from_db()
        self.assertFalse(self.shop.is_trial)
        self.assertIsNone(self.shop.upgrade_requested_at)
        self.assertEqual((self.shop.expires_on, self.shop.branch_limit), (renewal, 3))
        self.assertEqual(policy.limit_for(self.shop), 100)
        self.assertTrue(AssistantPolicy.reserve(self.shop))
        policy.refresh_from_db()
        self.assertEqual(policy.used, 21)
        self.assertContains(self.client.get(self.edit), "Issue license")
        self.assertEqual(self.client.get(reverse("admin:index")).context["upgrade_count"], 0)
        self.assertIn(reverse("login"), browser.get(reverse("dashboard")).url)
        self.assertTrue(browser.login(username=self.owner.username, password="password"))
        self.assertContains(browser.get(reverse("customer_detail", args=[customer.pk])), customer.full_name)
