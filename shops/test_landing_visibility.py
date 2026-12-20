from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Feedback, LandingSettings, Shop, User


@override_settings(CUSTOMER_MODE=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LandingVisibilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("landing")
        cls.shop = Shop.objects.create(name="Private Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        cls.branch = cls.shop.branches.create(name="Private Branch")
        cls.owner = User.objects.create_user(
            username="private-owner", full_name="Private Owner", branch=cls.branch, is_owner=True,
        )

    def approve(self, author, message, display_name=""):
        entry = Feedback.objects.create(
            author=author, message=message, display_name=display_name, allow_public=True,
        )
        Feedback.objects.filter(pk=entry.pk).update(approved=True)
        return entry

    def assert_hidden(self, page):
        self.assertNotContains(page, 'id="usage-counts"')
        self.assertNotContains(page, 'data-stat=')
        self.assertNotContains(page, 'id="user-feedback"')
        self.assertNotContains(page, 'id="feedback-heading"')
        self.assertNotIn("counts", page.context)
        self.assertNotIn("testimonials", page.context)

    def test_missing_and_default_settings_hide_even_approved_feedback(self):
        entry = self.approve(self.owner, "A quote still under wraps", "Unpublished name")
        for configured in (False, True):
            if configured:
                LandingSettings.objects.create()
            with CaptureQueriesContext(connection) as queries:
                page = self.client.get(self.url, {"published": "1"})
            sql = " ".join(query["sql"] for query in queries)
            for model in (Shop, Branch, User, Feedback):
                self.assertNotIn(model._meta.db_table, sql)
            self.assert_hidden(page)
            self.assertNotContains(page, entry.message)
            self.assertNotContains(page, entry.display_name)
            self.assertEqual(LandingSettings.objects.exists(), configured)

    def test_one_switch_publishes_and_hides_all_counts_and_approved_quotes_together(self):
        self.shop.branches.create(name="Second")
        User.objects.create_user(username="staff", branch=self.branch)
        User.objects.create_user(username="staff2", branch=self.branch)
        entry = self.approve(self.owner, "An approved quote")
        visibility = LandingSettings.objects.create(published=True)
        page = self.client.get(self.url)
        totals = {"shops": 1, "branches": 2, "users": 3}
        self.assertEqual(page.context["counts"], totals)
        self.assertContains(page, 'id="usage-counts"')
        for key, value in totals.items():
            self.assertContains(page, f'data-stat="{key}"', count=1)
            self.assertContains(page, f"<dd>{value}</dd>")
        self.assertContains(page, entry.message)
        visibility.published = False
        visibility.save()
        page = self.client.get(self.url)
        self.assert_hidden(page)
        self.assertNotContains(page, entry.message)

    def test_totals_and_quotes_follow_shop_and_account_eligibility(self):
        LandingSettings.objects.create(published=True)
        self.shop.branches.create(name="Second")
        User.objects.create_superuser(username="platform")
        User.objects.create_user(username="staff", branch=self.branch)
        self.approve(self.owner, "Owner quote")
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        trial = Shop.objects.create(
            name="Trial", status=Shop.Status.ACTIVE, is_trial=True, expires_on=timezone.localdate(),
        )
        user = User.objects.create_user(username="trial", branch=trial.branches.create(name="Trial branch"))
        quote = self.approve(user, "On my last trial day")
        page = self.client.get(self.url)
        self.assertEqual(page.context["counts"], {"shops": 2, "branches": 3, "users": 2})
        self.assertNotContains(page, "Owner quote")
        self.assertContains(page, quote.message)
        yesterday = timezone.localdate() - timedelta(days=1)
        for change in (
            {"status": Shop.Status.PENDING}, {"status": Shop.Status.SUSPENDED}, {"status": Shop.Status.REJECTED},
            {"expires_on": None}, {"expires_on": yesterday}, {"expires_on": yesterday, "is_trial": False},
        ):
            with self.subTest(change=change):
                Shop.objects.filter(pk=trial.pk).update(**{"status": Shop.Status.ACTIVE, **change})
                page = self.client.get(self.url)
                self.assertEqual(page.context["counts"], {"shops": 1, "branches": 2, "users": 1})
                self.assertNotContains(page, quote.message)
                self.assertNotContains(page, 'id="user-feedback"')
        Shop.objects.filter(pk=self.shop.pk).update(status=Shop.Status.SUSPENDED)
        page = self.client.get(self.url)
        self.assertEqual(page.context["counts"], {"shops": 0, "branches": 0, "users": 0})
        self.assertContains(page, "<dd>0</dd>", count=3)

    def test_only_consented_approved_text_and_chosen_credit_are_public(self):
        LandingSettings.objects.create(published=True)
        Feedback.objects.create(author=self.owner, message="Private feedback")
        author = User.objects.create_user(username="never-publish-me", branch=self.branch)
        pending = Feedback.objects.create(author=author, message="Awaiting review", allow_public=True)
        page = self.client.get(self.url)
        self.assertContains(page, 'id="usage-counts"')
        self.assertNotContains(page, 'id="user-feedback"')
        quoted = User.objects.create_user(username="quoted-user", branch=self.branch, full_name="Hidden identity")
        text = {"message": "A <quick> win", "display_name": "A & B"}
        self.approve(quoted, **text)
        for language in ("am", "en"):
            self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
            page = self.client.get(self.url)
            self.assertContains(page, 'id="user-feedback"')
            self.assertContains(page, 'id="usage-counts"')
            self.assertContains(page, "A &lt;quick&gt; win")
            self.assertContains(page, "A &amp; B")
            self.assertNotContains(page, "A <quick> win")
            for private in ("Private feedback", pending.message, quoted.username, quoted.full_name,
                            str(quoted.pk), self.shop.name, self.branch.name):
                self.assertNotContains(page, private)
            self.assertEqual(list(page.context["testimonials"]), [text])
        Feedback.objects.filter(pk=pending.pk).update(approved=True)
        page = self.client.get(self.url)
        self.assertContains(page, pending.message)
        self.assertContains(page, "<figcaption>MEKES user</figcaption>", html=True)
        self.assertNotContains(page, author.username)

    def test_six_latest_quotes_only_appear_on_the_homepage(self):
        LandingSettings.objects.create(published=True)
        now = timezone.now()
        for i in range(7):
            author = User.objects.create_user(username=f"person{i}", branch=self.branch)
            entry = self.approve(author, f"Shop review {i}")
            Feedback.objects.filter(pk=entry.pk).update(updated_at=now - timedelta(hours=i))
        page = self.client.get(self.url)
        self.assertContains(page, "Shop review ", count=6)
        self.assertNotContains(page, "Shop review 6")
        for name in ("privacy", "terms"):
            policy = self.client.get(reverse(name))
            self.assert_hidden(policy)
            self.assertNotContains(policy, "Shop review ")
