from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .issuer import issue_license, public_value, read_signing_key
from .ethiopian import input_date
from .models import Branch, Customer, Shop, User
from .urls import common_urls, customer_urls


# Load the same URL list as the installed edition in a separate test URLconf.
urlpatterns = common_urls + customer_urls()


class SigningFixture(TestCase):
    device = "A1" * 32

    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root / "config").mkdir()
        self.enterContext(self.settings(SIGNING_KEY_PATH=root / ".licenses/signing.pem"))
        with self.settings(BASE_DIR=root):
            call_command("license_keys", stdout=StringIO())
        key = SimpleNamespace(PUBLIC_KEY=public_value(read_signing_key()))
        self.enterContext(patch.dict("sys.modules", {"config.customer_key": key}))
        self.issuer_shop = Shop(name="Tailor Studio", status=Shop.Status.ACTIVE, expires_on=timezone.localdate())


class AdminLicenseTests(SigningFixture):
    def setUp(self):
        super().setUp()
        self.issuer_shop.save()
        self.admin = User.objects.create_superuser(username="manager", full_name="Manager")
        self.url = reverse("admin:shops_shop_license", args=[self.issuer_shop.pk])

    def test_super_admin_must_post_valid_code_for_active_shop(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url), "Download license")
        self.assertContains(self.client.post(self.url, {"device": "1234"}), "all 64 characters")
        res = self.client.post(self.url, {"device": self.device})
        self.assertIn(".thlicense", res["Content-Disposition"])
        self.assertIn("no-store", res["Cache-Control"])
        self.assertIn(self.device.encode(), res.content)
        self.assertEqual(LogEntry.objects.get().user, self.admin)
        self.issuer_shop.status = Shop.Status.SUSPENDED
        self.issuer_shop.save()
        res = self.client.post(self.url, {"device": self.device})
        self.assertContains(res, "Only active shops")
        self.assertNotIn("Content-Disposition", res)

    def test_owner_cannot_issue_and_super_admin_needs_csrf(self):
        branch = Branch.objects.create(name="Home", shop=self.issuer_shop)
        self.client.force_login(User.objects.create_user(username="owner", is_owner=True, branch=branch))
        self.assertEqual(self.client.post(self.url, {"device": self.device}).status_code, 302)
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.admin)
        self.assertEqual(secure.post(self.url, {"device": self.device}).status_code, 403)
        self.assertFalse(LogEntry.objects.exists())


