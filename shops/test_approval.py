from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Branch, Shop, User


@override_settings(LANGUAGE_CODE="en")
class ShopApprovalTests(TestCase):
    password = "Satin-roll-827!"

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="admin", full_name="Super Admin")
        cls.shop = Shop.objects.create(name="Silk Studio")
        branch = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Abebe", password=cls.password,
            branch=branch, is_owner=True,
        )
        cls.staff = User.objects.create_user(
            username="abel", full_name="Abel Kassa", password=cls.password, branch=branch,
        )

    def setUp(self):
        self.addCleanup(cache.delete, "sign-in:127.0.0.1")
        self.client.force_login(self.admin)
        self.shop_list = reverse("admin:shops_shop_changelist")

    def admin_action(self, action, expected):
        response = self.client.post(self.shop_list, {
            "action": action, "_selected_action": [self.shop.pk],
        })
        self.assertEqual(response.status_code, 302)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, expected)

    def assert_login_blocked(self, user):
        browser = Client()
        response = browser.post(reverse("login"), {
            "username": user.username, "password": self.password,
        }, follow=True)
        self.assertNotIn(SESSION_KEY, browser.session)
        self.assertIn(self.shop.status, response.content.decode().lower())

    def test_registration_cannot_skip_approval(self):
        browser = Client()
        response = browser.post(reverse("register"), {
            "shop_name": "Linen House", "branch_name": "Piazza",
            "username": "eden", "full_name": "Eden Ali",
            "password1": self.password, "password2": self.password,
            "status": Shop.Status.ACTIVE,
        }, follow=True)
        owner = User.objects.get(username="eden")
        self.assertTrue(owner.is_owner)
        self.assertEqual(owner.branch.name, "Piazza")
        self.assertEqual(owner.shop.status, Shop.Status.PENDING)
        self.assertNotIn(SESSION_KEY, browser.session)
        self.assertIn("pending", response.content.decode().lower())

    def test_pending_and_rejected_logins_require_valid_credentials_to_show_status(self):
        self.assertEqual(self.shop.status, Shop.Status.PENDING)
        self.assert_login_blocked(self.owner)
        self.admin_action("reject_shops", Shop.Status.REJECTED)
        self.assert_login_blocked(self.owner)
        response = Client().post(reverse("login"), {
            "username": self.owner.username, "password": "wrong",
        })
        self.assertNotIn("rejected", response.content.decode().lower())

    def test_suspension_blocks_owner_and_staff_until_new_login_after_activation(self):
        disabled = User.objects.create_user(
            username="sam", full_name="Sam Ali", branch=self.owner.branch, is_active=False,
        )
        self.admin_action("approve_shops", Shop.Status.ACTIVE)
        owner, staff, idle = Client(), Client(), Client()
        for browser, user in ((owner, self.owner), (staff, self.staff)):
            browser.post(reverse("login"), {"username": user.username, "password": self.password})
            self.assertEqual(browser.get(reverse("dashboard")).status_code, 200)
        idle.force_login(self.owner)

        self.admin_action("suspend_shops", Shop.Status.SUSPENDED)
        owner.post(reverse("branch_add"), {"name": "Blocked"})
        self.assertFalse(self.shop.branches.filter(name="Blocked").exists())
        self.assertNotEqual(staff.get(reverse("dashboard")).status_code, 200)
        self.assert_login_blocked(self.owner)
        self.assert_login_blocked(self.staff)

        self.admin_action("activate_shops", Shop.Status.ACTIVE)
        self.assertEqual(idle.get(reverse("dashboard")).status_code, 302)
        disabled.refresh_from_db()
        self.assertFalse(disabled.is_active)
        owner.post(reverse("login"), {"username": self.owner.username, "password": self.password})
        self.assertEqual(owner.get(reverse("dashboard")).status_code, 200)

    def test_owner_cannot_change_status_and_other_shop_stays_online(self):
        other = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        other_owner = User.objects.create_user(
            username="sara", full_name="Sara Ali", is_owner=True,
            branch=Branch.objects.create(shop=other, name="Main"),
        )
        browser = Client()
        browser.force_login(other_owner)
        browser.post(reverse("shop_edit"), {"name": other.name, "status": Shop.Status.SUSPENDED})
        browser.post(self.shop_list, {"action": "approve_shops", "_selected_action": [self.shop.pk]})
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.status, Shop.Status.PENDING)
        self.admin_action("approve_shops", Shop.Status.ACTIVE)
        self.admin_action("suspend_shops", Shop.Status.SUSPENDED)
        other.refresh_from_db()
        self.assertEqual(other.status, Shop.Status.ACTIVE)
        self.assertEqual(browser.get(reverse("dashboard")).status_code, 200)

    def test_admin_home_links_to_pending_shops_and_direct_registration(self):
        shop_url = reverse("admin:register_shop")
        pending_url = self.shop_list + "?status__exact=pending"
        home = self.client.get(reverse("admin:index"))
        self.assertContains(home, pending_url)
        self.assertContains(home, shop_url)
        self.assertEqual(home.context["pending_count"], 1)
        self.assertContains(self.client.get(shop_url), "Create and approve shop")
        registration = {
            "shop_name": "Linen House", "branch_name": "Piazza",
            "username": "eden", "full_name": "Eden Ali",
            "password1": self.password, "password2": self.password,
        }
        self.assertRedirects(self.client.post(shop_url, registration), self.shop_list)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.admin.pk))
        owner = User.objects.get(username="eden")
        self.assertTrue(owner.is_owner)
        self.assertEqual(owner.shop.status, Shop.Status.ACTIVE)
        self.assertEqual(owner.branch.name, "Piazza")
        pending = self.client.get(pending_url)
        self.assertContains(pending, "Silk Studio")
        self.assertContains(pending, self.owner.username)
        self.assertNotContains(pending, "Linen House")

        browser = Client()
        self.assertTrue(browser.login(username="eden", password=self.password))
        registration["username"] = "new_owner"
        self.assertEqual(browser.post(shop_url, registration).status_code, 302)
        self.assertFalse(User.objects.filter(username="new_owner").exists())

    def test_status_change_in_admin_form_also_revokes_sessions(self):
        self.admin_action("approve_shops", Shop.Status.ACTIVE)
        staff = Client()
        staff.force_login(self.staff)
        url = reverse("admin:shops_shop_change", args=[self.shop.pk])
        for status in (Shop.Status.SUSPENDED, Shop.Status.ACTIVE):
            self.assertEqual(self.client.post(url, {
                "name": self.shop.name, "status": status, "plan": self.shop.plan, "_save": "Save",
            }).status_code, 302)
        self.assertEqual(staff.get(reverse("profile")).status_code, 302)

    def test_bulk_action_only_changes_matching_shops(self):
        other = Shop.objects.create(name="Other", status=Shop.Status.SUSPENDED)
        self.client.post(self.shop_list, {
            "action": "approve_shops", "_selected_action": [self.shop.pk, other.pk],
        })
        self.shop.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.shop.status, Shop.Status.ACTIVE)
        self.assertEqual(other.status, Shop.Status.SUSPENDED)
