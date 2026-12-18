"""Exercise settings startup using only temporary installations and fake credentials."""
import os
from pathlib import Path
import runpy
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase


class DeliverySettingsTests(SimpleTestCase):
    old_exports = {
        "TAILOR_EMAIL_HOST": "smtp.old.example.com", "TAILOR_EMAIL_PORT": "2525",
        "TAILOR_EMAIL_SSL": "0", "TAILOR_EMAIL_FROM": "old@example.com",
        "TAILOR_EMAIL_USER": "old@example.com", "TAILOR_EMAIL_PASSWORD": "old-password",
        "SMS_API_URL": "https://smsethiopia.com/api/sms/send", "SMS_API_KEY": "old-key",
    }

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.settings_file = self.root / "app/config/settings.py"
        self.settings_file.parent.mkdir(parents=True)
        shutil.copyfile(Path(__file__).with_name("settings.py"), self.settings_file)
        self.env = self.root / "app/.env"

    def load(self, customer=False, **exports):
        with patch("config.edition.CUSTOMER", customer), patch.dict(
            os.environ, {"DJANGO_SECRET_KEY": "test", **exports}, clear=True
        ):
            config = runpy.run_path(str(self.settings_file), run_name="config.settings")
            self.assertEqual(dict(os.environ), {"DJANGO_SECRET_KEY": "test", **exports})
            return config

    def test_saved_gmail_and_sms_settings_ignore_complete_shell_exports(self):
        self.env.write_text(
            "# This file is private\n\nDJANGO_DEBUG=1\nTAILOR_EMAIL_HOST=smtp.gmail.com\n"
            "TAILOR_EMAIL_SSL=1\nTAILOR_EMAIL_PORT=465\nTAILOR_EMAIL_FROM=sender@example.com\n"
            "TAILOR_EMAIL_USER=sender@example.com\nTAILOR_EMAIL_PASSWORD='abcd efgh ijkl mnop'\n"
            "SMS_API_URL=https://smsethiopia.et/api/sms/send\nSMS_API_KEY = \"a#b=$c==\"\n",
            encoding="utf-8-sig",
        )
        original = self.env.read_bytes()
        loaded = self.load(**self.old_exports)
        self.assertEqual(self.env.read_bytes(), original)
        self.assertFalse(loaded["DEBUG"])
        self.assertEqual(loaded["EMAIL_HOST"], "smtp.gmail.com")
        self.assertEqual(loaded["DEFAULT_FROM_EMAIL"], "sender@example.com")
        self.assertEqual(loaded["EMAIL_HOST_USER"], "sender@example.com")
        self.assertEqual(loaded["EMAIL_HOST_PASSWORD"], "abcdefghijklmnop")
        self.assertEqual(loaded["EMAIL_PORT"], 465)
        self.assertTrue(loaded["EMAIL_USE_SSL"])
        self.assertFalse(loaded["EMAIL_USE_TLS"])
        self.assertEqual(loaded["SMS_API_URL"], "https://smsethiopia.et/api/sms/send")
        self.assertEqual(loaded["SMS_API_KEY"], "a#b=$c==")

    def test_shell_cannot_fill_missing_or_blank_delivery_settings(self):
        exports = dict(self.old_exports, TAILOR_EMAIL_SSL="1")
        for content, host in (
            (None, ""), ("", ""), ("TAILOR_EMAIL_HOST=smtp.gmail.com\n", "smtp.gmail.com"),
            ("TAILOR_EMAIL_PASSWORD=\nSMS_API_KEY=\n", ""),
        ):
            with self.subTest(content=content):
                if content is not None:
                    self.env.write_text(content)
                loaded = self.load(**exports)
                self.assertEqual(loaded["EMAIL_HOST"], host)
                self.assertEqual(loaded["EMAIL_PORT"], 587)
                self.assertFalse(loaded["EMAIL_USE_SSL"])
                self.assertTrue(loaded["EMAIL_USE_TLS"])
                self.assertEqual(loaded["SMS_API_URL"], "https://smsethiopia.et/api/sms/send")
                for key in ("EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD", "DEFAULT_FROM_EMAIL", "SMS_API_KEY"):
                    self.assertEqual(loaded[key], "")

    def test_single_export_cannot_override_a_saved_port_or_add_a_secret(self):
        self.env.write_text("TAILOR_EMAIL_PORT=465\nTAILOR_EMAIL_SSL=1\n")
        self.assertEqual(self.load(TAILOR_EMAIL_PORT="587")["EMAIL_PORT"], 465)
        self.assertEqual(self.load(TAILOR_EMAIL_PASSWORD="old-password")["EMAIL_HOST_PASSWORD"], "")
        self.assertEqual(self.load(SMS_API_KEY="old-key")["SMS_API_KEY"], "")

    def test_customer_only_reads_its_private_data_directory(self):
        self.env.write_text("SMS_API_KEY=developer\n")
        self.assertEqual(self.load(customer=True, **self.old_exports)["SMS_API_KEY"], "")
        (self.root / "data/.env").write_text("SMS_API_KEY=shop\n")
        self.assertEqual(self.load(customer=True, **self.old_exports)["SMS_API_KEY"], "shop")

    def test_missing_or_unreadable_file_allows_offline_startup(self):
        self.assertEqual(self.load()["EMAIL_HOST"], "")
        self.assertFalse(self.env.exists())
        self.env.write_bytes(b"SMS_API_KEY=secret\xff")
        with self.assertWarnsRegex(UserWarning, "Cannot read") as warning:
            self.assertEqual(self.load(**self.old_exports)["SMS_API_KEY"], "")
        self.assertNotIn("secret", str(warning.warning))