@override_settings(CUSTOMER_MODE=True, ROOT_URLCONF=__name__, LANGUAGE_CODE="en",
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ActivationTests(SigningFixture):
    account = dict(username="localuser", full_name="Owner", branch_name="Home",
                   password1="Linen-app-1225!", password2="Linen-app-1225!")

    def setUp(self):
        super().setUp()
        self.enterContext(patch("shops.licensing._machine_id", return_value="a1" * 16))
        from .licensing import device_id
        self.device = device_id()
        self.data = issue_license(self.issuer_shop, self.device)

    def upload(self, data, **fields):
        file = SimpleUploadedFile("test.thlicense", data)
        return self.client.post("/license/", {"license_file": file, **fields})

    def setup_shop(self):
        self.assertRedirects(self.upload(self.data, **self.account), "/login/")
        self.assertTrue(self.client.login(username="localuser", password=self.account["password1"]))
        return Shop.objects.get()

    def test_customers_require_the_licensed_device_and_survive_renewal(self):
        shop = self.setup_shop()
        add = reverse("customer_add")
        data = {"full_name": "Abel Taye", "branch": shop.branches.get().pk}
        response = self.client.post(add, data)
        customer = Customer.objects.get()
        detail = reverse("customer_detail", args=[customer.pk])
        self.assertRedirects(response, detail)
        self.assertContains(self.client.get(reverse("customer_list")), customer.full_name)
        self.assertEqual(shop.active_users.count(), 1)
        with patch("shops.licensing._machine_id", return_value="cd" * 16):
            self.assertEqual(self.client.get(detail).status_code, 302)
            self.assertEqual(self.client.post(add, data).status_code, 302)
        self.assertEqual(Customer.objects.count(), 1)
        self.issuer_shop.plan = Shop.Plan.STANDARD
        self.assertRedirects(self.upload(issue_license(self.issuer_shop, self.device)), "/login/")
        self.assertTrue(self.client.login(username="localuser", password=self.account["password1"]))
        self.assertContains(self.client.get(detail), customer.full_name)

    def test_measurement_access_tracks_offline_license_and_survives_renewal(self):
        shop = self.setup_shop()
        customer = Customer.objects.create(branch=shop.branches.get(), full_name="Liya Tola")
        chart_add = reverse("size_chart_add")
        chart = {"garment": "shirt", "size": "M", "unit": "cm", "chest": "94"}
        self.assertRedirects(self.client.post(chart_add, chart), reverse("size_charts"))
        add = reverse("measurement_add", args=[customer.pk])
        data = {
            "garment": "shirt", "unit": "cm", "measured_on": timezone.localdate(), "chest": "94.25",
            "standard_size": "M", "fit": "regular", "custom_name": "Pocket", "custom_value": "11.5",
        }
        response = self.client.post(add, data)
        record = customer.measurements.get()
        detail = reverse("measurement_detail", args=[customer.pk, record.pk])
        self.assertRedirects(response, detail)
        self.assertEqual(shop.active_users.count(), 1)
        with patch("shops.licensing._machine_id", return_value="cd" * 16):
            self.assertEqual(self.client.get(detail).status_code, 302)
            self.assertEqual(self.client.post(add, data).status_code, 302)
            self.assertEqual(self.client.get(reverse("size_charts")).status_code, 302)
            self.assertEqual(self.client.post(chart_add, {**chart, "size": "L"}).status_code, 302)
        self.assertEqual(customer.measurements.count(), 1)
        self.assertEqual(shop.size_charts.count(), 1)
        self.issuer_shop.expires_on += timedelta(days=30)
        self.assertRedirects(self.upload(issue_license(self.issuer_shop, self.device)), "/login/")
        self.assertTrue(self.client.login(username="localuser", password=self.account["password1"]))
        page = self.client.get(detail)
        for text in ("94.25", "Pocket", "11.5", "Regular fit"):
            self.assertContains(page, text)
        self.assertContains(self.client.get(reverse("size_charts")), "94 cm")

    def test_order_sizes_and_prices_survive_renewal_and_require_licensed_device(self):
        shop = self.setup_shop()
        customer = Customer.objects.create(branch=shop.branches.get(), full_name="Liya Tola")
        fitting = customer.measurements.create(garment="shirt", chest=92)
        add = reverse("order_add", args=[customer.pk])
        data = {
            "garment": "shirt", "measurement": fitting.pk, "ordered_on": timezone.localdate(),
            "quantity": 2, "unit_price": "125.75",
            "appointment_on": input_date(timezone.localdate()), "appointment_time": "09:45",
            "delivery_on": input_date(timezone.localdate() + timedelta(days=5)),
        }
        response = self.client.post(add, data)
        order = customer.orders.get()
        detail = reverse("order_detail", args=[order.pk])
        progress = reverse("order_progress", args=[order.pk])
        self.assertRedirects(response, detail)
        self.assertRedirects(self.client.post(progress, {"status": "cutting", "note": "Started cutting"}), detail)
        self.assertContains(self.client.get(reverse("order_list")), order.number)
        self.assertContains(self.client.get(reverse("schedule")), order.number, count=2)
        with patch("shops.licensing._machine_id", return_value="cd" * 16):
            self.assertEqual(self.client.get(reverse("schedule")).status_code, 302)
            self.assertEqual(self.client.post(progress, {"status": "sewing"}).status_code, 302)
            self.assertEqual(self.client.post(add, data).status_code, 302)
            self.assertEqual(self.client.get(detail).status_code, 302)
        self.assertEqual(customer.orders.count(), 1)
        self.assertEqual(shop.active_users.count(), 1)
        self.issuer_shop.expires_on += timedelta(days=30)
        self.assertRedirects(self.upload(issue_license(self.issuer_shop, self.device)), "/login/")
        self.assertTrue(self.client.login(username="localuser", password=self.account["password1"]))
        self.assertContains(self.client.get(detail), "251.50")
        self.assertContains(self.client.get(detail), "Started cutting")
        order.refresh_from_db()
        self.assertEqual(order.status, "cutting")
        self.assertEqual(order.history.count(), 2)
        self.assertContains(self.client.get(reverse("schedule")), "09:45")
        self.assertEqual(customer.orders.get().measurement_snapshot["sizes"], {"chest": "92.00"})

    def test_first_use_requires_local_signed_license(self):
        self.assertRedirects(self.client.get("/login/"), "/license/")
        self.assertContains(self.client.get("/license/"), self.device)
        with self.settings(LANGUAGE_CODE="am"):
            self.assertContains(self.client.get("/license/"), "የፈቃድ ፋይል")
        self.assertNotContains(self.client.get("/license/", REMOTE_ADDR="192.168.1.5"), self.device, status_code=403)
        for path in ("/admin/", "/register/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        for data in (b"?", b"x" * 8193, issue_license(self.issuer_shop, "00" * 32)):
            self.assertEqual(self.upload(data, **self.account).status_code, 200)
        self.assertFalse(Shop.objects.exists())
        self.assertFalse(User.objects.exists())
        self.assertFalse(Branch.objects.exists())
        shop = self.setup_shop()
        self.assertEqual(shop.pk, self.issuer_shop.pk)
        self.assertTrue(User.objects.get().is_owner)
        self.assertEqual(shop.branch_limit, 1)
        self.assertContains(self.client.get("/"), "Update license")
        self.client.logout()
        self.assertNotContains(self.client.get("/login/"), "Register a shop")

    def test_reject_wrong_shop_rollback_and_renew_without_replacing_data(self):
        shop = self.setup_shop()
        owner = User.objects.get()
        other = Shop(name="Elsewhere", status=Shop.Status.ACTIVE)
        self.assertContains(self.upload(issue_license(other, self.device)), "different shop")
        self.issuer_shop.plan = "standard"
        self.assertRedirects(self.upload(issue_license(self.issuer_shop, self.device)), "/login/")
        self.assertEqual(self.client.get("/").status_code, 302)
        owner.refresh_from_db()
        self.client.force_login(owner)
        self.assertContains(self.upload(self.data), "newer license")
        shop.refresh_from_db()
        self.assertEqual(shop.branch_limit, 3)
        Branch.objects.create(name="Second", shop=shop)
        self.issuer_shop.plan = "basic"
        self.assertContains(self.upload(issue_license(self.issuer_shop, self.device)), "existing branches")
        shop.refresh_from_db()
        self.assertEqual(shop.branch_limit, 3)
        self.assertEqual(shop.branches.count(), 2)
        self.assertEqual(shop.active_users.get(), owner)

    def test_license_enforced_after_sign_in_and_recoverable_after_expiry(self):
        shop = self.setup_shop()
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.issuer_shop.expires_on = tomorrow
        renewal = issue_license(self.issuer_shop, self.device)
        with patch("django.utils.timezone.localdate", return_value=tomorrow):
            self.assertEqual(self.client.get("/").status_code, 302)
            self.assertContains(self.client.get("/license/"), "expired")
            self.assertRedirects(self.upload(renewal), "/login/")
            self.assertTrue(self.client.login(username="localuser", password=self.account["password1"]))
            self.assertEqual(self.client.get("/").status_code, 200)
            with patch("shops.licensing._machine_id", return_value="cd" * 16):
                self.assertEqual(self.client.get("/").status_code, 302)
            Shop.objects.filter(pk=shop.pk).update(max_branches=500)
            self.assertEqual(self.client.get("/").status_code, 302)

    def test_no_staff_or_platform_admin_access_to_renewal(self):
        shop = self.setup_shop()
        staff = User.objects.create_user(username="staff", branch=shop.branches.get())
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/license/").status_code, 403)
        self.client.logout()
        User.objects.create_superuser(username="admin", password="unavailable")
        self.assertFalse(self.client.login(username="admin", password="unavailable"))
