from datetime import date, datetime, timezone

from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse

from .ethiopian import format_date
from .models import Branch, Shop, User


class AdminCalendarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        cls.branch = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.owner = User.objects.create_user(username="hana", branch=cls.branch, is_owner=True)
        cls.admin = User.objects.create_superuser(username="platform")
        cls.edit = reverse("admin:shops_shop_change", args=[cls.shop.pk])
        cls.data = {"name": cls.shop.name, "status": cls.shop.status, "plan": cls.shop.plan, "_save": "Save"}

    def setUp(self):
        self.client.force_login(self.admin)

    def test_ethiopian_expiry_round_trip_and_session_revocation(self):
        data = {**self.data, "expires_on": "01/01/2017"}
        self.assertEqual(self.client.post(self.edit, data).status_code, 302)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.expires_on, date(2024, 9, 11))
        page = self.client.get(self.edit, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, 'value="01/01/2017"')
        self.assertContains(page, "Ethiopian calendar")
        self.assertContains(page, "shops/calendar.js")
        self.assertContains(page, "shops/calendar.css")
        self.assertNotContains(page, "2024-09-11")
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.session_version, 1)
        self.assertEqual(self.client.post(self.edit, data).status_code, 302)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.session_version, 1)
        self.assertEqual(self.client.post(self.edit, {**data, "expires_on": ""}).status_code, 302)
        self.shop.refresh_from_db()
        self.assertIsNone(self.shop.expires_on)

    def test_last_month_validation_and_license_preview(self):
        invalid = self.client.post(self.edit, {**self.data, "expires_on": "06/13/2016"})
        self.assertIn("expires_on", invalid.context["adminform"].form.errors)
        self.shop.refresh_from_db()
        self.assertIsNone(self.shop.expires_on)
        self.assertEqual(self.client.post(self.edit, {**self.data, "expires_on": "06/13/2015"}).status_code, 302)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.expires_on, date(2023, 9, 11))
        for path in (
            reverse("admin:shops_shop_changelist"),
            reverse("admin:shops_shop_license", args=[self.shop.pk]),
        ):
            page = self.client.get(path, HTTP_ACCEPT_LANGUAGE="am")
            self.assertEqual(page.headers["Content-Language"], "en")
            self.assertContains(page, format_date(self.shop.expires_on))
            self.assertNotContains(page, "2023-09-11")

    def test_expiry_sort_uses_actual_dates_instead_of_month_names(self):
        self.shop.expires_on = date(2024, 9, 11)
        self.shop.save()
        later = Shop.objects.create(name="Cotton Studio", expires_on=date(2024, 11, 10))
        path = reverse("admin:shops_shop_changelist")
        column = self.client.get(path).context["cl"].list_display.index("expiry_date")
        page = self.client.get(path, {"o": column})
        self.assertEqual(list(page.context["cl"].result_list), [self.shop, later])

    def test_readonly_dates_and_history_use_addis_ababa_time(self):
        instant = datetime(2024, 9, 10, 21, 15, tzinfo=timezone.utc)
        local_label = f"{format_date(date(2024, 9, 11))} · 00:15"
        Shop.objects.filter(pk=self.shop.pk).update(created_at=instant)
        Branch.objects.filter(pk=self.branch.pk).update(created_at=instant)
        User.objects.filter(pk=self.owner.pk).update(last_login=instant, date_joined=instant)
        self.assertEqual(self.client.post(self.edit, {**self.data, "name": "Silk House"}).status_code, 302)
        LogEntry.objects.filter(object_id=str(self.shop.pk)).update(action_time=instant)
        for path, count in (
            (self.edit, 1),
            (reverse("admin:shops_shop_changelist"), 1),
            (reverse("admin:shops_shop_history", args=[self.shop.pk]), 1),
            (reverse("admin:shops_branch_change", args=[self.branch.pk]), 1),
            (reverse("admin:shops_user_change", args=[self.owner.pk]), 2),
        ):
            with self.subTest(path=path):
                self.assertContains(self.client.get(path), local_label, count=count)
