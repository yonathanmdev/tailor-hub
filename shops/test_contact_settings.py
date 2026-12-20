from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import PublicContact, Shop, User


@override_settings(CUSTOMER_MODE=False, PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PublicContactTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("admin:public_contact")
        cls.admin = User.objects.create_superuser(username="platform")
        cls.details = {
            "phone": "+251 911 234 567", "telegram": "@Mekes_Support", "whatsapp": "0711 123 456",
            "email": "hello+mekes@example.com",
        }

    def test_admin_can_publish_edit_and_clear_contacts_without_creating_a_shop(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("set_language"), {"language": "am"})
        self.assertContains(self.client.get(reverse("admin:index")), f'href="{self.url}"')
        page = self.client.get(self.url)
        self.assertContains(page, "Anyone visiting MEKES can see these details")
        self.assertEqual(page.headers["Content-Language"], "en")
        self.assertFalse(PublicContact.objects.exists())
        self.assertRedirects(self.client.post(self.url, self.details), self.url)
        contact = PublicContact.objects.get()
        self.assertTrue(contact.has_contacts)
        self.assertEqual(contact.phone_url, "tel:+251911234567")
        self.assertEqual(contact.telegram, "Mekes_Support")
        self.assertEqual(contact.telegram_url, "https://t.me/Mekes_Support")
        self.assertEqual(contact.whatsapp_url, "https://wa.me/251711123456")
        self.assertEqual(contact.email_url, "mailto:hello+mekes@example.com")
        self.assertContains(self.client.get(self.url), 'value="Mekes_Support"')
        self.assertRedirects(self.client.post(self.url, {
            "phone": "0911-234-567", "telegram": "A", "whatsapp": "+1 (212) 555-0141",
        }), self.url)
        contact.refresh_from_db()
        self.assertEqual(contact.phone_url, "tel:0911234567")
        self.assertEqual(contact.telegram_url, "https://t.me/A")
        self.assertEqual(contact.whatsapp_url, "https://wa.me/12125550141")
        self.assertEqual(contact.email_url, "")
        self.assertRedirects(self.client.post(self.url, {}), self.url)
        self.assertEqual(PublicContact.objects.count(), 1)
        contact.refresh_from_db()
        self.assertFalse(contact.has_contacts)
        self.assertFalse(any([contact.phone_url, contact.telegram_url, contact.whatsapp_url, contact.email_url]))
        self.assertFalse(Shop.objects.exists())

    def test_rejects_invalid_contacts_and_preserves_the_previous_settings(self):
        self.client.force_login(self.admin)
        original = PublicContact.objects.create(**self.details)
        for field, samples in (
            ("telegram", ["@", "5test", "https://t.me/test", "test?start=abc", "X" * 33]),
            ("phone", ["1-----2", "tel:12345678", "+012345678", "1" * 16]),
            ("whatsapp", ["0111234567", "09 123", "1234567#pre", "1" * 16]),
            ("email", ["me@localhost", "a?cc=foo@example.com", "a@example.com\nbcc:b@example.com"]),
        ):
            for value in samples:
                with self.subTest(field=field, value=value):
                    page = self.client.post(self.url, {field: value})
                    self.assertIn(field, page.context["form"].errors)
                    with self.assertRaises(ValidationError):
                        PublicContact(**{field: value}).save()
        current = PublicContact.objects.get()
        for field in self.details:
            self.assertEqual(getattr(current, field), getattr(original, field))

    def test_database_enforces_a_single_contact_profile(self):
        PublicContact.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PublicContact.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            PublicContact.objects.bulk_create([PublicContact(id=uuid4())])

    def test_only_a_super_admin_with_csrf_can_publish(self):
        shop = Shop.objects.create(name="Studio", status=Shop.Status.ACTIVE)
        branch = shop.branches.create(name="Main")
        owner = User.objects.create_user(username="shop", branch=branch, is_owner=True)
        employee = User.objects.create_user(username="employee", branch=branch, is_staff=True)
        for account in (None, owner, employee):
            with self.subTest(account=account):
                browser = Client()
                if account:
                    browser.force_login(account)
                for response in (browser.get(self.url), browser.post(self.url, self.details)):
                    self.assertTrue(response.url.startswith(reverse("admin:login")))
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.admin)
        self.assertEqual(browser.post(self.url, self.details).status_code, 403)
        self.assertFalse(PublicContact.objects.exists())

    def test_only_published_details_appear_and_changes_are_immediate(self):
        self.client.force_login(self.admin)
        visitor = Client()
        Shop.objects.create(name="Private shop", phone="0999999999")
        for route in ("landing", "privacy", "terms"):
            page = visitor.get(reverse(route))
            self.assertNotContains(page, "#contact")
            self.assertNotContains(page, "0999999999")
            self.assertNotContains(page, "Private shop")
        self.assertFalse(PublicContact.objects.exists())
        self.client.post(self.url, self.details)
        for language, label in (("am", "ያግኙን"), ("en", "Contact us")):
            visitor.post(reverse("set_language"), {"language": language})
            for route in ("landing", "privacy", "terms"):
                with self.subTest(language=language, route=route):
                    page = visitor.get(reverse(route))
                    self.assertContains(page, 'href="#contact"', count=2)
                    self.assertContains(page, 'id="contact"', count=1)
                    self.assertContains(page, label)
                    self.assertContains(page, 'href="tel:+251911234567"', count=1)
                    self.assertContains(page, 'href="https://t.me/Mekes_Support"', count=1)
                    self.assertContains(page, 'href="https://wa.me/251711123456"', count=1)
                    self.assertContains(page, 'href="mailto:hello+mekes@example.com"', count=1)
                    self.assertNotContains(page, "0999999999")
        self.client.post(self.url, {"telegram": "NewContact"})
        updated = visitor.get(reverse("landing"))
        self.assertContains(updated, 'href="https://t.me/NewContact"')
        for old in ("Mekes_Support", "tel:", "mailto:", "wa.me/"):
            self.assertNotContains(updated, old)
        self.client.post(self.url, {})
        self.assertNotContains(visitor.get(reverse("landing")), "#contact")

    def test_footer_and_policy_pages_are_available_in_both_languages(self):
        PublicContact.objects.create(telegram="PublicContact")
        for language, privacy, terms in (("am", "የግላዊነት ፖሊሲ", "የአጠቃቀም ደንብ"),
                                          ("en", "Privacy policy", "Terms of use")):
            self.client.post(reverse("set_language"), {"language": language})
            page = self.client.get(reverse("landing"))
            header, rest = page.text.split("</header>")
            footer = rest.split("<footer")[1]
            self.assertIn('href="/login/"', header)
            self.assertIn('href="#contact"', header)
            self.assertIn('href="#contact"', footer)
            self.assertIn("© ", footer)
            self.assertNotIn('href="/login/"', footer)
            self.assertNotIn('href="/register/"', footer)
            for name, title in (("privacy", privacy), ("terms", terms)):
                self.assertIn(f'href="{reverse(name)}"', footer)
                policy = self.client.get(reverse(name))
                self.assertContains(policy, f"<h1>{title}</h1>", html=True)
                self.assertContains(policy, "https://t.me/PublicContact")
                self.assertEqual(self.client.post(reverse(name)).status_code, 405)
        self.client.force_login(self.admin)
        for name in ("privacy", "terms"):
            page = self.client.get(reverse(name))
            self.assertContains(page, 'href="/dashboard/"')
            self.assertContains(page, 'id="contact"')
