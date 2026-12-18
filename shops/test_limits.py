from datetime import timedelta

from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import BranchForm, NewMemberForm
from .limits import BRANCH_FULL, EXPIRED, USER_FULL
from .models import Branch, Shop, User


@override_settings(CUSTOMER_MODE=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class HostedSubscriptionTests(TestCase):
    password = "Stitch-linen-128!"

    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Abebe", branch=cls.main,
            is_owner=True, password=cls.password,
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def staff(self, username, **kwargs):
        return User.objects.create_user(
            username=username, full_name=username.title(), branch=self.main, **kwargs
        )

    def test_plan_defaults_and_independent_overrides(self):
        self.assertEqual(self.shop.plan, Shop.Plan.BASIC)
        for plan, branches, users in (
            ("basic", 1, 3), ("standard", 3, 10), ("premium", 10, 30),
            ("enterprise", None, None),
        ):
            with self.subTest(plan=plan):
                shop = Shop(plan=plan)
                self.assertEqual((shop.branch_limit, shop.user_limit), (branches, users))
                shop.max_branches = 4
                self.assertEqual((shop.branch_limit, shop.user_limit), (4, users))
                shop.max_users = 15
                self.assertEqual((shop.branch_limit, shop.user_limit), (4, 15))

    def test_basic_counts_first_branch_and_owner_and_allows_edits_at_capacity(self):
        self.staff("abel")
        self.staff("sara")
        with self.assertRaisesMessage(ValidationError, str(BRANCH_FULL)):
            Branch.objects.create(shop=self.shop, name="Piazza")
        with self.assertRaisesMessage(ValidationError, str(USER_FULL)):
            self.staff("eden")
        self.main.name = "Main"
        self.main.save()
        self.owner.full_name = "Hana Alem"
        self.owner.save()
        self.assertEqual(self.shop.branches.count(), 1)
        self.assertEqual(self.shop.active_users.count(), 3)

    def test_owner_forms_show_limit_errors_and_cannot_change_entitlements(self):
        self.client.post(reverse("shop_edit"), {
            "name": self.shop.name, "plan": "enterprise", "max_branches": 20, "max_users": 80,
            "expires_on": "2099-12-31",
        })
        self.shop.refresh_from_db()
        self.assertEqual((self.shop.branch_limit, self.shop.user_limit), (1, 3))
        self.assertIsNone(self.shop.expires_on)
        response = self.client.post(reverse("branch_add"), {"name": "Piazza"})
        self.assertContains(response, str(BRANCH_FULL))
        self.staff("abel")
        self.staff("sara")
        response = self.client.post(reverse("member_add"), {
            "username": "eden", "full_name": "Eden Ali", "branch": self.main.pk,
            "password1": self.password, "password2": self.password,
        })
        self.assertContains(response, str(USER_FULL))
        self.assertFalse(User.objects.filter(username="eden").exists())
        self.assertEqual(self.shop.branches.count(), 1)

    def test_inactive_accounts_can_only_be_reactivated_when_a_seat_is_free(self):
        staff = self.staff("abel")
        self.staff("sara")
        inactive = self.staff("eden", is_active=False)
        url = reverse("member_status", args=[inactive.pk])
        response = self.client.post(url, {"active": "1"}, follow=True)
        self.assertRedirects(response, reverse("team"))
        self.assertContains(response, str(USER_FULL))
        inactive.refresh_from_db()
        self.assertFalse(inactive.is_active)
        self.assertEqual(inactive.session_version, 0)

        self.client.post(reverse("member_status", args=[staff.pk]), {"active": "0"})
        self.assertRedirects(self.client.post(url, {"active": "1"}), reverse("team"))
        inactive.refresh_from_db()
        self.assertTrue(inactive.is_active)
        self.assertEqual(self.shop.active_users.count(), 3)

    def test_saving_rechecks_capacity_if_another_request_used_the_last_slot(self):
        self.shop.max_branches, self.shop.max_users = 2, 2
        self.shop.save()
        branch_form = BranchForm({"name": "Piazza"}, instance=Branch(shop=self.shop))
        member_form = NewMemberForm({
            "username": "eden", "full_name": "Eden Ali", "branch": self.main.pk,
            "password1": self.password, "password2": self.password,
        }, shop=self.shop)
        self.assertTrue(branch_form.is_valid())
        self.assertTrue(member_form.is_valid())
        Branch.objects.create(shop=self.shop, name="Kazanchis")
        self.staff("abel")
        with self.assertRaisesMessage(ValidationError, str(BRANCH_FULL)):
            branch_form.save()
        with self.assertRaisesMessage(ValidationError, str(USER_FULL)):
            member_form.save()

    def test_seats_are_shared_across_branches_and_isolated_between_shops(self):
        self.shop.max_branches, self.shop.max_users = 2, 2
        self.shop.save()
        second = Branch.objects.create(shop=self.shop, name="Piazza")
        with self.assertRaisesMessage(ValidationError, str(BRANCH_FULL)):
            Branch.objects.create(shop=self.shop, name="Third")
        staff = self.staff("abel")
        staff.branch = second
        staff.save(update_fields=["branch"])
        with self.assertRaisesMessage(ValidationError, str(USER_FULL)):
            self.staff("sara")
        other = Shop.objects.create(name="Linen Studio", status=Shop.Status.ACTIVE)
        outside = Branch.objects.create(shop=other, name="Main")
        stranger = User.objects.create_user(username="eden", full_name="Eden Ali", branch=outside)
        stranger.branch = second
        with self.assertRaisesMessage(ValidationError, str(USER_FULL)):
            stranger.save(update_fields=["branch"])
        self.assertEqual(other.active_users.count(), 1)
        self.assertEqual(self.shop.active_users.count(), 2)

    def test_shop_validation_prevents_lowering_limits_below_usage(self):
        self.shop.plan = Shop.Plan.STANDARD
        self.shop.save()
        Branch.objects.create(shop=self.shop, name="Piazza")
        self.staff("abel")
        self.shop.plan = Shop.Plan.BASIC
        with self.assertRaises(ValidationError):
            self.shop.full_clean()
        self.shop.max_branches, self.shop.max_users = 2, 1
        with self.assertRaises(ValidationError):
            self.shop.full_clean()
        self.shop.max_users = 2
        self.shop.full_clean()

    def test_expiration_blocks_existing_sessions_and_new_logins_after_the_last_day(self):
        credentials = {"username": self.owner.username, "password": self.password}
        self.shop.expires_on = timezone.localdate()
        self.shop.save()
        self.assertTrue(self.client.login(**credentials))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.shop.expires_on -= timedelta(days=1)
        self.shop.save()
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
        browser = Client(REMOTE_ADDR="127.0.0.7")
        self.addCleanup(cache.delete, "sign-in:127.0.0.7")
        response = browser.post(reverse("login"), {**credentials, "password": "wrong"})
        self.assertNotContains(response, str(EXPIRED))
        response = browser.post(reverse("login"), credentials)
        self.assertContains(response, str(EXPIRED))
        self.assertNotIn(SESSION_KEY, browser.session)
        self.shop.expires_on = None
        self.shop.save()
        self.assertTrue(browser.login(**credentials))

    def test_expired_shop_cannot_allocate_capacity_but_platform_admin_has_access(self):
        self.shop.plan = Shop.Plan.ENTERPRISE
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        with self.assertRaisesMessage(ValidationError, str(EXPIRED)):
            Branch.objects.create(shop=self.shop, name="Piazza")
        with self.assertRaisesMessage(ValidationError, str(EXPIRED)):
            self.staff("abel")
        admin = User.objects.create_superuser(username="root", full_name="Super Admin")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_admin_renewal_does_not_restore_previously_expired_sessions(self):
        staff = Client()
        staff.force_login(self.staff("abel"))
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

        admin = Client()
        admin.force_login(User.objects.create_superuser(username="root", full_name="Super Admin"))
        renewal = timezone.localdate() + timedelta(days=30)
        url = reverse("admin:shops_shop_change", args=[self.shop.pk])
        response = admin.post(url, {
            "name": self.shop.name, "status": self.shop.status, "plan": self.shop.plan,
            "expires_on": renewal.isoformat(), "_save": "Save",
        })
        self.assertEqual(response.status_code, 302)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.expires_on, renewal)
        for browser in (self.client, staff):
            self.assertEqual(browser.get(reverse("dashboard")).status_code, 302)
            self.assertNotIn(SESSION_KEY, browser.session)
        self.assertTrue(self.client.login(username=self.owner.username, password=self.password))
