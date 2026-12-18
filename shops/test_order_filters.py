from datetime import timedelta
from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Customer, Order, Shop, User


class OrderFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("order_list")
        shop = Shop.objects.create(name="Silk", status="active", plan="standard")
        main = Branch.objects.create(shop=shop, name="Bole")
        second = Branch.objects.create(shop=shop, name="Piazza")
        cls.owner = User.objects.create_user(username="owner", full_name="Sara", branch=main, is_owner=True)
        cls.staff = User.objects.create_user(username="staff", full_name="Abel", branch=second)
        cls.customer = Customer.objects.create(branch=second, full_name="Liya")

    def setUp(self):
        self.client.force_login(self.owner)

    def orders(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return list(response.context["page"])

    def test_individual_stages_and_combined_status_filters(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        deadlines = {"sewing": yesterday, "ready": today, "delivered": yesterday, "cancelled": today}
        orders = {
            stage: self.customer.orders.create(
                garment="shirt", status=stage, ordered_on=yesterday, delivery_on=deadlines.get(stage)
            ) for stage in Order.Status.values
        }
        for stage, order in orders.items():
            with self.subTest(stage=stage):
                self.assertEqual(self.orders(status=stage), [order])
        self.customer.orders.create(
            garment="dress", ordered_on=yesterday, status="delivered", delivered_at=timezone.now() - timedelta(days=1)
        )
        working = [orders[key] for key in ("cutting", "sewing", "fitting", "adjustment")]
        self.assertCountEqual(self.orders(status="in_progress"), working)
        self.assertCountEqual(self.orders(status="open"), [orders["pending"], *working, orders["ready"]])
        for status, stage in (("overdue", "sewing"), ("due_today", "ready"), ("delivered_today", "delivered")):
            self.assertEqual(self.orders(status=status), [orders[stage]])

    def test_assignment_search_and_filter_options_respect_shop_and_branch(self):
        assigned = self.customer.orders.create(garment="shirt", assigned_to=self.staff)
        waiting = self.customer.orders.create(garment="shirt")
        other = Customer.objects.create(branch=self.owner.branch, full_name="Liya")
        other.orders.create(garment="dress", assigned_to=self.owner)
        outside = Shop.objects.create(name="Elsewhere", status="active")
        foreign = User.objects.create_user(username="foreign", branch=Branch.objects.create(shop=outside, name="West"))
        self.assertEqual(self.orders(tailor=self.staff.pk, q="liya", status="pending"), [assigned])
        self.assertEqual(self.orders(tailor=self.staff.pk, q="unrelated"), [])
        self.assertEqual(self.orders(tailor=self.staff.pk, branch=other.branch_id), [])
        self.assertEqual(self.orders(tailor="unassigned", customer=self.customer.pk), [waiting])
        for params in ({"status": "unknown"}, {"tailor": "invalid"}, {"tailor": foreign.pk}):
            self.assertEqual(self.client.get(self.url, params).status_code, 404)
        self.client.force_login(self.staff)
        page = self.client.get(self.url, {"tailor": self.staff.pk})
        self.assertEqual(list(page.context["tailors"]), [self.staff])
        self.assertEqual(list(page.context["page"]), [assigned])
        self.assertEqual(self.client.get(self.url, {"tailor": self.owner.pk}).status_code, 404)

    def test_archived_customer_keeps_order_history_outside_active_status_results(self):
        order = self.customer.orders.create(garment="shirt", status="ready")
        self.customer.is_archived = True
        self.customer.save(update_fields=["is_archived"])
        self.assertEqual(self.orders(status="ready"), [])
        self.assertEqual(self.orders(customer=self.customer.pk, status="ready"), [order])
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url, {"customer": self.customer.pk, "status": "ready"}).status_code, 404)

    def test_archive_pagination_and_clear_link_keep_customer_context(self):
        for _ in range(21):
            self.customer.orders.create(garment="shirt", assigned_to=self.staff, status="cutting", is_archived=True)
        params = {"customer": self.customer.pk, "archived": 1, "status": "cutting", "tailor": self.staff.pk,
                  "branch": self.staff.branch_id, "q": "Liya"}
        response = self.client.get(self.url, params)
        query = urlencode(params).replace("&", "&amp;")
        self.assertContains(response, f'href="?{query}&amp;page=2"')
        self.assertContains(response, f'href="{self.url}?customer={self.customer.pk}&amp;archived=1"')
        self.assertContains(response, f'value="{self.staff.pk}" selected')
        self.assertContains(response, 'value="cutting" selected')
        self.assertEqual(len(self.orders(**params, page=2)), 1)
