from datetime import datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Branch, Customer, Order, Shop, User
from .tracking_dashboard import tracking_summary


class TrackingDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        shop = Shop.objects.create(name="Silk", status="active", plan="standard")
        main = Branch.objects.create(shop=shop, name="Bole")
        second = Branch.objects.create(shop=shop, name="Piazza")
        cls.owner = User.objects.create_user(username="owner", full_name="Sara", branch=main, is_owner=True)
        cls.tailor = User.objects.create_user(username="tailor", full_name="Abel", branch=second)
        cls.customer = Customer.objects.create(branch=second, full_name="Selam")

    def test_counts_use_local_delivery_time_and_keep_closed_orders_out_of_workload(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)
        midnight = timezone.make_aware(datetime.combine(today, time.min))
        status = Order.Status
        for stage in (status.CUTTING, status.SEWING, status.FITTING, status.ADJUSTMENT):
            self.customer.orders.create(garment="shirt", status=stage, assigned_to=self.tailor)
        self.customer.orders.create(garment="shirt", ordered_on=yesterday, delivery_on=yesterday)
        self.customer.orders.create(garment="shirt", status=status.READY, delivery_on=today)
        self.customer.orders.create(garment="shirt", status=status.CANCELLED, delivery_on=today)
        for instant in (midnight - timedelta(seconds=1), midnight):
            self.customer.orders.create(
                garment="shirt", ordered_on=yesterday, delivery_on=yesterday, assigned_to=self.tailor,
                status=status.DELIVERED, delivered_at=instant,
            )
        with self.assertNumQueries(1):
            tracking = tracking_summary(self.customer.orders.all(), today)
        counts = {key: count for key, label, count in tracking["metrics"]}
        self.assertEqual(counts, {
            "pending": 1, "in_progress": 4, "ready": 1, "overdue": 1, "due_today": 1, "delivered_today": 1,
        })
        self.assertEqual(tracking["unassigned"], 2)
        with self.assertNumQueries(1):
            workloads = [(row["assigned_to_id"], row["order_count"]) for row in tracking["workload"]]
        self.assertEqual(workloads, [(self.tailor.pk, 4)])

    def test_dashboard_scopes_counts_and_shows_assignment_links_only_to_owner(self):
        self.customer.orders.create(garment="shirt", assigned_to=self.tailor)
        self.customer.orders.create(garment="shirt", is_archived=True)
        main = Customer.objects.create(branch=self.owner.branch, full_name="Liya")
        main.orders.create(garment="shirt")
        archived = Customer.objects.create(branch=self.tailor.branch, full_name="Lola", is_archived=True)
        archived.orders.create(garment="shirt")
        outside = Shop.objects.create(name="Other", status="active")
        foreign = Customer.objects.create(branch=Branch.objects.create(shop=outside, name="East"), full_name="Fana")
        foreign.orders.create(garment="shirt")
        self.client.force_login(self.owner)
        page = self.client.get(reverse("dashboard"), HTTP_ACCEPT_LANGUAGE="am")
        self.assertEqual(page.context["tracking"]["pending"], 2)
        self.assertContains(page, "በሥራ ላይ")
        self.assertContains(page, f'{reverse("order_list")}?status=pending')
        self.assertContains(page, "?status=open&amp;tailor=unassigned")
        self.assertContains(page, f"?status=open&amp;tailor={self.tailor.pk}&amp;branch={self.tailor.branch_id}")
        for params, customer in (
            ({"tailor": self.tailor.pk, "branch": self.tailor.branch_id}, self.customer),
            ({"tailor": "unassigned"}, main),
        ):
            result = self.client.get(reverse("order_list"), {"status": "open", **params})
            self.assertEqual([order.customer_id for order in result.context["page"]], [customer.pk])
        self.client.force_login(self.tailor)
        page = self.client.get(reverse("dashboard"))
        self.assertEqual(page.context["tracking"]["pending"], 1)
        self.assertNotContains(page, "tailor=")
