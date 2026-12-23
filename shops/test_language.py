from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse

from .models import Branch, Shop, User


ETHIOPIC = r"[\u1200-\u137f]"


class LanguageTests(TestCase):
    def assert_language(self, response, language):
        self.assertContains(response, f'<html lang="{language}"')
        self.assertEqual(response.headers["Content-Language"], language)

    def switch(self, language, destination):
        response = self.client.post(reverse("set_language"), {
            "language": language, "next": destination,
        }, follow=True)
        self.assertRedirects(response, destination)
        self.assert_language(response, language)
        return response

    def test_public_pages_switch_both_ways_and_remember_the_language(self):
        login = reverse("login") + "?next=/team/"
        page = self.client.get(login, HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        self.assert_language(page, "am")
        self.assertContains(page, "ለ30 ቀናት በነፃ ይጀምሩ")
        self.assertContains(page, "English")
        self.assertNotContains(page, "Welcome back")
        self.assertRegex(str(page.context["form"]["username"].label), ETHIOPIC)
        self.assertContains(self.client.get(reverse("register")), "ሱቅዎን ይመዝግቡ")
        self.assertContains(self.switch("en", login), "Welcome back")
        self.assert_language(self.client.get(reverse("register")), "en")
        self.assertContains(self.switch("am", login), "ለ30 ቀናት በነፃ ይጀምሩ")

    def test_trial_is_the_public_signup_path_in_both_languages(self):
        for language, invitation in (
            ("am", "ለሱቅዎ መለያ ይክፈቱ።"),
            ("en", "Create an account for your shop."),
        ):
            with self.subTest(language=language):
                for page in (self.switch(language, reverse("landing")), self.client.get(reverse("login"))):
                    self.assertNotContains(page, 'href="/register/"')
                    self.assertContains(page, 'href="/demo/"')
                    self.assertContains(page, 'href="/trial/"')
                trial = self.client.get(reverse("trial"))
                self.assertContains(trial, invitation)
                self.assertContains(trial, reverse("privacy"))
                self.assertContains(trial, reverse("terms"))

    def test_auth_tagline_and_loading_feedback_follow_the_shop_language(self):
        for language, shop, tagline, loading, wait, stop in (
            ("en", "Your shop,", "in good order.", "Loading…", "Please wait…", "Stop waiting"),
            ("am", "ሱቅዎን", "በቀላሉ ያስተዳድሩ።", "በመጫን ላይ…", "እባክዎ ይጠብቁ…", "መጠበቅ አቁም"),
        ):
            self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
            for name in ("login", "register", "password_reset"):
                with self.subTest(language=language, page=name):
                    page = self.client.get(reverse(name))
                    self.assertContains(page, f"<p>{shop}<br><em>{tagline}</em></p>", html=True, count=1)
                    self.assertContains(page, f'data-loading="{loading}"', count=1)
                    self.assertContains(page, f'data-wait="{wait}"', count=1)
                    self.assertContains(page, f'data-stop="{stop}"', count=1)

    def test_amharic_form_labels_and_validation(self):
        url = reverse("register")
        page = self.switch("am", url)
        for field in page.context["form"]:
            with self.subTest(field=field.name):
                self.assertRegex(str(field.label), ETHIOPIC)
        invalid = self.client.post(url, {})
        self.assertRegex(str(invalid.context["form"].errors["shop_name"][0]), ETHIOPIC)

    def test_owner_switch_preserves_shop_data_and_translates_feedback(self):
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = Branch.objects.create(shop=shop, name="Bole Central")
        owner = User.objects.create_user(
            username="hana", full_name="Hana Taye", branch=branch, is_owner=True,
        )
        self.client.force_login(owner)
        team = reverse("team") + "?page=1"
        page = self.switch("am", team)
        self.assertNotContains(page, "Add member")
        for name in (shop.name, branch.name, owner.full_name):
            self.assertContains(page, name)
        saved = self.client.post(reverse("shop_edit"), {"name": shop.name}, follow=True)
        notice = str(list(saved.context["messages"])[0])
        self.assertRegex(notice, ETHIOPIC)
        self.assertContains(saved, notice)
        self.assertContains(self.switch("en", team), "Add member")

    def test_admin_pages_stay_english_without_changing_shop_preference(self):
        self.switch("am", reverse("login"))
        self.assert_language(self.client.get(reverse("admin:login")), "en")
        admin = User.objects.create_superuser(username="admin", full_name="Super Admin")
        self.client.force_login(admin)
        for name in ("admin:index", "admin:shops_shop_changelist", "admin:register_shop"):
            with self.subTest(name=name):
                page = self.client.get(reverse(name))
                self.assert_language(page, "en")
                self.assertContains(page, 'data-loading="Loading…"', count=1)
                self.assertContains(page, 'data-stop="Stop waiting"', count=1)
                self.assertNotContains(page, "አማርኛ")
                if name == "admin:register_shop":
                    self.assertContains(page, "Create and approve shop")
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "am")
        self.client.post(reverse("admin:logout"))
        self.assert_language(self.client.get(reverse("login")), "am")

    def test_unsupported_preference_falls_back_to_amharic(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "zz"
        self.assert_language(self.client.get(reverse("login")), "am")

    def test_language_change_requires_csrf_and_keeps_redirects_local(self):
        endpoint = reverse("set_language")
        data = {"language": "am", "next": "https://example.org/elsewhere"}
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post(endpoint, data).status_code, 403)
        response = self.client.post(endpoint, data)
        self.assertEqual(response.status_code, 302)
        self.assertRegex(response.url, r"^/(?!/)")

    def test_chosen_language_overrides_browser_preference(self):
        self.client = Client(HTTP_ACCEPT_LANGUAGE="am-ET,am;q=0.9,en;q=0.8")
        login = reverse("login")
        self.assert_language(self.client.get(login), "am")
        self.switch("en", login)
        self.assert_language(self.client.get(reverse("register")), "en")

    def test_amharic_password_and_branch_fields_for_shop_accounts(self):
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = Branch.objects.create(shop=shop, name="Main")
        owner = User.objects.create_user(
            username="sami", full_name="Sami Taye", branch=branch, is_owner=True,
        )
        self.client.force_login(owner)
        self.switch("am", reverse("dashboard"))
        for name in ("branch_add", "member_add", "profile", "password_change"):
            form = self.client.get(reverse(name)).context["form"]
            for field in form:
                with self.subTest(page=name, field=field.name):
                    self.assertRegex(str(field.label), ETHIOPIC)
        response = self.client.post(reverse("branch_add"), {"name": "main"})
        self.assertRegex(response.context["form"].errors["name"][0], ETHIOPIC)
        self.assertEqual(shop.branches.count(), 1)
