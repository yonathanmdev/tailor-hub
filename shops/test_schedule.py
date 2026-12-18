from datetime import date, time, timedelta
from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .ethiopian import format_date, input_date
from .models import Branch, Customer, Order, Shop, User


class ScheduleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.url = reverse("schedule")
        cls.shop = Shop.objects.create(name="Silk Studio", plan=Shop.Plan.STANDARD, status=Shop.Status.ACTIVE)
        cls.main = Branch.objects.create(shop=cls.shop, name="Bole")
        cls.second = Branch.objects.create(shop=cls.shop, name="Piazza")
        cls.owner = User.objects.create_user(username="hana", branch=cls.main, is_owner=True)
        cls.staff = User.objects.create_user(username="abel", branch=cls.second)
        cls.customer = Customer.objects.create(branch=cls.second, full_name="Liya Taye")

    def setUp(self):
        self.client.force_login(self.owner)

    def order(self, customer=None, **fields):
        fields.setdefault("ordered_on", self.today - timedelta(days=7))
        return Order.objects.create(customer=customer or self.customer, garment="shirt", **fields)

    def events(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return [(event.pk, event.event_kind) for event in response.context["page"]]

    def test_orders_contribute_one_event_per_matching_date_in_time_order(self):
        tomorrow = self.today + timedelta(days=1)
        first = self.order(appointment_on=self.today, appointment_time=time(8, 5), delivery_on=self.today)
        later = self.order(appointment_on=self.today, appointment_time=time(13, 30))
        untimed = self.order(appointment_on=self.today)
        split = self.order(appointment_on=self.today - timedelta(days=1), delivery_on=tomorrow)
        self.order()
        todays_events = [
            (first.pk, "appointment"), (later.pk, "appointment"),
            (untimed.pk, "appointment"), (first.pk, "delivery"),
        ]
        self.assertEqual(self.events(), [*todays_events, (split.pk, "delivery")])
        self.assertEqual(self.events(day=input_date(self.today)), todays_events)
        self.assertEqual(self.events(past=1), [(split.pk, "appointment")])
        response = self.client.get(self.url, HTTP_ACCEPT_LANGUAGE="am")
        for text in ("08:05", "13:30", self.customer.full_name, self.second.name):
            self.assertContains(response, text)
        self.assertContains(response, '<span class="badge">የልብስ ሙከራ</span>', count=3, html=True)
        self.assertContains(response, '<span class="badge inactive">ቀጠሮ</span>', count=2, html=True)
        self.assertContains(response, reverse("order_detail", args=[first.pk]), count=2)
        self.assertNotContains(response, self.today.isoformat())
        dashboard = self.client.get(reverse("dashboard"), HTTP_ACCEPT_LANGUAGE="am")
        self.assertContains(dashboard, '<span>የልብስ ሙከራዎች <b>3</b></span>', html=True)
        self.assertContains(dashboard, '<span>ቀጠሮዎች <b>1</b></span>', html=True)

    def test_exact_ethiopian_day_can_find_a_past_delivery_and_reject_bad_day(self):
        order = self.order(ordered_on=date(2023, 9, 1), delivery_on=date(2023, 9, 11))
        self.order(delivery_on=self.today)
        self.assertEqual(self.events(day="06/13/2015"), [(order.pk, "delivery")])
        response = self.client.get(self.url, {"day": "06/13/2015"})
        self.assertContains(response, format_date(order.delivery_on))
        self.assertContains(response, 'value="06/13/2015"')
        self.assertNotContains(response, order.delivery_on.isoformat())
        response = self.client.get(self.url, {"day": "06/13/2016"})
        self.assertIn("day", response.context["form"].errors)
        self.assertEqual(list(response.context["page"]), [])

    def test_scope_updates_on_transfer_and_excludes_archived_orders_and_customers(self):
        other_shop = Shop.objects.create(name="Outside", status=Shop.Status.ACTIVE)
        foreign = Branch.objects.create(shop=other_shop, name="West")
        self.order(Customer.objects.create(branch=foreign, full_name="Other shop"), delivery_on=self.today)
        self.order(Customer.objects.create(
            branch=self.second, full_name="Inactive", is_archived=True,
        ), appointment_on=self.today)
        self.order(delivery_on=self.today, is_archived=True)
        active = self.order(delivery_on=self.today)
        self.assertEqual(self.events(), [(active.pk, "delivery")])
        self.assertEqual(self.events(branch=self.main.pk), [])
        self.assertEqual(self.client.get(self.url, {"branch": foreign.pk}).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.events(branch=self.main.pk), [(active.pk, "delivery")])
        self.customer.branch = self.main
        self.customer.save()
        self.assertEqual(self.events(), [])
        self.client.force_login(self.owner)
        self.assertEqual(self.events(branch=self.main.pk), [(active.pk, "delivery")])

    def test_pagination_preserves_day_and_branch_and_counts_both_events(self):
        for _ in range(11):
            self.order(appointment_on=self.today, delivery_on=self.today)
        params = {"day": input_date(self.today), "branch": self.second.pk}
        response = self.client.get(self.url, params)
        self.assertContains(response, f'href="?{urlencode(params).replace("&", "&amp;")}&amp;page=2"')
        first = list(response.context["page"])
        self.assertEqual(len(first), 20)
        self.assertTrue(all(row.event_kind == "appointment" for row in first[:11]))
        self.assertEqual(self.events(**params, page=2), [(row.pk, "delivery") for row in first[9:11]])

    def test_expiry_and_platform_access(self):
        self.client.force_login(User.objects.create_superuser(username="admin"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.owner)
        self.shop.expires_on = self.today - timedelta(days=1)
        self.shop.save()
        self.assertIn(reverse("login"), self.client.get(self.url).url)
