from datetime import timedelta

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Feedback, Shop, User


@override_settings(CUSTOMER_MODE=False, LANGUAGE_CODE="en",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class FeedbackTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        shop = Shop.objects.create(name="Studio", status=Shop.Status.ACTIVE)
        branch = shop.branches.create(name="Main")
        cls.owner = User.objects.create_user(username="owner", branch=branch, is_owner=True)
        cls.staff = User.objects.create_user(username="staff", branch=branch)
        cls.admin = User.objects.create_superuser(username="platform")
        cls.url = reverse("feedback")
        cls.data = {"message": "I like the calendar.", "allow_public": "on", "display_name": "Selam"}

    def setUp(self):
        self.client.force_login(self.staff)

    def test_profile_link_private_default_and_language_switch(self):
        self.assertContains(self.client.get(reverse("profile")), f'href="{self.url}"')
        page = self.client.get(self.url)
        self.assertContains(page, "Send feedback")
        self.assertFalse(page.context["form"]["allow_public"].value())
        self.client.post(reverse("set_language"), {"language": "am"})
        self.assertContains(self.client.get(reverse("profile")), "አስተያየት")
        self.assertContains(self.client.get(self.url), "አስተያየት ይላኩ")
        saved = self.client.post(self.url, {"message": "ቀጠሮ ለመያዝ ተመችቶኛል።"}, follow=True)
        self.assertContains(saved, "አስተያየትዎ ተቀምጧል")
        row = Feedback.objects.get()
        self.assertEqual(row.author, self.staff)
        self.assertFalse(row.allow_public)
        self.assertFalse(row.approved)
        self.assertEqual(row.display_name, "")

    def test_opt_in_and_edits_need_approval_and_permission_can_be_withdrawn(self):
        self.assertRedirects(self.client.post(self.url, self.data), self.url)
        row = Feedback.objects.get()
        self.assertTrue(row.allow_public)
        self.assertFalse(row.approved)
        self.assertEqual(row.display_name, "Selam")
        Feedback.objects.filter(pk=row.pk).update(approved=True)
        self.client.post(self.url, self.data)
        row.refresh_from_db()
        self.assertTrue(row.approved)  # Saving an unchanged form is harmless.
        for change in ({"display_name": ""}, {"message": "I like today's reminders."}):
            with self.subTest(change=change):
                Feedback.objects.filter(pk=row.pk).update(approved=True)
                current = {**self.data, "display_name": "", **change}
                self.client.post(self.url, current)
                row.refresh_from_db()
                self.assertFalse(row.approved)
                self.assertTrue(row.allow_public)
                self.assertEqual(row.display_name, "")
                self.assertEqual(row.message, current["message"])
        Feedback.objects.filter(pk=row.pk).update(approved=True)
        self.client.post(self.url, {"message": row.message, "display_name": "Unused"})
        row.refresh_from_db()
        self.assertFalse(row.approved)
        self.assertFalse(row.allow_public)
        self.assertEqual(row.display_name, "")
        self.assertEqual(Feedback.objects.count(), 1)

    def test_entry_is_personal_and_an_owner_cannot_submit_or_delete_for_staff(self):
        self.client.post(self.url, self.data)
        staff_entry = Feedback.objects.get()
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(self.url), staff_entry.message)
        spoof = {"author": self.staff.pk, "approved": "on", "id": staff_entry.pk}
        self.client.post(self.url, {**spoof, "message": "Owner note", "allow_public": "on"})
        owner_entry = Feedback.objects.get(author=self.owner)
        self.assertFalse(owner_entry.approved)
        self.assertEqual(owner_entry.message, "Owner note")
        self.assertEqual(self.client.post(self.url, {"action": "delete"}).status_code, 400)
        self.assertEqual(Feedback.objects.count(), 2)
        removed = self.client.post(self.url, {**spoof, "action": "delete", "confirm": "1"})
        self.assertRedirects(removed, self.url)
        self.assertEqual(Feedback.objects.get(), staff_entry)

    def test_invalid_input_does_not_change_saved_feedback_or_enable_publication(self):
        self.client.post(self.url, {**self.data, "allow_public": "0", "approved": "on"})
        saved = Feedback.objects.get()
        self.assertFalse(saved.allow_public)
        self.assertEqual(saved.display_name, "")
        for field, value in (("message", "  "), ("message", "x" * 501), ("display_name", "x" * 61)):
            with self.subTest(field=field):
                result = self.client.post(self.url, {**self.data, field: value})
                self.assertIn(field, result.context["form"].errors)
        saved.refresh_from_db()
        self.assertFalse(saved.allow_public)
        self.assertEqual(saved.message, self.data["message"])

    def test_requires_authorized_active_shop_user_and_csrf(self):
        self.assertRedirects(Client().get(self.url), reverse("login") + "?next=" + self.url,
                             fetch_redirect_response=False)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.staff)
        self.assertEqual(protected.post(self.url, self.data).status_code, 403)
        self.assertEqual(self.client.put(self.url, {}).status_code, 405)
        with self.settings(CUSTOMER_MODE=True, ROOT_URLCONF="shops.test_activation"):
            self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.client.force_login(self.staff)
        Shop.objects.filter(pk=self.staff.shop.pk).update(expires_on=timezone.localdate() - timedelta(days=1))
        self.assertIn(reverse("login"), self.client.post(self.url, self.data).url)
        self.assertFalse(Feedback.objects.exists())
