import errno
import json
import smtplib
import socket
import ssl
from http.client import HTTPException
from unittest.mock import patch

from django.core import mail
from django.test import SimpleTestCase, override_settings
from django.utils import translation

from .delivery import MAX_RESPONSE_BYTES, VerificationEmailError, available_channels, send_code


@override_settings(
    EMAIL_HOST="smtp.example.com", EMAIL_PORT=587, DEFAULT_FROM_EMAIL="tailor@example.com",
    EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="",
    SMS_API_URL="https://smsethiopia.et/api/sms/send", SMS_API_KEY="test-key",
)
class CodeDeliveryTests(SimpleTestCase):
    address = "owner@example.com"
    number = "+251911234567"

    def setUp(self):
        self.enterContext(translation.override("en"))

    @override_settings(EMAIL_HOST="", SMS_API_KEY="")
    def test_disabled_channels_do_not_send(self):
        self.assertEqual(available_channels(), [])
        with patch("shops.delivery.HTTPSConnection") as connect:
            self.assertFalse(send_code("sms", self.number, "012345"))
            self.assertFalse(send_code("email", self.address, "012345"))
            self.assertFalse(send_code("other", self.address, "012345"))
            connect.assert_not_called()
        self.assertEqual(mail.outbox, [])

    def test_recovery_email_uses_only_the_selected_recipient(self):
        self.assertEqual(available_channels(), ["email", "sms"])
        self.assertTrue(send_code("email", self.address, "012345"))
        message, = mail.outbox
        self.assertEqual(message.to, [self.address])
        self.assertEqual(message.from_email, "tailor@example.com")
        self.assertIn("password reset", message.subject)
        self.assertIn("012345", message.body)
        self.assertIn("10 minutes", message.body)
        self.assertTrue(send_code("email", self.address, "654321", verifying=True))
        self.assertIn("verification", mail.outbox[-1].subject)
        self.assertIn("654321", mail.outbox[-1].body)

    @override_settings(EMAIL_HOST_USER="test-username", EMAIL_HOST_PASSWORD="test-password")
    @patch("shops.delivery.send_mail")
    def test_email_failures_log_only_safe_categories(self, send):
        sensitive = "provider response test-password owner@example.com 012345"
        send.return_value = 0
        for error, reason in (
            (None, "No message sent"),
            (smtplib.SMTPAuthenticationError(535, sensitive), "authentication failed"),
            (smtplib.SMTPRecipientsRefused({self.address: (550, sensitive)}), "recipient refused"),
            (smtplib.SMTPSenderRefused(550, sensitive, self.address), "sender refused"),
            (ssl.SSLError(sensitive), "TLS negotiation failed"),
            (smtplib.SMTPNotSupportedError(sensitive), "feature unsupported"),
            (TimeoutError(sensitive), "timed out"),
            (smtplib.SMTPServerDisconnected(sensitive), "disconnected"),
            (smtplib.SMTPConnectError(421, sensitive), "421"),
            (socket.gaierror(socket.EAI_NONAME, sensitive), "DNS lookup failed"),
            (ConnectionRefusedError(sensitive), "connection refused"),
            (ConnectionResetError(sensitive), "connection reset"),
            (PermissionError(sensitive), "connection denied"),
            (OSError(errno.ENETUNREACH, sensitive), "network unreachable"),
            (OSError(errno.EHOSTUNREACH, sensitive), "network unreachable"),
            (OSError(errno.ENETDOWN, sensitive), "network unreachable"),
            (OSError(sensitive), "connection failed"),
            (smtplib.SMTPException(sensitive), "SMTP request failed"),
            (ValueError(sensitive), "Message preparation failed"),
        ):
            send.side_effect = error
            with self.subTest(reason=reason), self.assertLogs("shops.delivery", level="WARNING") as logs:
                self.assertFalse(send_code("email", self.address, "012345"))
            record, = logs.records
            self.assertIn(reason, record.getMessage())
            self.assertIsNone(record.exc_info)
            for secret in (
                "provider response", "test-username", "test-password", self.address, "012345",
                "tailor@example.com", "smtp.example.com", "Traceback",
            ):
                self.assertNotIn(secret, logs.output[0])

    @patch("shops.delivery.send_mail")
    def test_verification_distinguishes_network_failures_from_tls_and_smtp_rejections(self, send):
        for error, feedback in (
            (OSError(errno.ENETUNREACH, "private"), "Could not reach"),
            (socket.gaierror(socket.EAI_NONAME, "private"), "Could not reach"),
            (TimeoutError("private"), "took too long"),
            (smtplib.SMTPServerDisconnected("private"), "disconnected"),
            (ssl.SSLError("private"), "secure connection"),
            (smtplib.SMTPDataError(554, b"private"), "check the server terminal"),
        ):
            with self.subTest(feedback=feedback), self.assertLogs("shops.delivery", level="WARNING"):
                send.side_effect = error
                with self.assertRaisesRegex(VerificationEmailError, feedback) as raised:
                    send_code("email", self.address, "012345", verifying=True)
                self.assertNotIn("private", str(raised.exception))

    def test_gmail_requires_nonblank_credentials_but_private_relays_can_be_anonymous(self):
        self.assertIn("email", available_channels())
        for host in ("smtp.gmail.com", "SMTP.GOOGLEMAIL.COM."):
            with self.settings(EMAIL_HOST=host):
                self.assertNotIn("email", available_channels())
                with self.settings(EMAIL_HOST_USER=" ", EMAIL_HOST_PASSWORD="  "):
                    self.assertNotIn("email", available_channels())
                with self.settings(EMAIL_HOST_USER=self.address, EMAIL_HOST_PASSWORD="test-password"):
                    self.assertIn("email", available_channels())

    def test_email_requires_complete_configuration(self):
        for values in (
            {"DEFAULT_FROM_EMAIL": ""}, {"EMAIL_HOST_USER": "missing-password"},
            {"EMAIL_PORT": 0}, {"EMAIL_BACKEND": "django.core.mail.backends.console.EmailBackend"},
        ):
            with self.subTest(values=values), self.settings(**values):
                self.assertEqual(available_channels(), ["sms"])
                self.assertFalse(send_code("email", self.address, "012345"))

    @patch("shops.delivery.HTTPSConnection")
    def test_sms_ethiopia_posts_key_number_and_text(self, connect):
        connection = connect.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b'{"status":"success","message":"Accepted Successfully"}'
        self.assertTrue(send_code("sms", self.number, "012345"))
        connect.assert_called_once_with("smsethiopia.et", timeout=5)
        method, path, body, headers = connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/api/sms/send"))
        self.assertEqual(headers, {"KEY": "test-key", "Content-Type": "application/json"})
        payload = json.loads(body)
        self.assertEqual(set(payload), {"msisdn", "text"})
        self.assertEqual(payload["msisdn"], "251911234567")
        self.assertIn("password reset code is 012345", payload["text"])
        connection.close.assert_called_once()
        response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
        response.status = 202
        response.read.return_value = b'{"sent": true}'
        with self.settings(SMS_API_URL="https://smsethiopia.com/api/sms/send"):
            self.assertTrue(send_code("sms", "+251711234567", "123456", verifying=True))
        connect.assert_called_with("smsethiopia.com", timeout=5)
        payload = json.loads(connection.request.call_args.args[2])
        self.assertEqual(payload["msisdn"], "251711234567")
        self.assertIn("verification code is 123456", payload["text"])

    @patch("shops.delivery.HTTPSConnection")
    def test_rejects_insecure_or_invalid_sms_endpoints(self, connect):
        for url in (
            "", "http://smsethiopia.et/api/sms/send", "https://smsethiopia.et@example.com/api/sms/send",
            "https://smsethiopia.et/api/other", "https://smsethiopia.et.example.com/api/sms/send",
        ):
            with self.subTest(url=url), self.settings(SMS_API_URL=url):
                self.assertEqual(available_channels(), ["email"])
                self.assertFalse(send_code("sms", self.number, "012345"))
        connect.assert_not_called()

    @patch("shops.delivery.HTTPSConnection")
    def test_malformed_sms_does_not_reach_gateway(self, connect):
        for number in ("", "+251111234567", "0911234567", "+251911234567\n", self.address):
            self.assertFalse(send_code("sms", number, "012345"))
        self.assertFalse(send_code("sms", self.number, "invalid code"))
        connect.assert_not_called()

    @patch("shops.delivery.HTTPSConnection")
    def test_sms_negative_or_malformed_result_fails_even_on_http_200(self, connect):
        response = connect.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        for body in (
            b"", b"not JSON", b"[]", b"{}", b'{"status":"failed"}', b'{"sent":false}',
            b'{"status":"success","sent":false}', b'{"status":"error","sent":true}',
            b'{"sent":"true"}', b'{"sent":true,"error":"blocked"}', b"[" * 2000,
            b'{"status":"success"}' + b" " * MAX_RESPONSE_BYTES,
        ):
            with self.subTest(body=body[:40]):
                response.read.return_value = body
                self.assertFalse(send_code("sms", self.number, "012345"))

    @patch("shops.delivery.HTTPSConnection")
    def test_sms_redirects_and_delivery_failures_are_not_retried(self, connect):
        connection = connect.return_value
        response = connection.getresponse.return_value.__enter__.return_value
        for status in (302, 401, 503):
            response.status = status
            self.assertFalse(send_code("sms", self.number, "012345"))
        for error in (TimeoutError, HTTPException):
            connection.request.side_effect = error
            self.assertFalse(send_code("sms", self.number, "012345"))
        self.assertEqual(connection.request.call_count, 5)
        self.assertEqual(connection.close.call_count, 5)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_USE_SSL=True,
    EMAIL_USE_TLS=False, EMAIL_HOST="smtp.gmail.com", EMAIL_PORT=465,
    EMAIL_HOST_USER="sender@example.com", EMAIL_HOST_PASSWORD="fake-password",
    DEFAULT_FROM_EMAIL="sender@example.com", SMS_API_KEY="",
)
class SMTPDeliveryTests(SimpleTestCase):
    private = "provider response fake-password owner@example.com 012345"

    def setUp(self):
        self.enterContext(patch("django.core.mail.utils.DNS_NAME.get_fqdn", return_value="localhost"))
        self.plain = self.enterContext(patch("smtplib.SMTP"))
        self.connect = self.enterContext(patch("smtplib.SMTP_SSL"))
        self.smtp = self.connect.return_value

    def tearDown(self):
        self.plain.assert_not_called()

    def send(self):
        return send_code("email", "owner@example.com", "012345")

    def assert_safe_failure(self, *reasons):
        with self.assertLogs("shops.delivery", level="WARNING") as logs:
            self.assertFalse(self.send())
        output = "\n".join(logs.output)
        for reason in reasons:
            self.assertIn(reason, output)
        for secret in ("provider response", "fake-password", "@", "012345", "Traceback"):
            self.assertNotIn(secret, output)

    def test_open_disconnect_retries_once_then_submits_once(self):
        self.connect.side_effect = [smtplib.SMTPServerDisconnected(self.private), self.smtp]
        self.assertTrue(self.send())
        self.assertEqual(self.connect.call_count, 2)
        self.smtp.login.assert_called_once_with("sender@example.com", "fake-password")
        self.smtp.sendmail.assert_called_once()

    def test_second_open_disconnect_stops_before_submission(self):
        self.connect.side_effect = smtplib.SMTPServerDisconnected(self.private)
        self.assert_safe_failure("disconnected")
        self.assertEqual(self.connect.call_count, 2)
        self.smtp.sendmail.assert_not_called()

    def test_greeting_rejection_is_not_retried(self):
        self.connect.side_effect = smtplib.SMTPConnectError(421, self.private)
        self.assert_safe_failure("421")
        self.connect.assert_called_once()
        self.smtp.sendmail.assert_not_called()

    def test_authentication_rejection_is_not_retried(self):
        self.smtp.login.side_effect = smtplib.SMTPAuthenticationError(535, self.private)
        self.assert_safe_failure("authentication failed")
        self.connect.assert_called_once()
        self.smtp.login.assert_called_once()
        self.smtp.sendmail.assert_not_called()

    def test_timeout_while_waiting_for_submission_reply_is_not_retried(self):
        error = smtplib.SMTPServerDisconnected(self.private)
        error.__context__ = TimeoutError(self.private)
        self.smtp.sendmail.side_effect = error
        self.assert_safe_failure("timed out", "Stage=send")
        self.connect.assert_called_once()
        self.smtp.sendmail.assert_called_once()

    def test_quit_failure_does_not_invalidate_an_accepted_message(self):
        self.smtp.quit.side_effect = OSError(self.private)
        self.assertTrue(self.send())
        self.connect.assert_called_once()
        self.smtp.sendmail.assert_called_once()
        self.smtp.quit.assert_called_once()
