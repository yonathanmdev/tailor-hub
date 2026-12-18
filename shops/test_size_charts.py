from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Measurement, Shop, SizeChart, User


class SizeChartTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE)
        branch = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.owner = User.objects.create_user(username="hana", branch=branch, is_owner=True)
        cls.staff = User.objects.create_user(username="abel", branch=branch)
        cls.chart = cls.shop.size_charts.create(
            garment="shirt", size="M", unit="in", sizes={"chest": "38.25", "sleeve": "24"},
        )
        cls.list_url = reverse("size_charts")
        cls.add = reverse("size_chart_add")
        cls.edit = reverse("size_chart_edit", args=[cls.chart.pk])
        cls.delete = reverse("size_chart_delete", args=[cls.chart.pk])
        cls.data = {"garment": "shirt", "size": "S", "unit": "cm", "chest": "89.5"}

    def setUp(self):
        self.client.force_login(self.owner)

    def test_owner_can_add_view_and_update_sizes(self):
        self.assertContains(self.client.get(reverse("shop_edit")), self.list_url)
        self.assertNotContains(self.client.get(reverse("profile")), self.list_url)
        self.assertContains(self.client.get(self.list_url), self.add)
        form_page = self.client.get(self.add)
        for name in Measurement.SIZE_FIELDS:
            self.assertContains(form_page, f'name="{name}"', count=1)
        self.assertRedirects(self.client.post(self.add, self.data), self.list_url)
        small = self.shop.size_charts.get(size="S")
        self.assertEqual(small.sizes, {"chest": "89.5"})
        page = self.client.get(self.list_url)
        self.assertEqual(page.context["charts"], [small, self.chart])
        self.assertContains(page, self.edit)
        self.assertContains(page, "38.25 in")
        form = self.client.get(self.edit).context["form"]
        self.assertEqual(form["unit"].value(), "in")
        self.assertEqual(form["chest"].value(), "38.25")
        data = {**self.data, "size": "M", "chest": "999.99", "neck": "0.01"}
        self.assertRedirects(self.client.post(self.edit, data), self.list_url)
        self.chart.refresh_from_db()
        self.assertEqual(self.chart.unit, "cm")
        self.assertEqual(self.chart.sizes, {"chest": "999.99", "neck": "0.01"})

    def test_form_rejects_invalid_or_missing_values(self):
        for name, value in (
            ("garment", "unknown"), ("size", ""), ("size", "XXX"), ("unit", "m"),
            ("chest", ""), ("chest", "0"), ("chest", "-1"), ("chest", "1000"),
            ("chest", "1.234"), ("chest", "NaN"), ("inseam", "-1"),
        ):
            with self.subTest(name=name, value=value):
                page = self.client.post(self.add, {**self.data, name: value})
                expected = "__all__" if name == "chest" and not value else name
                self.assertEqual(list(page.context["form"].errors), [expected])
        self.assertEqual(SizeChart.objects.count(), 1)

    def test_unique_size_per_garment_even_when_changing_units_or_editing(self):
        duplicate = {**self.data, "size": "M"}
        self.assertIn("size", self.client.post(self.add, duplicate).context["form"].errors)
        self.assertRedirects(self.client.post(self.add, {**duplicate, "garment": "dress"}), self.list_url)
        conflict = self.client.post(self.edit, {**duplicate, "garment": "dress"})
        self.assertIn("size", conflict.context["form"].errors)
        self.chart.refresh_from_db()
        self.assertEqual(self.chart.garment, "shirt")
        self.assertEqual(self.chart.sizes["chest"], "38.25")

    def test_shop_scopes_list_creation_edit_and_deletion(self):
        other = Shop.objects.create(name="Cotton House")
        foreign = other.size_charts.create(garment="shirt", size="S", sizes={"chest": "90"})
        self.assertNotContains(self.client.get(self.list_url), str(foreign.pk))
        forged = {**self.data, "shop": other.pk, "sizes": '{"waist": "0"}'}
        self.assertRedirects(self.client.post(self.add, forged), self.list_url)
        self.assertEqual(self.shop.size_charts.get(size="S").sizes, {"chest": "89.5"})
        edit = reverse("size_chart_edit", args=[foreign.pk])
        delete = reverse("size_chart_delete", args=[foreign.pk])
        self.assertEqual(self.client.get(edit).status_code, 404)
        self.assertEqual(self.client.post(edit, self.data).status_code, 404)
        self.assertEqual(self.client.post(delete, {"confirm": "1"}).status_code, 404)
        self.assertEqual(other.size_charts.get().sizes, {"chest": "90"})

    def test_delete_requires_confirmation_and_post(self):
        page = self.client.get(self.edit)
        self.assertContains(page, self.delete)
        self.assertContains(page, 'name="confirm" value="1"')
        self.assertEqual(self.client.get(self.delete).status_code, 405)
        self.assertEqual(self.client.post(self.delete).status_code, 400)
        self.assertTrue(self.shop.size_charts.exists())
        self.assertRedirects(self.client.post(self.delete, {"confirm": "1"}), self.list_url)
        self.assertFalse(self.shop.size_charts.exists())

    def test_only_owners_can_manage_charts(self):
        admin = User.objects.create_superuser(username="admin")
        for user in (self.staff, admin):
            self.client.force_login(user)
            for url in (self.list_url, self.add, self.edit):
                self.assertEqual(self.client.get(url).status_code, 403)
            for url in (self.add, self.edit, self.delete):
                self.assertEqual(self.client.post(url, {**self.data, "confirm": "1"}).status_code, 403)

    def test_csrf_and_subscription_checks_apply_to_charts(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        for url in (self.add, self.edit, self.delete):
            self.assertEqual(browser.post(url, self.data).status_code, 403)
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        for page in (self.client.get(self.list_url), self.client.post(self.delete, {"confirm": "1"})):
            self.assertIn(reverse("login"), page.url)
        self.assertTrue(self.shop.size_charts.exists())

    def test_amharic_chart_editor_and_validation(self):
        data = {**self.data, "size": "unknown", "chest": "-1"}
        page = self.client.post(self.add, data, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "የልኬት ሰንጠረዦች")
        for name in ("size", "chest"):
            self.assertRegex(str(page.context["form"].errors[name]), r"[\u1200-\u137f]")
