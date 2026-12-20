from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import Feedback, LandingSettings, Shop, User


@override_settings(CUSTOMER_MODE=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LandingAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="platform")
        shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = shop.branches.create(name="Bole")
        cls.owner = User.objects.create_user(username="owner", branch=branch, is_owner=True)
        cls.staff = User.objects.create_user(username="staff", branch=branch, is_staff=True)
        cls.entry = Feedback.objects.create(
            author=cls.owner, message="Orders are easy", display_name="A tailor", allow_public=True,
        )
        cls.private = Feedback.objects.create(author=cls.staff, message="A private note")
        cls.settings_url = reverse("admin:landing_settings")
        cls.list_url = reverse("admin:shops_feedback_changelist")
        cls.edit_url = reverse("admin:shops_feedback_change", args=[cls.entry.pk])

    def setUp(self):
        self.client.force_login(self.admin)

    def test_super_admin_can_preview_and_publish_everything_from_the_dashboard(self):
        home = self.client.get(reverse("admin:index"))
        self.assertContains(home, f'action="{self.settings_url}"')
        self.assertContains(home, self.list_url + "?review=pending")
        self.assertContains(home, "Feedback awaiting review <strong>(1)</strong>")
        self.assertEqual(home.headers["Content-Language"], "en")
        self.assertEqual(home.context["landing_counts"], {"shops": 1, "branches": 1, "users": 2})
        self.assertContains(home, 'name="publication"', count=1)
        self.assertContains(home, "Publish counts and feedback")
        self.assertNotContains(home, self.private.message)
        self.assertNotContains(home, self.entry.message)
        self.assertRedirects(self.client.get(self.settings_url), reverse("admin:index"))
        self.assertFalse(LandingSettings.objects.exists())
        browser = Client()
        Feedback.objects.filter(pk=self.entry.pk).update(approved=True)
        for data in ({}, {"show_branches": "on"}, {"publication": ["publish", "hide"]}):
            self.assertEqual(self.client.post(self.settings_url, data).status_code, 400)
        self.assertFalse(LandingSettings.objects.exists())
        published = self.client.post(self.settings_url, {"publication": "publish"}, follow=True)
        self.assertRedirects(published, reverse("admin:index"))
        self.assertContains(published, "Hide counts and feedback")
        page = browser.get("/")
        self.assertEqual(page.context["counts"], {"shops": 1, "branches": 1, "users": 2})
        self.assertContains(page, self.entry.message)
        self.assertNotContains(page, self.private.message)
        self.client.post(self.settings_url, {"publication": "hide"})
        self.assertFalse(LandingSettings.objects.get().published)
        page = browser.get("/")
        self.assertNotIn("counts", page.context)
        self.assertNotContains(page, self.entry.message)
        self.assertTrue(Feedback.objects.get(pk=self.entry.pk).approved)

    def test_only_super_admin_with_csrf_can_manage_moderation_and_visibility(self):
        for account in (None, self.owner, self.staff):
            client = Client()
            if account:
                client.force_login(account)
            for url in (self.settings_url, self.list_url, self.edit_url):
                self.assertTrue(client.get(url).url.startswith(reverse("admin:login")))
                self.assertTrue(client.post(url, {"publication": "publish"}).url.startswith(reverse("admin:login")))
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        for url in (self.settings_url, self.list_url, self.edit_url):
            self.assertEqual(client.post(url, {}).status_code, 403)
        self.assertFalse(LandingSettings.objects.exists())
        self.assertFalse(Feedback.objects.filter(approved=True).exists())

    def test_detail_approval_changes_only_the_authorized_flag(self):
        page = self.client.get(self.edit_url)
        self.assertContains(page, self.entry.message)
        for name in ("author", "message", "allow_public", "display_name"):
            self.assertNotContains(page, f'name="{name}"')
        self.assertRedirects(self.client.post(self.edit_url, {
            "approved": "on", "reviewed_at": self.entry.updated_at.isoformat(), "author": self.staff.pk,
            "message": "Changed", "display_name": "Changed", "_save": "Save",
        }), self.list_url)
        saved = Feedback.objects.get(pk=self.entry.pk)
        self.assertTrue(saved.approved)
        for name in ("author_id", "message", "allow_public", "display_name", "updated_at"):
            self.assertEqual(getattr(saved, name), getattr(self.entry, name))
        self.assertContains(self.client.get(reverse("admin:index")), self.entry.message)
        visitor = Client()
        self.assertNotContains(visitor.get("/"), self.entry.message)
        self.client.post(self.settings_url, {"publication": "publish"})
        self.assertContains(visitor.get("/"), self.entry.message)
        self.client.post(self.edit_url, {"reviewed_at": saved.updated_at.isoformat(), "_save": "Save"})
        self.assertNotContains(visitor.get("/"), self.entry.message)

    def test_no_creation_private_approval_or_stale_approval(self):
        self.assertEqual(self.client.get(reverse("admin:shops_feedback_add")).status_code, 403)
        private = reverse("admin:shops_feedback_change", args=[self.private.pk])
        self.assertContains(self.client.get(private), self.private.message)
        self.assertNotContains(self.client.get(private), 'name="approved"')
        self.assertEqual(self.client.post(private, {"approved": "on", "allow_public": "on"}).status_code, 403)
        data = {"approved": "on", "reviewed_at": self.entry.updated_at.isoformat()}
        self.entry.message = "Edited after review"
        self.entry.save()
        self.assertContains(self.client.post(self.edit_url, data), "This feedback has changed")
        self.assertFalse(Feedback.objects.filter(approved=True).exists())

    def test_actions_review_only_current_consented_versions(self):
        pending = self.client.get(self.list_url, {"review": "pending"})
        self.assertContains(pending, self.entry.message)
        self.assertNotContains(pending, self.private.message)
        self.assertContains(pending, f'name="reviewed_{self.entry.pk}" value="{self.entry.updated_at.isoformat()}"')
        self.assertContains(self.client.get(self.list_url, {"review": "private"}), self.private.message)
        data = {
            "action": "approve_feedback", "index": 0, "_selected_action": [self.entry.pk, self.private.pk],
            f"reviewed_{self.entry.pk}": self.entry.updated_at.isoformat(),
            f"reviewed_{self.private.pk}": self.private.updated_at.isoformat(),
        }
        self.entry.message = "A different comment"
        self.entry.save()
        self.client.post(self.list_url, data)
        self.assertFalse(Feedback.objects.filter(approved=True).exists())
        data[f"reviewed_{self.entry.pk}"] = self.entry.updated_at.isoformat()
        self.client.post(self.list_url, data)
        self.assertEqual(list(Feedback.objects.filter(approved=True)), [self.entry])
        approved = self.client.get(self.list_url, {"review": "approved", "q": "Silk Studio"})
        self.assertContains(approved, self.entry.message)
        self.assertNotContains(approved, self.private.message)
        self.client.post(self.list_url, {**data, "action": "hide_feedback"})
        self.assertFalse(Feedback.objects.filter(approved=True).exists())
