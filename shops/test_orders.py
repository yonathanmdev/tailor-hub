from datetime import timedelta
from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Customer, Measurement, Order, Shop, User


class OrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(username="hana", full_name="Hana Taye", branch=cls.main, is_owner=True)
        cls.staff = User.objects.create_user(username="abel", full_name="Abel Kassa", branch=cls.second)
        cls.customer = Customer.objects.create(branch=cls.second, full_name="Liya Desta", phone="0911 234 567")
        cls.other = Customer.objects.create(branch=cls.main, full_name="Selam Ali")
        outside = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        cls.foreign = Customer.objects.create(
            branch=Branch.objects.create(shop=outside, name="Bole"), full_name="Liya Desta", phone="0911 234 567",
        )
        cls.fitting = Measurement.objects.create(
            customer=cls.customer, garment="shirt", unit="in", chest=Decimal("38.25"),
            notes="<b>Long cuffs</b>", measured_on=cls.today - timedelta(days=2),
        )
        cls.data = {"garment": "shirt", "ordered_on": cls.today, "quantity": "3", "unit_price": "101.15"}
        cls.add = reverse("order_add", args=[cls.customer.pk])
        cls.listing = reverse("order_list")

    def setUp(self):
        self.client.force_login(self.owner)

    def orders(self, **params):
        page = self.client.get(self.listing, params)
        self.assertEqual(page.status_code, 200)
        return list(page.context["page"])

    def test_customer_picker_only_links_to_accessible_active_customers(self):
        archived = Customer.objects.create(branch=self.second, full_name="Liya Archived", is_archived=True)
        picker = reverse("order_customer")
        self.client.force_login(self.staff)
        page = self.client.get(picker, {"archived": 1, "branch": self.main.pk})
        self.assertEqual(list(page.context["page"]), [self.customer])
        self.assertContains(page, self.add)
        for blocked in (self.other, self.foreign, archived):
            self.assertNotContains(page, str(blocked.pk))
        self.client.force_login(self.owner)
        page = self.client.get(picker, {"archived": 1, "q": "Liya"})
        self.assertEqual(list(page.context["page"]), [self.customer])

    def test_create_order_uses_signed_in_user_customer_and_calculated_total(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse("customer_detail", args=[self.customer.pk])), self.add)
        response = self.client.post(self.add, {
            **self.data, "fabric": "Blue cotton", "notes": "<b>Loose fit</b>", "number": "TH-FORGED",
            "created_by": self.owner.pk, "customer": self.foreign.pk, "is_archived": "on",
            "total": "1", "measurement_snapshot": '{"unit":"in"}',
        })
        order = self.customer.orders.get()
        self.assertIsInstance(order.pk, UUID)
        self.assertTrue(order.number.startswith("TH-"))
        self.assertNotEqual(order.number, "TH-FORGED")
        self.assertEqual(order.created_by, self.staff)
        self.assertFalse(order.is_archived)
        self.assertEqual(order.total, Decimal("303.45"))
        self.assertFalse(order.measurement_snapshot)
        detail = reverse("order_detail", args=[order.pk])
        self.assertRedirects(response, detail, fetch_redirect_response=False)
        page = self.client.get(detail)
        for text in (order.number, "Blue cotton", "303.45", "&lt;b&gt;Loose fit&lt;/b&gt;"):
            self.assertContains(page, text)
        self.assertNotContains(page, "<b>Loose fit</b>")

    def test_missing_price_is_different_from_zero_and_edit_preserves_identity(self):
        self.client.post(self.add, {**self.data, "unit_price": ""})
        order = self.customer.orders.get()
        self.assertIsNone(order.total)
        original_number = order.number
        self.client.force_login(self.staff)
        response = self.client.post(reverse("order_edit", args=[order.pk]), {
            **self.data, "unit_price": "0", "quantity": "999", "customer": self.other.pk,
            "number": "TH-CHANGED", "is_archived": "on", "created_by": self.staff.pk,
        })
        self.assertRedirects(response, reverse("order_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.total, Decimal("0"))
        self.assertEqual(order.quantity, 999)
        self.assertEqual(order.customer, self.customer)
        self.assertEqual(order.created_by, self.owner)
        self.assertEqual(order.number, original_number)
        self.assertFalse(order.is_archived)

    def test_fitting_prefills_form_and_its_original_sizes_survive_corrections_and_archive(self):
        form = self.client.get(self.add, {"measurement": self.fitting.pk}).context["form"]
        self.assertEqual(form["garment"].value(), self.fitting.garment)
        self.assertEqual(str(form["measurement"].value()), str(self.fitting.pk))
        data = {**self.data, "measurement": self.fitting.pk}
        self.client.post(self.add, data)
        order = self.customer.orders.get()
        saved = order.measurement_snapshot
        self.assertEqual(saved["sizes"], {"chest": "38.25"})
        self.assertEqual(saved["unit"], "in")
        self.assertEqual(saved["measured_on"], self.fitting.measured_on.isoformat())
        self.assertEqual(saved["notes"], self.fitting.notes)

        self.fitting.chest = Decimal("41.50")
        self.fitting.garment = "jacket"
        self.fitting.notes = "New fitting"
        self.fitting.is_archived = True
        self.fitting.save()
        response = self.client.post(reverse("order_edit", args=[order.pk]), {**data, "quantity": "2"})
        self.assertRedirects(response, reverse("order_detail", args=[order.pk]))
        order.refresh_from_db()
        self.assertEqual(order.total, Decimal("202.30"))
        self.assertEqual(order.measurement_snapshot, saved)
        page = self.client.get(response.url)
        self.assertContains(page, "38.25")
        self.assertNotContains(page, "41.50")
        self.assertContains(page, "&lt;b&gt;Long cuffs&lt;/b&gt;")

    def test_switching_then_clearing_measurements_replaces_then_removes_saved_sizes(self):
        self.client.post(self.add, {**self.data, "measurement": self.fitting.pk})
        order = self.customer.orders.get()
        edit = reverse("order_edit", args=[order.pk])
        newer = Measurement.objects.create(customer=self.customer, garment="shirt", unit="cm", waist=82)
        self.client.post(edit, {**self.data, "measurement": newer.pk})
        order.refresh_from_db()
        self.assertEqual(order.measurement, newer)
        self.assertEqual(order.measurement_snapshot["sizes"], {"waist": "82.00"})
        self.client.post(edit, {**self.data, "measurement": ""})
        order.refresh_from_db()
        self.assertIsNone(order.measurement)
        self.assertFalse(order.measurement_snapshot)

    def test_order_picker_groups_only_this_customers_active_fittings(self):
        trousers = self.customer.measurements.create(garment="trousers", waist=82)
        self.customer.measurements.create(garment="trousers", waist=72, is_archived=True)
        self.other.measurements.create(garment="trousers", waist=80)
        self.foreign.measurements.create(garment="shirt", chest=90)
        self.client.force_login(self.staff)
        page = self.client.get(self.add)
        form = page.context["form"]
        self.assertFalse(form.fields["measurement"].queryset.exists())
        self.assertEqual(
            {garment: [pk for pk, label in rows] for garment, rows in form.measurement_options().items()},
            {"shirt": [str(self.fitting.pk)], "trousers": [str(trousers.pk)]},
        )
        self.assertNotContains(page, "Long cuffs")
        prefilled = self.client.get(self.add, {"measurement": trousers.pk}).context["form"]
        self.assertEqual(list(prefilled.fields["measurement"].queryset), [trousers])
        self.assertEqual(str(prefilled["measurement"].value()), str(trousers.pk))

    def test_picker_on_invalid_order_and_without_javascript_does_not_save_or_lose_fields(self):
        trousers = self.customer.measurements.create(garment="trousers", waist=84)
        data = {**self.data, "garment": "trousers", "measurement": self.fitting.pk,
                "notes": "Double stitch", "deposit": "50"}
        refreshed = self.client.post(self.add, {**data, "show_measurements": "1"})
        form = refreshed.context["form"]
        self.assertFalse(form.errors)
        self.assertEqual(list(form.fields["measurement"].queryset), [trousers])
        self.assertNotContains(refreshed, f'<option value="{self.fitting.pk}"')
        self.assertContains(refreshed, "Double stitch")
        self.assertEqual(form["deposit"].value(), "50")
        rejected = self.client.post(self.add, data)
        self.assertIn("measurement", rejected.context["form"].errors)
        self.assertNotContains(rejected, f'<option value="{self.fitting.pk}"')
        invalid = self.client.post(self.add, {**data, "quantity": "0", "measurement": trousers.pk})
        self.assertContains(invalid, f'<option value="{trousers.pk}" selected')
        self.assertFalse(self.customer.orders.exists())
        result = self.client.post(self.add, {**data, "measurement": trousers.pk})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.customer.orders.get().measurement, trousers)

    def test_saved_sizes_stay_with_the_order_garment_after_source_is_changed(self):
        self.client.post(self.add, {**self.data, "measurement": self.fitting.pk})
        order = self.customer.orders.get()
        edit = reverse("order_edit", args=[order.pk])
        self.fitting.garment = "trousers"
        self.fitting.save()
        for archived in (False, True):
            self.fitting.is_archived = archived
            self.fitting.save()
            form = self.client.get(edit).context["form"]
            self.assertEqual(list(form.fields["measurement"].queryset), [self.fitting])
            self.assertEqual(list(form.measurement_options()), ["shirt"])
            changed = self.client.post(edit, {
                **self.data, "garment": "trousers", "measurement": self.fitting.pk, "show_measurements": "1",
            })
            self.assertFalse(changed.context["form"].fields["measurement"].queryset.exists())
            order.refresh_from_db()
            self.assertEqual(order.garment, "shirt")
            self.assertEqual(order.measurement_id, self.fitting.pk)

    def test_only_active_measurements_for_the_selected_customer_and_garment_are_valid(self):
        archived = Measurement.objects.create(customer=self.customer, garment="shirt", chest=94, is_archived=True)
        other = Measurement.objects.create(customer=self.other, garment="shirt", chest=94)
        foreign = Measurement.objects.create(customer=self.foreign, garment="shirt", chest=94)
        for pk in (archived.pk, other.pk, foreign.pk, "not-a-uuid"):
            with self.subTest(pk=pk):
                self.assertEqual(self.client.get(self.add, {"measurement": pk}).status_code, 404)
                response = self.client.post(self.add, {**self.data, "measurement": pk})
                self.assertIn("measurement", response.context["form"].errors)
        mismatch = {**self.data, "garment": "trousers", "measurement": self.fitting.pk}
        self.assertIn("measurement", self.client.post(self.add, mismatch).context["form"].errors)
        with self.assertRaises(ValidationError):
            Order.objects.create(customer=self.customer, garment="shirt", measurement=foreign)
        self.assertFalse(Order.objects.exists())

    def test_reject_invalid_quantity_price_garment_and_date(self):
        for field, value in (
            ("quantity", "0"), ("quantity", "1000"), ("quantity", "1.5"), ("unit_price", "-1"),
            ("unit_price", "1.001"), ("unit_price", "NaN"), ("unit_price", "100000000"),
            ("garment", "unknown"),
            ("ordered_on", ""), ("ordered_on", self.today + timedelta(days=1)),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(self.add, {**self.data, field: value})
                self.assertIn(field, response.context["form"].errors)
        self.assertFalse(Order.objects.exists())

    def test_amharic_form_fields_and_validation(self):
        response = self.client.post(self.add, {**self.data, "quantity": "0"}, HTTP_ACCEPT_LANGUAGE="am")
        form = response.context["form"]
        for field in form:
            with self.subTest(field=field.name):
                self.assertRegex(str(field.label), r"[\u1200-\u137f]")
        self.assertRegex(str(form.errors["quantity"]), r"[\u1200-\u137f]")

    def test_search_branch_and_customer_filters_are_scoped_to_shop(self):
        local = Order.objects.create(customer=self.customer, garment="shirt")
        other = Order.objects.create(customer=self.other, garment="dress")
        foreign = Order.objects.create(customer=self.foreign, garment="shirt")
        self.assertCountEqual(self.orders(), [local, other])
        self.assertEqual(self.orders(branch=self.main.pk), [other])
        self.assertEqual(self.orders(customer=self.customer.pk), [local])
        for query in (local.number.lower(), "LIYA", "0911234567", "+251 911 234 567"):
            with self.subTest(query=query):
                self.assertEqual(self.orders(q=query), [local])
        self.assertEqual(self.orders(q=foreign.number), [])
        for query in ({"customer": self.foreign.pk}, {"branch": self.foreign.branch_id}, {"customer": "bad"}):
            self.assertEqual(self.client.get(self.listing, query).status_code, 404)

    def test_order_numbers_are_unique_and_results_paginated(self):
        for _ in range(21):
            Order.objects.create(customer=self.customer, garment="shirt")
        self.assertEqual(Order.objects.values("number").order_by().distinct().count(), 21)
        filters = {"q": "Liya", "branch": self.second.pk}
        listing = self.client.get(self.listing, filters)
        self.assertContains(listing, f'href="?q=Liya&amp;branch={self.second.pk}&amp;page=2"')
        first = listing.context["page"]
        second = self.orders(**filters, page=2)
        self.assertEqual(len(first), 20)
        self.assertEqual(len(second), 1)
        self.assertNotIn(second[0], first)

    def test_cross_shop_order_ids_and_customer_transfers(self):
        foreign = Order.objects.create(customer=self.foreign, garment="shirt")
        self.assertEqual(self.client.post(reverse("order_add", args=[self.foreign.pk]), self.data).status_code, 404)
        self.assertEqual(self.client.get(reverse("order_detail", args=[foreign.pk])).status_code, 404)
        for action in ("order_edit", "order_archive"):
            self.assertEqual(self.client.post(reverse(action, args=[foreign.pk]), self.data).status_code, 404)
        foreign.is_archived = True
        foreign.save(update_fields=["is_archived"])
        self.assertEqual(self.client.post(reverse("order_restore", args=[foreign.pk])).status_code, 404)

        order = Order.objects.create(customer=self.customer, garment="shirt")
        self.client.force_login(self.staff)
        edit = reverse("order_edit", args=[order.pk])
        self.assertEqual(self.client.get(edit).status_code, 200)
        self.customer.branch = self.main
        self.customer.save(update_fields=["branch"])
        self.assertEqual(self.orders(), [])
        self.assertEqual(self.client.get(reverse("order_detail", args=[order.pk])).status_code, 404)
        for url in (self.add, edit):
            self.assertEqual(self.client.post(url, self.data).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.orders(branch=self.main.pk), [order])

    def test_order_archive_and_restore_are_owner_only_and_post_only(self):
        order = Order.objects.create(customer=self.customer, garment="shirt")
        staff = Client()
        staff.force_login(self.staff)
        archive = reverse("order_archive", args=[order.pk])
        restore = reverse("order_restore", args=[order.pk])
        detail = reverse("order_detail", args=[order.pk])
        for url in (archive, restore):
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(staff.post(url).status_code, 403)
        self.client.post(archive)
        self.assertEqual(self.orders(), [])
        self.assertEqual(self.orders(archived=1), [order])
        self.assertContains(self.client.get(detail), order.number)
        self.assertEqual(self.client.post(reverse("order_edit", args=[order.pk]), self.data).status_code, 404)
        self.assertNotContains(staff.get(self.listing, {"archived": 1}), order.number)
        self.assertEqual(staff.get(detail).status_code, 404)
        self.client.post(restore)
        self.assertContains(staff.get(detail), order.number)

    def test_archived_customer_orders_are_read_only_for_owners_and_hidden_from_staff(self):
        order = Order.objects.create(customer=self.customer, garment="shirt")
        detail = reverse("order_detail", args=[order.pk])
        self.client.post(reverse("customer_archive", args=[self.customer.pk]))
        self.assertContains(self.client.get(detail), order.number)
        for url in (self.add, reverse("order_edit", args=[order.pk]), reverse("order_archive", args=[order.pk])):
            self.assertEqual(self.client.post(url, self.data).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.orders(), [])
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_writes_require_csrf_and_super_admin_has_no_shop_order_access(self):
        order = Order.objects.create(customer=self.customer, garment="shirt")
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.owner)
        self.client.force_login(User.objects.create_superuser(username="platform", full_name="Admin"))
        self.assertEqual(self.client.get(self.listing).status_code, 403)
        self.assertEqual(self.client.get(reverse("order_detail", args=[order.pk])).status_code, 403)
        actions = ("order_edit", "order_archive", "order_restore")
        urls = [self.add] + [reverse(action, args=[order.pk]) for action in actions]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(secure.post(url, self.data).status_code, 403)
                self.assertEqual(self.client.post(url, self.data).status_code, 403)

    def test_expiry_blocks_existing_session(self):
        self.shop.expires_on = self.today - timedelta(days=1)
        self.shop.save()
        for response in (self.client.get(self.listing), self.client.post(self.add, self.data)):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response.url)
        self.assertFalse(Order.objects.exists())
