import base64
import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from Cryptodome.Signature import eddsa
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from django.utils import timezone

from .issuer import issue_license, public_value, read_signing_key
from .licensing import (
    MAX_LICENSE_BYTES, LicenseError, device_id, signed_bytes, validate_device_id, verify_license,
)
from .models import Shop


class LicenseSigningTests(SimpleTestCase):
    device = "AB" * 32

    def setUp(self):
        # Every test has an independent, disposable issuer and public key.
        root = Path(self.enterContext(TemporaryDirectory()))
        self.private = root / ".licenses" / "signing.pem"
        self.module = root / "config" / "customer_key.py"
        self.module.parent.mkdir()
        self.enterContext(self.settings(BASE_DIR=root, SIGNING_KEY_PATH=self.private))
        call_command("license_keys", stdout=StringIO())
        self.public = public_value(read_signing_key())
        key_module = SimpleNamespace(PUBLIC_KEY=self.public)
        self.enterContext(patch.dict("sys.modules", {"config.customer_key": key_module}))
        self.shop = Shop(
            name="ቦሌ ልብስ ስፌት", status=Shop.Status.ACTIVE, plan=Shop.Plan.STANDARD,
            expires_on=timezone.localdate(),
        )

    def verify(self, data, device=None, today=None):
        return verify_license(data, self.public, device=device or self.device, today=today or timezone.localdate())

    def test_key_command_reuses_the_private_key_and_can_rebuild_the_public_file(self):
        original = self.private.read_bytes()
        self.module.rename(self.module.with_suffix(".backup"))
        call_command("license_keys", stdout=StringIO())
        self.assertEqual(original, self.private.read_bytes())
        self.assertIn(self.public, self.module.read_text())
        self.private.rename(self.private.with_suffix(".backup"))
        with self.assertRaises(CommandError):
            call_command("license_keys", stdout=StringIO())
        self.assertFalse(self.private.exists())

    def test_device_code_is_stable_and_fails_closed(self):
        machine = uuid4()
        with patch("shops.licensing._machine_id", return_value=machine.hex + "\n"):
            code = device_id()
        self.assertRegex(code, "^[0-9A-F]{64}$")
        self.assertNotIn(machine.hex.upper(), code)
        with patch("shops.licensing._machine_id", return_value=str(machine).upper()):
            self.assertEqual(device_id(), code)
        with patch("shops.licensing._machine_id", side_effect=OSError):
            with self.assertRaises(LicenseError) as caught:
                device_id()
        self.assertEqual(caught.exception.code, "device_unavailable")
        with self.assertRaises(LicenseError):
            validate_device_id("abc")

    def test_windows_reads_the_64_bit_registry_even_for_a_32_bit_process(self):
        registry = MagicMock(KEY_READ=0x20019, KEY_WOW64_64KEY=0x100)
        registry.QueryValueEx.return_value = (str(uuid4()), 1)
        with patch.dict("sys.modules", {"winreg": registry}), patch("sys.platform", "win32"):
            self.assertRegex(device_id(), "^[0-9A-F]{64}$")
        registry.OpenKey.assert_called_once_with(
            registry.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, 0x20119
        )
        registry.QueryValueEx.assert_called_once_with(
            registry.OpenKey.return_value.__enter__.return_value, "MachineGuid"
        )

    def test_license_round_trip_binding_and_inclusive_expiration(self):
        data = issue_license(self.shop, self.device.lower())
        payload = self.verify(data)
        self.assertEqual(payload["shop_id"], str(self.shop.pk))
        self.assertEqual(payload["shop_name"], self.shop.name)
        self.assertEqual(payload["max_branches"], 3)
        self.assertEqual(payload["max_users"], 10)
        with self.assertRaises(LicenseError) as caught:
            self.verify(data, device="FF" * 32)
        self.assertEqual(caught.exception.code, "wrong_device")
        with self.assertRaises(LicenseError) as caught:
            self.verify(data, today=self.shop.expires_on + timedelta(days=1))
        self.assertEqual(caught.exception.code, "expired")

    def test_issuer_checks_shop_and_can_issue_perpetual_unlimited_license(self):
        self.shop.expires_on -= timedelta(days=1)
        with self.assertRaises(LicenseError):
            issue_license(self.shop, self.device)
        self.shop.expires_on = None
        self.shop.plan = Shop.Plan.ENTERPRISE
        self.assertIsNone(self.verify(issue_license(self.shop, self.device))["max_users"])
        self.shop.status = "suspended"
        with self.assertRaises(LicenseError):
            issue_license(self.shop, self.device)

    def test_tampering_and_malformed_licenses_are_rejected(self):
        data = issue_license(self.shop, self.device)
        document = json.loads(data)
        document["payload"]["max_users"] = 100
        for invalid in (json.dumps(document).encode(), data + b" " * MAX_LICENSE_BYTES,
                        b'{"signature":"duplicate",' + data[1:], b'{}', b'[]', b'\xff', b'[' * 2000):
            with self.assertRaises(LicenseError):
                self.verify(invalid)
        with patch("config.customer_key.PUBLIC_KEY", "broken"):
            with self.assertRaises(LicenseError):
                issue_license(self.shop, self.device)

    def test_even_signed_data_must_follow_the_format(self):
        signer = eddsa.new(read_signing_key(), "rfc8032")
        data = issue_license(self.shop, self.device)
        for name, value in (
            ("max_users", False), ("max_branches", -1), ("version", 2), ("plan", "custom"),
            ("expires_on", "bad"), ("issued_at", None), ("shop_id", []), ("extra", 1),
        ):
            with self.subTest(field=name):
                doc = json.loads(data)
                doc["payload"][name] = value
                signature = signer.sign(signed_bytes(doc["payload"]))
                doc["signature"] = base64.b64encode(signature).decode("ascii")
                with self.assertRaises(LicenseError):
                    self.verify(json.dumps(doc).encode())

    def test_cli_does_not_overwrite_an_existing_file(self):
        output = self.private.parent / "customer.thlicense"
        args = ("issue_license", str(self.shop.pk), self.device, "--output", str(output))
        with patch.object(Shop.objects, "get", return_value=self.shop):
            call_command(*args, stdout=StringIO())
            payload = self.verify(output.read_bytes())
            self.assertEqual(payload["device_id"], self.device)
            with self.assertRaises(CommandError):
                call_command(*args, stdout=StringIO())
