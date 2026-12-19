from uuid import UUID

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Branch, Shop, User


PASSWORD = "Needle-hill-52!"
ACCOUNT = {
    "full_name": "Tigist Desta",
    "username": "tigist",
    "password1": PASSWORD,
    "password2": PASSWORD,
}


class RegistrationTests(TestCase):
    signup = {**ACCOUNT, "shop_name": "Silk Studio", "branch_name": "Bole"}

    def test_register_creates_a_shop_branch_and_owner(self):
        self.client.post(reverse("register"), self.signup)
        owner = User.objects.get()
        self.assertTrue(owner.is_owner)
        self.assertTrue(owner.check_password(PASSWORD))
        self.assertEqual(owner.branch.name, "Bole")
        self.assertEqual(owner.branch.shop.name, "Silk Studio")
        for record in (owner, owner.branch, owner.branch.shop):
            self.assertIsInstance(record.pk, UUID)

    def test_weak_password_leaves_no_partial_records(self):
        data = {**self.signup, "password1": "123", "password2": "123"}
        self.client.post(reverse("register"), data)
        self.assertFalse(Shop.objects.exists())
        self.assertFalse(Branch.objects.exists())
        self.assertFalse(User.objects.exists())

    def test_registration_checks_csrf(self):
        browser = Client(enforce_csrf_checks=True)
        response = browser.post(reverse("register"), self.signup)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Shop.objects.exists())

    def test_duplicate_username_cannot_create_another_shop(self):
        self.client.post(reverse("register"), self.signup)
        response = Client().post(reverse("register"), {**self.signup, "username": "TIGIST"})
        self.assertIn("username", response.context["form"].errors)
        self.assertEqual(Shop.objects.count(), 1)
        self.assertEqual(Branch.objects.count(), 1)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)


class ShopAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Abebe", branch=cls.main, is_owner=True
        )
        cls.staff = User.objects.create_user(
            username="abel", full_name="Abel Kassa", branch=cls.second, password=PASSWORD
        )

        other_shop = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        cls.outside = Branch.objects.create(shop=other_shop, name="Kazanchis")
        cls.stranger = User.objects.create_user(
            username="meron", full_name="Meron Alem", branch=cls.outside
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def test_owner_sees_only_their_own_branches_and_team(self):
        branches = self.client.get(reverse("branch_list"))
        self.assertContains(branches, self.second.name)
        self.assertNotContains(branches, self.outside.name)
        team = self.client.get(reverse("team"))
        self.assertContains(team, self.staff.full_name)
        self.assertNotContains(team, self.stranger.full_name)

    def test_branch_names_are_unique_per_shop(self):
        data = {"name": self.outside.name, "shop": self.outside.shop_id}
        self.client.post(reverse("branch_add"), data)
        self.client.post(reverse("branch_add"), data)
        self.assertEqual(Branch.objects.filter(shop=self.shop, name=data["name"]).count(), 1)

    def test_database_rejects_case_only_duplicates_in_the_same_shop(self):
        # Bypass forms and model save() to exercise the actual database index.
        name = "Central Atelier"
        Branch.objects.bulk_create([
            Branch(shop=self.shop, name=name),
            Branch(shop=self.outside.shop, name=name),
        ])
        with self.assertRaises(IntegrityError), transaction.atomic():
            Branch.objects.bulk_create([Branch(shop=self.shop, name=name.lower())])

    def test_owner_can_add_and_move_staff_but_cannot_grant_owner_access(self):
        data = {**ACCOUNT, "branch": self.main.pk, "is_owner": "on", "is_superuser": "on"}
        self.client.post(reverse("member_add"), data)
        member = User.objects.get(username="tigist")
        self.assertEqual(member.branch, self.main)
        self.assertFalse(member.is_owner)
        self.assertFalse(member.is_superuser)

        changes = {"full_name": "Tigist Alem", "branch": self.second.pk}
        self.client.post(reverse("member_edit", args=[member.pk]), changes)
        member.refresh_from_db()
        self.assertEqual(member.branch, self.second)
        self.assertEqual(member.full_name, "Tigist Alem")

    def test_cannot_assign_staff_to_another_shop_even_with_a_valid_uuid(self):
        data = {**ACCOUNT, "branch": self.outside.pk}
        self.client.post(reverse("member_add"), data)
        self.assertFalse(User.objects.filter(username="tigist").exists())
        self.client.post(reverse("member_edit", args=[self.staff.pk]), data)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.branch, self.second)

    def test_foreign_records_and_owner_account_are_outside_management_scope(self):
        branch_url = reverse("branch_edit", args=[self.outside.pk])
        self.assertEqual(self.client.post(branch_url, {"name": "Changed"}).status_code, 404)
        for user in (self.stranger, self.owner):
            for view in ("member_edit", "member_status", "member_password"):
                with self.subTest(user=user.username, view=view):
                    response = self.client.post(reverse(view, args=[user.pk]))
                    self.assertEqual(response.status_code, 404)

    def test_staff_have_only_their_branch_and_cannot_elevate_permissions(self):
        self.client.force_login(self.staff)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, self.second.name)
        self.assertNotContains(page, self.main.name)
        self.assertNotContains(page, self.outside.name)
        for view in ("shop_edit", "branch_list", "branch_add", "team", "member_add"):
            with self.subTest(view=view):
                self.assertEqual(self.client.get(reverse(view)).status_code, 403)
        for view, record in (("branch_edit", self.main), ("member_status", self.staff)):
            with self.subTest(view=view):
                response = self.client.post(reverse(view, args=[record.pk]))
                self.assertEqual(response.status_code, 403)

        data = {"full_name": "Abel Teka", "is_owner": "on", "branch": self.main.pk}
        self.client.post(reverse("profile"), data)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.full_name, "Abel Teka")
        self.assertFalse(self.staff.is_owner)
        self.assertEqual(self.staff.branch, self.second)

    def test_deactivation_blocks_existing_session_and_new_sign_in(self):
        staff_browser = Client()
        credentials = {"username": self.staff.username, "password": PASSWORD}
        staff_browser.post(reverse("login"), credentials)
        self.assertEqual(staff_browser.get(reverse("dashboard")).status_code, 200)

        status_url = reverse("member_status", args=[self.staff.pk])
        self.assertEqual(self.client.get(status_url).status_code, 405)
        self.client.post(status_url, {"active": "0"})
        self.client.post(status_url, {"active": "0"})
        self.assertEqual(staff_browser.get(reverse("dashboard")).status_code, 302)
        self.assertFalse(Client().login(**credentials))
        self.client.post(status_url, {"active": "1"})
        self.assertTrue(Client().login(**credentials))

    def test_reactivation_does_not_restore_a_previous_session(self):
        staff_browser = Client()
        staff_browser.force_login(self.staff)
        status_url = reverse("member_status", args=[self.staff.pk])
        self.client.post(status_url, {"active": "0"})
        self.client.post(status_url, {"active": "1"})
        self.assertEqual(staff_browser.get(reverse("dashboard")).status_code, 302)

    def test_staff_password_reset_is_owner_only(self):
        url = reverse("member_password", args=[self.staff.pk])
        new_password = "Paper-pattern-831"
        data = {"new_password1": new_password, "new_password2": new_password}
        staff_browser = Client()
        staff_browser.force_login(self.staff)
        self.assertEqual(staff_browser.post(url, data).status_code, 403)
        self.assertRedirects(self.client.post(url, data), reverse("team"))
        self.assertEqual(staff_browser.get(reverse("dashboard")).status_code, 302)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(new_password))

    def test_shop_and_branch_edits_stay_in_the_current_shop(self):
        data = {"name": "New name", "shop": self.outside.shop_id}
        self.client.post(reverse("shop_edit"), data)
        self.client.post(reverse("branch_edit", args=[self.second.pk]), data)
        self.second.refresh_from_db()
        self.assertEqual(self.second.shop_id, self.shop.pk)
        self.assertEqual(self.second.shop.name, data["name"])
        self.assertEqual(self.second.name, data["name"])
        self.assertEqual(Shop.objects.get(pk=self.outside.shop_id).name, "Cotton House")

    @override_settings(LANGUAGE_CODE="en")
    def test_throttle_cannot_be_cleared_with_a_blank_login(self):
        browser = Client(REMOTE_ADDR="127.0.0.2")
        key = "sign-in:127.0.0.2"
        self.addCleanup(cache.delete, key)
        cache.set(key, 7, timeout=60)
        browser.post(reverse("login"), {})
        browser.post(reverse("login"), {"username": "abel", "password": "wrong"})
        response = browser.post(reverse("login"), {"username": "abel", "password": PASSWORD})
        self.assertContains(response, "Too many attempts")
        self.assertNotIn("_auth_user_id", browser.session)

    def test_logout_requires_post(self):
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
