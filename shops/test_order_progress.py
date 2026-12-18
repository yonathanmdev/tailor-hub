from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .ethiopian import format_date, input_date
from .models import Branch, Customer, Order, OrderStatusChange, Shop, User


class OrderProgressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.shop = Shop.objects.create(name="Threads", status="active", plan="standard")
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.other = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(username="owner", branch=cls.main, is_owner=True, full_name="Sara K.")
        cls.staff = User.objects.create_user(username="abel", branch=cls.main, full_name="Abel T.")
        cls.second = User.objects.create_user(username="mimi", branch=cls.other)
        other_shop = Shop.objects.create(name="Other", status="active")
        foreign = Branch.objects.create(shop=other_shop, name="Bole")
        cls.foreign = User.objects.create_user(username="elsewhere", branch=foreign, is_owner=True)
        cls.customer = Customer.objects.create(branch=cls.main, full_name="Lia")
        cls.today = timezone.localdate()
        cls.order = cls.customer.orders.create(
            garment="shirt", created_by=cls.owner, assigned_to=cls.staff, delivery_on=cls.today,
        )
        cls.detail = reverse("order_detail", args=[cls.order.pk])
        cls.edit = reverse("order_edit", args=[cls.order.pk])
        cls.progress = reverse("order_progress", args=[cls.order.pk])
        cls.add = reverse("order_add", args=[cls.customer.pk])

    def setUp(self):
        self.client.force_login(self.owner)

    def change(self, status, **data):
        response = self.client.post(self.progress, {"status": status, **data})
        self.assertRedirects(response, self.detail, fetch_redirect_response=False)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, status)

    def test_owner_can_assign_during_creation_and_keep_a_snapshot(self):
        data = {"ordered_on": input_date(self.today), "garment": "dress", "quantity": 1, "assigned_to": self.staff.pk}
        self.assertEqual(self.client.post(self.add, data).status_code, 302)
        order = self.customer.orders.get(garment="dress")
        self.assertEqual((order.status, order.assigned_to), ("pending", self.staff))
        event = order.history.get()
        self.assertEqual((event.changed_by, event.previous_status, event.assigned_name), (self.owner, "", "Abel T."))
        self.staff.full_name = "New name"
        self.staff.save(update_fields=["full_name"])
        self.assertEqual(order.history.get().assigned_name, "Abel T.")
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(self.add), 'name="assigned_to"')
        self.client.post(self.add, {**data, "garment": "skirt", "status": "delivered"})
        staff_order = self.customer.orders.get(garment="skirt")
        self.assertIsNone(staff_order.assigned_to)
        self.assertEqual(staff_order.status, "pending")

    def test_staff_workflow_with_fitting_loop_delivery_and_owner_correction(self):
        self.client.force_login(self.staff)
        for status in ("cutting", "sewing", "fitting", "adjustment", "fitting", "ready", "delivered"):
            self.change(status, note="Size checked <b>ok</b>")
        self.assertEqual(self.order.history.count(), 8)
        self.assertEqual(self.order.assigned_to, self.staff)
        self.assertIsNotNone(self.order.delivered_at)
        self.assertFalse(self.order.is_due_today)
        latest = self.order.history.first()
        self.assertEqual((latest.previous_status, latest.status, latest.changed_by), ("ready", "delivered", self.staff))
        page = self.client.get(self.detail, HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(page, "የተሰጠ")
        self.assertContains(page, "Size checked &lt;b&gt;ok&lt;/b&gt;")
        self.assertContains(page, "Abel T.")
        self.assertContains(self.client.get(self.detail), format_date(latest.created_at))
        self.assertNotContains(page, 'name="status"')
        self.assertEqual(self.client.post(self.progress, {"status": "ready"}).status_code, 403)
        self.assertEqual(self.client.get(self.edit).status_code, 403)
        self.assertNotContains(self.client.get(reverse("schedule")), self.order.number)
        self.assertEqual(self.client.get(reverse("dashboard")).context["schedule"]["deliveries"], 0)
        self.client.force_login(self.owner)
        self.change("ready", note="Entered in error")
        self.assertIsNone(self.order.delivered_at)
        self.assertTrue(self.order.is_due_today)
        self.assertContains(self.client.get(reverse("schedule")), self.order.number)
        self.change("cancelled")
        self.assertFalse(self.order.is_overdue)
        self.assertNotContains(self.client.get(reverse("schedule")), self.order.number)
        self.change("pending")
        self.assertEqual(self.order.history.count(), 11)

    def test_staff_can_skip_fitting_but_cannot_assign_cancel_or_skip_directly_to_delivery(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.progress).status_code, 405)
        self.assertNotContains(self.client.get(self.detail), 'name="assigned_to"')
        for data in ({"status": "cancelled"}, {"status": "cutting", "assigned_to": self.owner.pk}):
            self.assertEqual(self.client.post(self.progress, data).status_code, 403)
        page = self.client.post(self.progress, {"status": "delivered"})
        self.assertIn("status", page.context["progress_form"].errors)
        self.assertEqual(self.order.history.count(), 1)
        for status in ("cutting", "sewing", "ready"):
            self.change(status)
        self.assertTrue(self.order.is_due_today)

    def test_tenant_and_branch_restrictions_archives_and_expiry(self):
        for user in (self.foreign, self.second):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.progress, {"status": "cutting"}).status_code, 404)
        self.client.force_login(self.owner)
        for record in (self.customer, self.order):
            record.is_archived = True
            record.save(update_fields=["is_archived"])
            self.assertNotContains(self.client.get(self.detail), 'name="status"')
            self.assertEqual(self.client.post(self.progress, {"status": "cutting"}).status_code, 404)
            record.is_archived = False
            record.save(update_fields=["is_archived"])
        self.shop.expires_on = self.today - timedelta(days=1)
        self.shop.save()
        self.assertIn(reverse("login"), self.client.post(self.progress, {"status": "cutting"}).url)
        self.assertEqual(self.order.history.count(), 1)

    def test_ineligible_tailors_rejected_on_create_and_progress_update(self):
        inactive = User.objects.create_user(username="inactive", branch=self.main, is_active=False)
        for user in (self.second, self.foreign, inactive):
            data = {"assigned_to": user.pk, "ordered_on": input_date(self.today), "garment": "shirt", "quantity": 1}
            self.assertIn("assigned_to", self.client.post(self.add, data).context["form"].errors)
            result = self.client.post(self.progress, {"status": "cutting", "assigned_to": user.pk})
            self.assertIn("assigned_to", result.context["progress_form"].errors)
            with self.assertRaises(ValidationError):
                self.customer.orders.create(garment="shirt", assigned_to=user)
        self.assertEqual(self.customer.orders.count(), 1)
        self.assertEqual(self.order.history.count(), 1)

    def test_reassignment_unassignment_and_team_transfer_leave_a_trail(self):
        self.change("pending", assigned_to=self.owner.pk, note="Covering shift")
        event = self.order.history.first()
        self.assertEqual((event.previous_assigned_name, event.assigned_name), ("Abel T.", "Sara K."))
        self.change("pending", assigned_to="")
        self.assertIsNone(self.order.assigned_to)
        self.change("cutting", assigned_to=self.staff.pk)
        self.staff.branch = self.other
        self.staff.save(update_fields=["branch"])
        self.order.refresh_from_db()
        self.assertIsNone(self.order.assigned_to)
        event = self.order.history.first()
        self.assertEqual((event.previous_assigned_name, event.assigned_name, event.status), ("Abel T.", "", "cutting"))
        self.assertIsNone(event.changed_by)

    def test_deactivation_and_customer_transfer_clear_assignment_without_losing_status(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])
        self.order.refresh_from_db()
        self.assertIsNone(self.order.assigned_to)
        self.change("sewing", assigned_to=self.owner.pk)
        self.customer.branch = self.other
        self.customer.save()
        self.order.refresh_from_db()
        self.assertIsNone(self.order.assigned_to)
        self.assertEqual(self.order.status, "sewing")
        self.change("sewing", assigned_to=self.second.pk)
        self.assertEqual(self.order.assigned_to, self.second)

    def test_assignment_history_distinguishes_identical_full_names(self):
        colleague = User.objects.create_user(username="abel2", branch=self.main, full_name=self.staff.full_name)
        self.change("pending", assigned_to=colleague.pk)
        change = self.order.history.first()
        self.assertEqual((change.previous_assigned_name, change.assigned_name), ("abel", "abel2"))

    def test_stale_duplicate_invalid_and_oversized_changes_do_not_write_history(self):
        revision = self.client.get(self.detail).context["progress_form"].initial["revision"]
        self.change("cutting")
        for payload in ({"status": "ready", "revision": revision}, {"status": "cutting"},
                        {"status": "not-a-status"}, {"status": "ready", "note": "n" * 501}):
            page = self.client.post(self.progress, payload)
            self.assertTrue(page.context["progress_form"].errors)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "cutting")
        self.assertEqual(self.order.history.count(), 2)

    def test_atomic_history_database_constraints_and_no_duplicate_events_for_edits(self):
        self.order.notes = "Only an order edit"
        self.order.save()
        self.assertEqual(self.order.history.count(), 1)
        with patch.object(OrderStatusChange, "save", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            self.order.status = "cutting"
            self.order.save(actor=self.owner)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")
        for data in ({"status": "bad"}, {"status": "delivered"}, {"delivered_at": timezone.now()}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                Order.objects.filter(pk=self.order.pk).update(**data)
