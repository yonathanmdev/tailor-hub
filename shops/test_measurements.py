from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import json_script

from .models import Branch, Customer, Measurement, Order, Shop, SizeChart, User


class MeasurementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Taye", branch=cls.main, is_owner=True,
        )
        cls.staff = User.objects.create_user(username="abel", full_name="Abel Kassa", branch=cls.second)
        cls.customer = Customer.objects.create(branch=cls.second, full_name="Liya Desta", created_by=cls.staff)
        cls.record = Measurement.objects.create(
            customer=cls.customer, created_by=cls.staff, measured_on=cls.today - timedelta(days=2),
            garment="shirt", unit="in", chest=Decimal("38.25"), sleeve=Decimal("23.50"), notes="Test fitting",
        )
        cls.history = reverse("customer_detail", args=[cls.customer.pk])
        cls.data = {"garment": "dress", "unit": "cm", "measured_on": cls.today, "waist": "79.25"}

    def setUp(self):
        self.client.force_login(self.owner)

    def url(self, action, customer=None, record=None):
        args = [(customer or self.customer).pk]
        if action != "add":
            args.append((record or self.record).pk)
        return reverse("measurement_" + action, args=args)

    def test_add_saves_a_separate_record_and_escapes_notes(self):
        data = {**self.data, "notes": "<b>Fit check</b>", "hips": "98", "length": "121.5"}
        self.assertContains(self.client.get(self.history), self.url("add"))
        response = self.client.post(self.url("add"), data)
        saved = self.customer.measurements.exclude(pk=self.record.pk).get()
        self.assertRedirects(response, self.url("detail", record=saved))
        self.assertIsInstance(saved.pk, UUID)
        self.assertEqual(saved.created_by, self.owner)
        self.assertEqual(saved.measured_on, self.today)
        self.assertEqual(saved.waist, Decimal("79.25"))
        self.assertIsNone(saved.chest)
        page = self.client.get(self.url("detail", record=saved))
        self.assertContains(page, "79.25")
        self.assertContains(page, "&lt;b&gt;Fit check&lt;/b&gt;")
        self.assertNotContains(page, data["notes"])
        self.assertEqual(list(self.client.get(self.history).context["page"]), [saved, self.record])

    def test_garments_offer_relevant_fields_and_share_the_form_configuration(self):
        fields = Measurement.GARMENT_FIELDS
        self.assertCountEqual(fields, Measurement.Garment.values)
        for names in fields.values():
            self.assertTrue(set(names) <= set(Measurement.SIZE_FIELDS))
        self.assertIn("sleeve", fields["shirt"])
        self.assertNotIn("inseam", fields["shirt"])
        self.assertIn("inseam", fields["trousers"])
        self.assertNotIn("sleeve", fields["trousers"])
        self.assertCountEqual(fields["other"], Measurement.SIZE_FIELDS)
        self.assertContains(self.client.get(self.url("add")), json_script(fields, "garment-fields"))

    def test_staff_only_receive_and_use_sizes_for_their_shop_and_garment(self):
        self.client.force_login(self.staff)
        other = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        SizeChart.objects.create(shop=other, garment="dress", size="L", unit="cm", sizes={"waist": "87.67"})
        SizeChart.objects.create(shop=self.shop, garment="shirt", size="S", unit="cm", sizes={"neck": "38"})
        SizeChart.objects.create(
            shop=self.shop, garment="dress", size="M", unit="cm", sizes={"waist": "79.13", "hips": "96"},
        )
        page = self.client.get(self.url("add"))
        self.assertContains(page, "79.13")
        self.assertNotContains(page, "87.67")
        for size in ("L", "S", "XS"):
            with self.subTest(size=size):
                response = self.client.post(self.url("add"), {**self.data, "standard_size": size})
                self.assertEqual(response.status_code, 200)
                self.assertIn("standard_size", response.context["form"].errors)
        self.assertEqual(self.customer.measurements.count(), 1)

        # After applying a chart, the tailor can adjust or clear individual values.
        response = self.client.post(self.url("add"), {**self.data, "standard_size": "M", "fit": "regular"})
        saved = self.customer.measurements.exclude(pk=self.record.pk).get()
        self.assertRedirects(response, self.url("detail", record=saved))
        self.assertEqual(saved.standard_size, "M")
        self.assertEqual(saved.waist, Decimal("79.25"))
        self.assertIsNone(saved.hips)
        form = self.client.get(self.url("add"), {"copy": saved.pk}).context["form"]
        self.assertEqual(form["standard_size"].value(), "M")
        self.assertEqual(form["fit"].value(), "regular")

    def test_retired_size_can_be_kept_on_its_original_garment_only(self):
        self.record.standard_size = "XL"
        self.record.save()
        data = {**self.data, "standard_size": "XL"}
        response = self.client.post(self.url("edit"), data)
        self.assertIn("standard_size", response.context["form"].errors)
        response = self.client.post(self.url("edit"), {**data, "garment": "shirt"})
        self.assertRedirects(response, self.url("detail"))
        self.record.refresh_from_db()
        self.assertEqual(self.record.standard_size, "XL")
        self.assertEqual(self.record.waist, Decimal("79.25"))

    def test_chart_preview_converts_without_saving_or_losing_manual_entries(self):
        chart = self.shop.size_charts.create(
            garment="shirt", size="L", unit="in", sizes={"chest": "38.25", "sleeve": "24"},
        )
        data = {
            **self.data, "garment": "shirt", "standard_size": "L", "apply_size": "1",
            "custom_name": "Pocket width", "custom_value": "15.25",
        }
        response = self.client.post(self.url("add"), data)
        form = response.context["form"]
        self.assertFalse(form.errors)
        self.assertEqual(form["chest"].value(), "97.16")
        self.assertEqual(form["sleeve"].value(), "60.96")
        self.assertEqual(form["waist"].value(), "79.25")
        self.assertEqual(response.context["custom_rows"], [{"name": "Pocket width", "value": "15.25"}])
        chart.sizes = {"chest": "999.99"}
        chart.save()
        for size in ("L", "S", ""):
            invalid = self.client.post(self.url("add"), {**data, "standard_size": size})
            self.assertIn("standard_size", invalid.context["form"].errors)
        self.assertEqual(self.customer.measurements.count(), 1)

    def test_custom_only_fitting_can_be_copied_and_edited_independently(self):
        data = {
            **self.data, "waist": "", "fit": "loose",
            "custom_name": ["Pocket width", "የቀበቶ ስፋት", ""], "custom_value": ["15.25", "4.75", ""],
        }
        response = self.client.post(self.url("add"), data)
        original = self.customer.measurements.exclude(pk=self.record.pk).get()
        self.assertRedirects(response, self.url("detail", record=original))
        self.assertEqual(original.custom_sizes, {"Pocket width": "15.25", "የቀበቶ ስፋት": "4.75"})
        self.assertContains(self.client.get(self.history), "Pocket width")

        copy_url = self.url("add") + f"?copy={original.pk}"
        for url in (copy_url, self.url("edit", record=original)):
            page = self.client.get(url)
            rows = page.context["custom_rows"]
            self.assertEqual({row["name"]: row["value"] for row in rows if row["name"]}, original.custom_sizes)
        self.assertEqual(self.client.post(copy_url, data).status_code, 302)
        copy = self.customer.measurements.exclude(pk__in=[original.pk, self.record.pk]).get()
        self.assertEqual(copy.custom_sizes, original.custom_sizes)
        edited = {**data, "custom_name": ["Pocket width"], "custom_value": ["16.75"], "fit": "slim"}
        self.assertRedirects(self.client.post(self.url("edit", record=copy), edited), self.url("detail", record=copy))
        copy.refresh_from_db()
        original.refresh_from_db()
        self.assertEqual(copy.custom_sizes, {"Pocket width": "16.75"})
        self.assertEqual(copy.fit, "slim")
        self.assertEqual(original.custom_sizes["Pocket width"], "15.25")
        self.assertEqual(original.fit, "loose")

    def test_bad_custom_rows_cannot_be_ignored_even_when_a_builtin_value_is_valid(self):
        for names, values in (
            (["Pocket"], [""]), ([" "], ["4"]), (["Pocket", "Hem"], ["4"]),
            (["Pocket", " pocket "], ["5", "4"]), (["X" * 61], ["7"]),
            (["Pocket"], ["NaN"]), (["Pocket"], ["0"]), (["Pocket"], ["1000"]), (["Pocket"], ["0.123"]),
        ):
            with self.subTest(names=names, values=values):
                data = {**self.data, "custom_name": names, "custom_value": values}
                self.assertEqual(self.client.post(self.url("add"), data).status_code, 200)
        self.assertEqual(self.customer.measurements.count(), 1)

    def test_order_keeps_custom_sizes_and_translates_original_fit_after_an_edit(self):
        SizeChart.objects.create(shop=self.shop, garment="shirt", size="XXL", unit="in", sizes={"chest": "42"})
        data = {
            **self.data, "garment": "shirt", "standard_size": "XXL", "fit": "loose",
            "custom_name": "<b>Cuff</b>", "custom_value": "15.25",
        }
        self.assertRedirects(self.client.post(self.url("edit"), data), self.url("detail"))
        self.record.refresh_from_db()
        order = Order.objects.create(customer=self.customer, garment="shirt", measurement=self.record)
        with translation.override("am"):
            fit = self.record.get_fit_display()
            self.assertRegex(fit, r"[\u1200-\u137f]")
        self.assertRedirects(self.client.post(self.url("edit"), {**self.data, "fit": "slim"}), self.url("detail"))
        self.record.refresh_from_db()
        self.assertFalse(self.record.custom_sizes)
        order.refresh_from_db()
        self.assertEqual(order.measurement_snapshot["fit"], "loose")
        self.assertEqual(order.measurement_snapshot["standard_size"], "XXL")
        self.assertEqual(order.measurement_snapshot["custom_sizes"], {"<b>Cuff</b>": "15.25"})
        page = self.client.get(reverse("order_detail", args=[order.pk]), HTTP_ACCEPT_LANGUAGE="am")
        for text in (fit, "XXL", "&lt;b&gt;Cuff&lt;/b&gt;", "15.25"):
            self.assertContains(page, text)
        self.assertNotContains(page, "<b>Cuff</b>")

    def test_order_detail_handles_snapshots_saved_before_custom_sizes(self):
        snapshot = {
            "id": str(self.record.pk), "garment": "shirt", "unit": "in",
            "measured_on": self.record.measured_on.isoformat(), "sizes": {"chest": "33.75"}, "notes": "Old fit",
        }
        order = Order.objects.create(
            customer=self.customer, garment="shirt", measurement=self.record, measurement_snapshot=snapshot,
        )
        page = self.client.get(reverse("order_detail", args=[order.pk]))
        self.assertContains(page, "33.75")
        self.assertContains(page, "Old fit")
        self.assertNotContains(page, "38.25")

    def test_staff_cannot_replace_the_customer_creator_or_status(self):
        self.client.force_login(self.staff)
        other = Customer.objects.create(branch=self.main, full_name="Sara Taye", created_by=self.owner)
        forged = {**self.data, "customer": other.pk, "created_by": self.owner.pk, "is_archived": "on"}
        self.client.post(self.url("add"), forged)
        saved = self.customer.measurements.exclude(pk=self.record.pk).get()
        self.assertEqual(saved.created_by, self.staff)
        self.assertFalse(saved.is_archived)
        response = self.client.post(self.url("edit", record=saved), {**forged, "waist": "80"})
        self.assertRedirects(response, self.url("detail", record=saved))
        saved.refresh_from_db()
        self.assertEqual(saved.waist, 80)
        self.assertEqual(saved.customer, self.customer)
        self.assertEqual(saved.created_by, self.staff)
        self.assertFalse(saved.is_archived)

    def test_invalid_data_does_not_create_a_measurement(self):
        for field, value in (
            ("measured_on", ""), ("measured_on", self.today + timedelta(days=1)),
            ("unit", "m"), ("garment", "unknown"), ("fit", "unknown"), ("waist", ""), ("waist", "0"),
            ("waist", "-1"), ("waist", "1000"), ("waist", "1.234"), ("waist", "NaN"),
            ("inseam", "-1"),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(self.url("add"), {**self.data, field: value})
                self.assertEqual(response.status_code, 200)
                expected_error = "__all__" if field == "waist" and value == "" else field
                self.assertEqual(list(response.context["form"].errors), [expected_error])
        self.assertEqual(self.customer.measurements.count(), 1)

    def test_invalid_edit_keeps_previous_values_and_correction_keeps_author(self):
        edit = self.url("edit")
        self.assertEqual(self.client.post(edit, {**self.data, "waist": ""}).status_code, 200)
        self.record.refresh_from_db()
        self.assertEqual(self.record.chest, Decimal("38.25"))
        valid = {**self.data, "waist": "0.01", "length": "999.99"}
        self.assertRedirects(self.client.post(edit, valid), self.url("detail"))
        self.record.refresh_from_db()
        self.assertEqual(self.record.created_by, self.staff)
        self.assertEqual(self.record.waist, Decimal("0.01"))
        self.assertEqual(self.record.length, Decimal("999.99"))
        self.assertEqual(self.record.unit, "cm")
        self.assertIsNone(self.record.chest)

    def test_amharic_labels_and_validation(self):
        page = self.client.post(self.url("add"), {**self.data, "waist": ""}, HTTP_ACCEPT_LANGUAGE="am")
        form = page.context["form"]
        for field in form:
            with self.subTest(name=field.name):
                self.assertRegex(str(field.label), r"[\u1200-\u137f]")
                self.assertContains(page, f'name="{field.name}"', count=1)
        self.assertRegex(str(form.errors), r"[\u1200-\u137f]")
        data = {**self.data, "sleeve": "-1", "measured_on": self.today + timedelta(days=1)}
        invalid = self.client.post(self.url("add"), data, HTTP_ACCEPT_LANGUAGE="am")
        for name in ("sleeve", "measured_on"):
            self.assertRegex(str(invalid.context["form"].errors[name]), r"[\u1200-\u137f]")

    def test_copy_prefills_todays_form_and_preserves_original(self):
        self.assertEqual(self.client.get(self.url("add"), {"copy": "invalid"}).status_code, 404)
        url = self.url("add") + f"?copy={self.record.pk}"
        form = self.client.get(url).context["form"]
        self.assertEqual(str(form["measured_on"].value()), self.today.isoformat())
        self.assertEqual(form["garment"].value(), "shirt")
        self.assertEqual(form["unit"].value(), "in")
        self.assertEqual(Decimal(form["chest"].value()), self.record.chest)
        self.assertEqual(Decimal(form["sleeve"].value()), self.record.sleeve)
        self.assertFalse(form["notes"].value())
        self.assertEqual(self.customer.measurements.count(), 1)
        response = self.client.post(url, {
            "measured_on": self.today, "garment": "shirt", "unit": "in", "chest": "39", "sleeve": "23.5",
        })
        copy = self.customer.measurements.exclude(pk=self.record.pk).get()
        self.assertRedirects(response, self.url("detail", record=copy))
        self.assertEqual(copy.chest, 39)
        self.assertEqual(copy.created_by, self.owner)
        self.assertEqual(copy.notes, "")
        self.record.refresh_from_db()
        self.assertEqual(self.record.chest, Decimal("38.25"))
        self.assertEqual(self.record.created_by, self.staff)

    def test_owner_cannot_mix_customer_and_measurement_ids_or_access_another_shop(self):
        other = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        outside = Branch.objects.create(shop=other, name="Bole")
        foreign = Customer.objects.create(branch=outside, full_name="Sara Dereje")
        foreign_record = Measurement.objects.create(customer=foreign, **self.data)
        local = Customer.objects.create(branch=self.second, full_name="Liya Desta")
        self.assertEqual(self.client.post(self.url("add", foreign), self.data).status_code, 404)
        for customer, record in (
            (local, self.record), (self.customer, foreign_record), (foreign, foreign_record),
        ):
            with self.subTest(customer=customer.pk, record=record.pk):
                self.assertEqual(self.client.get(self.url("detail", customer, record)).status_code, 404)
                copy = self.client.get(self.url("add", customer), {"copy": record.pk})
                self.assertEqual(copy.status_code, 404)
                for action in ("edit", "archive"):
                    response = self.client.post(self.url(action, customer, record), self.data)
                    self.assertEqual(response.status_code, 404)
        foreign_record.is_archived = True
        foreign_record.save(update_fields=["is_archived"])
        self.assertEqual(self.client.post(self.url("restore", foreign, foreign_record)).status_code, 404)

    def test_moving_a_customer_immediately_changes_access_to_their_history(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url("edit")).status_code, 200)
        self.customer.branch = self.main
        self.customer.save(update_fields=["branch"])
        self.assertEqual(self.client.get(self.url("detail")).status_code, 404)
        for action in ("add", "edit"):
            self.assertEqual(self.client.post(self.url(action), self.data).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(list(self.client.get(self.history).context["page"]), [self.record])

    def test_archive_and_restore_are_owner_only_and_require_post(self):
        staff = Client()
        staff.force_login(self.staff)
        for action in ("archive", "restore"):
            self.assertEqual(self.client.get(self.url(action)).status_code, 405)
            self.assertEqual(staff.post(self.url(action)).status_code, 403)
        self.client.post(self.url("archive"))
        self.assertEqual(list(self.client.get(self.history).context["page"]), [])
        self.assertEqual(list(self.client.get(self.history, {"archived": 1}).context["page"]), [self.record])
        self.assertEqual(self.client.get(self.url("detail")).status_code, 200)
        self.assertEqual(staff.get(self.url("detail")).status_code, 404)
        self.assertNotContains(staff.get(self.history, {"archived": 1}), str(self.record.pk))
        self.assertEqual(self.client.post(self.url("edit"), self.data).status_code, 404)
        self.assertEqual(self.client.get(self.url("add"), {"copy": self.record.pk}).status_code, 404)
        self.client.post(self.url("restore"))
        self.assertEqual(staff.get(self.url("detail")).status_code, 200)

    def test_archived_customer_history_is_read_only_for_owner_and_hidden_from_staff(self):
        self.client.post(reverse("customer_archive", args=[self.customer.pk]))
        self.assertEqual(list(self.client.get(self.history).context["page"]), [self.record])
        self.assertEqual(self.client.get(self.url("detail")).status_code, 200)
        for action in ("add", "edit", "archive"):
            self.assertEqual(self.client.post(self.url(action), self.data).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url("detail")).status_code, 404)

    def test_history_paginates_by_measurement_date(self):
        older = [
            Measurement.objects.create(
                customer=self.customer, created_by=self.owner, garment="trousers", unit="cm",
                measured_on=self.today - timedelta(days=days), inseam=76,
            )
            for days in range(3, 13)
        ]
        first = self.client.get(self.history).context["page"]
        second = self.client.get(self.history, {"page": 2}).context["page"]
        self.assertEqual(list(first), [self.record, *older[:9]])
        self.assertEqual(list(second), [older[-1]])

    def test_writes_require_csrf(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        for action in ("add", "edit", "archive", "restore"):
            self.assertEqual(browser.post(self.url(action), self.data).status_code, 403)

    def test_super_admin_cannot_access_measurement_pages(self):
        self.client.force_login(User.objects.create_superuser(username="admin", full_name="Admin"))
        self.assertEqual(self.client.get(self.url("detail")).status_code, 403)
        for action in ("add", "edit", "archive", "restore"):
            self.assertEqual(self.client.post(self.url(action), self.data).status_code, 403)

    def test_expiry_blocks_reads_and_writes_with_existing_session(self):
        self.shop.expires_on = self.today - timedelta(days=1)
        self.shop.save()
        for response in (self.client.get(self.url("detail")), self.client.post(self.url("add"), self.data)):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response.url)
        self.assertEqual(self.customer.measurements.count(), 1)
