from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Branch, Shop, User


@override_settings(CACHES={"default": {
    "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    "LOCATION": "admin-login-tests",
}})
class AdminAccessTests(TestCase):
    password = "Test-pattern-84!"

    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        cls.branch = Branch.objects.create(shop=cls.shop, name="Bole")
        other = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        second = Branch.objects.create(shop=other, name="Piazza")
        cls.admin = User.objects.create_superuser(
            username="platform", full_name="Platform Admin", password=cls.password
        )
        cls.blocked = [
            User.objects.create_user(
                username="hana", full_name="Hana Abebe", password=cls.password,
                branch=cls.branch, is_owner=True,
            ),
            User.objects.create_user(
                username="eden", full_name="Eden Alem", password=cls.password, branch=second,
            ),
            User.objects.create_user(
                username="abel", full_name="Abel Teka", password=cls.password,
                branch=cls.branch, is_staff=True,
            ),
            User.objects.create_superuser(
                username="inactive", full_name="Former Admin", password=cls.password, is_active=False,
            ),
        ]

    def test_admin_login_rejects_non_admins_and_inactive_superusers(self):
        self.addCleanup(cache.clear)
        for user in self.blocked:
            with self.subTest(username=user.username):
                browser = Client()
                response = browser.post(reverse("admin:login"), {
                    "username": user.username, "password": self.password,
                })
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertNotIn(SESSION_KEY, browser.session)

    def test_existing_sessions_cannot_bypass_admin_login(self):
        for user in self.blocked:
            self.client.force_login(user)
            for url in (
                reverse("admin:index"),
                reverse("admin:shops_user_changelist"),
                reverse("admin:shops_user_change", args=[self.admin.pk]),
            ):
                with self.subTest(username=user.username, url=url):
                    response = self.client.get(url)
                    self.assertIn(response.status_code, (302, 403))
                    if response.status_code == 302:
                        self.assertTrue(response.url.startswith(reverse("admin:login")))

    def test_superuser_can_sign_in_without_a_branch_and_see_both_shops(self):
        self.assertIsNone(self.admin.branch_id)
        self.assertRedirects(self.client.get("/admin/"), "/admin/login/?next=/admin/")
        response = self.client.post(reverse("admin:login"), {
            "username": self.admin.username, "password": self.password,
            "next": reverse("admin:index"),
        })
        self.assertRedirects(response, reverse("admin:index"))
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("admin:index"))
        for model, values in (
            ("shop", ["Silk Studio", "Cotton House"]),
            ("branch", ["Bole", "Piazza"]),
            ("user", ["hana", "eden"]),
        ):
            with self.subTest(model=model):
                page = self.client.get(reverse(f"admin:shops_{model}_changelist"))
                for value in values:
                    self.assertContains(page, value)

    def test_admin_add_and_change_forms_render(self):
        self.client.force_login(self.admin)
        for record in (self.shop, self.branch, self.admin):
            model = record._meta.model_name
            with self.subTest(model=model):
                add_url = reverse(f"admin:shops_{model}_add")
                edit_url = reverse(f"admin:shops_{model}_change", args=[record.pk])
                self.assertContains(self.client.get(add_url), "<form")
                self.assertContains(self.client.get(edit_url), "<form")

    def test_owner_cannot_post_to_an_admin_form(self):
        self.client.force_login(self.blocked[0])
        response = self.client.post(reverse("admin:shops_shop_add"), {"name": "Not allowed"})
        self.assertIn(response.status_code, (302, 403))
        self.assertFalse(Shop.objects.filter(name="Not allowed").exists())

    def test_admin_creates_a_shop_account_and_can_deactivate_it(self):
        self.client.force_login(self.admin)
        add = reverse("admin:shops_user_add")
        data = {
            "username": "dawit", "full_name": "Dawit Desta", "branch": self.branch.pk,
            "usable_password": "true", "password1": self.password, "password2": self.password,
            "is_superuser": "on", "is_staff": "on",
        }
        self.assertEqual(self.client.post(add, data).status_code, 302)
        account = User.objects.get(username="dawit")
        self.assertTrue(account.check_password(self.password))
        self.assertFalse(account.is_superuser)
        self.assertFalse(account.is_staff)
        self.assertEqual(account.branch, self.branch)

        edit = reverse("admin:shops_user_change", args=[account.pk])
        self.assertEqual(self.client.post(edit, {
            "username": account.username, "full_name": "Dawit Desta", "branch": self.branch.pk,
        }).status_code, 302)
        account.refresh_from_db()
        self.assertFalse(account.is_active)
        self.assertEqual(account.session_version, 1)

    def test_shop_registration_cannot_grant_admin_access(self):
        self.client.post(reverse("register"), {
            "shop_name": "River", "branch_name": "Main", "username": "sofia",
            "full_name": "Sofia Ali", "password1": self.password, "password2": self.password,
            "is_superuser": "on", "is_staff": "on",
        })
        owner = User.objects.get(username="sofia")
        self.assertFalse(owner.is_superuser)
        self.assertFalse(owner.is_staff)
        self.assertTrue(owner.is_owner)
