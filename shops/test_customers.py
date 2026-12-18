from datetime import timedelta
from uuid import UUID

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Customer, Shop, User


class CustomerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Silk Studio", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(
            username="hana", full_name="Hana Abebe", branch=cls.main, is_owner=True,
        )
        cls.staff = User.objects.create_user(username="abel", full_name="Abel Kassa", branch=cls.second)
        cls.first = Customer.objects.create(branch=cls.main, full_name="Sara Taye", created_by=cls.owner)
        cls.local = Customer.objects.create(
            branch=cls.second, full_name="Tigist Desta", phone="0911 234 567", created_by=cls.staff,
        )
        other = Shop.objects.create(name="Cotton House", status=Shop.Status.ACTIVE)
        cls.outside = Branch.objects.create(shop=other, name="Kazanchis")
        stranger = User.objects.create_user(username="meron", full_name="Meron Alem", branch=cls.outside)
        cls.foreign = Customer.objects.create(branch=cls.outside, full_name="Sara Diba", created_by=stranger)

    def setUp(self):
        self.client.force_login(self.owner)

    def customers(self, **filters):
        response = self.client.get(reverse("customer_list"), filters)
        self.assertEqual(response.status_code, 200)
        return list(response.context["page"])

    def test_owner_can_add_and_move_customers_within_the_shop(self):
        data = {
            "full_name": "Miki Tola", "branch": self.second.pk, "address": "Goro", "notes": "<b>Call first</b>",
        }
        response = self.client.post(reverse("customer_add"), data)
        customer = Customer.objects.get(full_name=data["full_name"])
        self.assertIsInstance(customer.pk, UUID)
        self.assertEqual(customer.created_by, self.owner)
        self.assertEqual(customer.branch, self.second)
        detail = reverse("customer_detail", args=[customer.pk])
        self.assertRedirects(response, detail, fetch_redirect_response=False)
        page = self.client.get(detail)
        self.assertContains(page, "&lt;b&gt;Call first&lt;/b&gt;")
        self.assertNotContains(page, data["notes"])
        data["branch"] = self.main.pk
        response = self.client.post(reverse("customer_edit", args=[customer.pk]), data)
        self.assertRedirects(response, detail)
        customer.refresh_from_db()
        self.assertEqual(customer.branch, self.main)
        self.assertEqual(customer.address, data["address"])

    def test_owner_filters_by_branch_and_searches_by_name_or_phone(self):
        self.assertCountEqual(self.customers(), [self.first, self.local])
        self.assertEqual(self.customers(branch=self.second.pk), [self.local])
        self.assertEqual(self.customers(q="sARA"), [self.first])
        self.assertEqual(self.customers(q="0911234567"), [self.local])
        self.assertEqual(self.customers(q="+251 911 234 567"), [self.local])

    def test_owner_cannot_filter_by_invalid_or_foreign_branch(self):
        for branch in ("not-a-uuid", self.outside.pk):
            with self.subTest(branch=branch):
                page = self.client.get(reverse("customer_list"), {"branch": branch})
                self.assertEqual(page.status_code, 404)

    def test_partial_phone_update_replaces_old_search_digits(self):
        self.local.phone = "+251 922-012-345"
        self.local.save(update_fields=["phone"])
        self.assertEqual(self.customers(q="0922 012 345"), [self.local])
        self.assertEqual(self.customers(q="0911234567"), [])

    def test_pagination_preserves_search_and_branch(self):
        Customer.objects.bulk_create([
            Customer(full_name=f"Client {i}", branch=self.main, created_by=self.owner) for i in range(21)
        ])
        filters = {"q": "Client", "branch": self.main.pk}
        listing = self.client.get(reverse("customer_list"), filters)
        self.assertContains(listing, f'href="?q=Client&amp;branch={self.main.pk}&amp;page=2"')
        first = listing.context["page"]
        second = self.customers(**filters, page=2)
        self.assertEqual(len(first), 20)
        self.assertEqual(len(second), 1)
        self.assertNotIn(second[0], first)

    def test_owner_cannot_access_foreign_records_or_submit_a_foreign_branch(self):
        data = {"full_name": "Changed", "branch": self.outside.pk}
        self.client.post(reverse("customer_add"), data)
        self.client.post(reverse("customer_edit", args=[self.local.pk]), data)
        self.assertFalse(Customer.objects.filter(full_name="Changed").exists())
        self.local.refresh_from_db()
        self.assertEqual(self.local.branch, self.second)
        detail = reverse("customer_detail", args=[self.foreign.pk])
        self.assertEqual(self.client.get(detail).status_code, 404)
        for view in ("customer_edit", "customer_archive"):
            with self.subTest(view=view):
                url = reverse(view, args=[self.foreign.pk])
                response = self.client.post(url, {"full_name": "Changed", "branch": self.main.pk})
                self.assertEqual(response.status_code, 404)
        self.foreign.is_archived = True
        self.foreign.save(update_fields=["is_archived"])
        self.assertEqual(self.customers(archived=1), [])
        restore = reverse("customer_restore", args=[self.foreign.pk])
        self.assertEqual(self.client.post(restore).status_code, 404)

    def test_model_rejects_cross_shop_branch_transfers(self):
        self.local.branch = self.outside
        with self.assertRaises(ValidationError):
            self.local.save(update_fields=["branch"])
        self.local.refresh_from_db()
        self.assertEqual(self.local.branch, self.second)

    def test_staff_cannot_access_another_branch(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.customers(), [self.local])
        self.assertEqual(self.customers(branch=self.main.pk), [self.local])
        self.assertEqual(self.client.get(reverse("customer_detail", args=[self.first.pk])).status_code, 404)
        edit = reverse("customer_edit", args=[self.first.pk])
        self.assertEqual(self.client.post(edit, {"full_name": "Changed"}).status_code, 404)

    def test_staff_create_and_edit_are_bound_to_their_branch(self):
        self.client.force_login(self.staff)
        add = reverse("customer_add")
        self.assertNotIn("branch", self.client.get(add).context["form"].fields)
        response = self.client.post(add, {"full_name": "Liya Tola", "created_by": self.owner.pk})
        customer = Customer.objects.get(full_name="Liya Tola")
        self.assertEqual(customer.branch, self.second)
        self.assertEqual(customer.created_by, self.staff)
        detail = reverse("customer_detail", args=[customer.pk])
        self.assertRedirects(response, detail)
        edit = reverse("customer_edit", args=[customer.pk])
        self.assertRedirects(self.client.post(edit, {"full_name": "Liya Takele"}), detail)
        forged = {"full_name": "Liya Takele", "branch": self.main.pk}
        self.client.post(edit, forged)
        self.client.post(add, forged)
        customer.refresh_from_db()
        self.assertEqual(customer.branch, self.second)
        self.assertEqual(customer.full_name, "Liya Takele")
        self.assertFalse(Customer.objects.filter(branch=self.main, full_name="Liya Takele").exists())

    def test_only_owner_can_archive_view_and_restore_archived_records(self):
        archive = reverse("customer_archive", args=[self.local.pk])
        restore = reverse("customer_restore", args=[self.local.pk])
        staff = Client()
        staff.force_login(self.staff)
        self.assertEqual(staff.post(archive).status_code, 403)
        self.assertEqual(self.client.get(archive).status_code, 405)
        self.client.post(archive)
        self.assertEqual(self.customers(), [self.first])
        self.assertEqual(self.customers(archived=1), [self.local])
        detail = reverse("customer_detail", args=[self.local.pk])
        self.assertContains(self.client.get(detail), self.local.full_name)
        self.assertNotContains(staff.get(reverse("customer_list"), {"archived": 1}), self.local.full_name)
        self.assertEqual(staff.get(detail).status_code, 404)
        edit = reverse("customer_edit", args=[self.local.pk])
        self.assertEqual(staff.post(edit, {"full_name": "Stale edit"}).status_code, 404)
        self.assertEqual(staff.post(restore).status_code, 403)
        self.assertEqual(self.client.get(restore).status_code, 405)
        self.client.post(restore)
        self.assertContains(staff.get(detail), self.local.full_name)

    def test_amharic_labels_and_invalid_customer_data(self):
        data = {"branch": self.main.pk, "full_name": "  ", "phone": "bad"}
        page = self.client.post(reverse("customer_add"), data, HTTP_ACCEPT_LANGUAGE="am")
        form = page.context["form"]
        for field in form:
            self.assertRegex(str(field.label), r"[\u1200-\u137f]")
        self.assertIn("full_name", form.errors)
        self.assertIn("phone", form.errors)
        self.assertEqual(Customer.objects.count(), 3)

    def test_writes_require_csrf(self):
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.owner)
        self.assertEqual(browser.post(reverse("customer_add")).status_code, 403)
        for view in ("customer_edit", "customer_archive", "customer_restore"):
            with self.subTest(view=view):
                self.assertEqual(browser.post(reverse(view, args=[self.local.pk])).status_code, 403)

    def test_platform_admin_has_no_shop_customer_access(self):
        admin = User.objects.create_superuser(username="platform", full_name="Platform Admin")
        self.client.force_login(admin)
        for view in ("customer_list", "customer_add", "customer_detail", "customer_edit"):
            with self.subTest(view=view):
                args = [self.local.pk] if view in ("customer_detail", "customer_edit") else []
                self.assertEqual(self.client.get(reverse(view, args=args)).status_code, 403)
        for view in ("customer_archive", "customer_restore"):
            with self.subTest(view=view):
                self.assertEqual(self.client.post(reverse(view, args=[self.local.pk])).status_code, 403)

    def test_expiry_blocks_existing_session_from_reading_and_writing(self):
        self.shop.expires_on = timezone.localdate() - timedelta(days=1)
        self.shop.save()
        data = {"branch": self.main.pk, "full_name": "Late entry"}
        add = self.client.post(reverse("customer_add"), data)
        listing = self.client.get(reverse("customer_list"))
        for response in (add, listing):
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response.url)
        self.assertFalse(Customer.objects.filter(full_name=data["full_name"]).exists())
