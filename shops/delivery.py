"""Deliver recovery codes to a single address or phone number."""
import errno
import json
import logging
import re
import smtplib
import socket
import ssl
from contextlib import ExitStack, closing
from http.client import HTTPException, HTTPSConnection
from time import monotonic
from urllib.parse import urlsplit

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)

SMS_ENDPOINTS = (
    "https://smsethiopia.et/api/sms/send",
    "https://smsethiopia.com/api/sms/send",
)
MAX_RESPONSE_BYTES = 16 * 1024


class VerificationEmailError(Exception):
    """Safe feedback for a signed-in user verifying a personal address."""


def _timed_out(error):
    # smtplib wraps socket read timeouts in SMTPServerDisconnected.
    return isinstance(error, TimeoutError) or (
        isinstance(error, smtplib.SMTPServerDisconnected)
        and isinstance(error.__cause__ or error.__context__, TimeoutError)
    )


def _verification_error(error):
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return _("The email service rejected the sender's login. Ask the administrator to check the sending address and app password.")
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return _("The email service rejected this address. Check your personal email address.")
    if isinstance(error, ssl.SSLError):
        return _("The secure connection to the email service failed. Ask the administrator to check the TLS settings.")
    if _timed_out(error):
        return _("The email service took too long to respond. Please request a new code when the timer ends.")
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return _("The email service disconnected before confirming delivery. Please request a new code when the timer ends.")
    # Network-unreachable and DNS errors can be plain OSErrors. SMTP protocol
    # rejections also subclass OSError, but are not connectivity failures.
    if isinstance(error, smtplib.SMTPConnectError) or (
        isinstance(error, OSError) and not isinstance(error, smtplib.SMTPException)
    ):
        return _("Could not reach the email service. Check the server's internet connection and email settings.")
    return _("We could not send the verification email. Ask the administrator to check the server terminal.")


def available_channels():
    channels = []
    gmail = settings.EMAIL_HOST.strip().lower().rstrip(".") in ("smtp.gmail.com", "smtp.googlemail.com")
    has_credentials = bool(settings.EMAIL_HOST_USER.strip() and settings.EMAIL_HOST_PASSWORD.strip())
    anonymous_relay = not gmail and not settings.EMAIL_HOST_USER and not settings.EMAIL_HOST_PASSWORD
    if (
        settings.EMAIL_HOST.strip() and settings.DEFAULT_FROM_EMAIL.strip() and 0 < settings.EMAIL_PORT <= 65535
        and (has_credentials or anonymous_relay)
        and settings.EMAIL_BACKEND in (
            "django.core.mail.backends.smtp.EmailBackend",
            "django.core.mail.backends.locmem.EmailBackend",
        )
    ):
        channels.append("email")
    if settings.SMS_API_URL in SMS_ENDPOINTS and settings.SMS_API_KEY:
        channels.append("sms")
    return channels


def _email_failure_reason(error):
    # Exception messages can contain credentials, recipient addresses and codes.
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "SMTP authentication failed. Check credentials and app password."
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "SMTP recipient refused. Check the recipient address."
    if isinstance(error, smtplib.SMTPSenderRefused):
        return "SMTP sender refused. Check the authorized sender."
    if isinstance(error, ssl.SSLError):
        return "TLS negotiation failed. Check the certificate, port and TLS mode."
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return "SMTP feature unsupported. Check TLS and authentication support."
    if _timed_out(error):
        return "SMTP connection timed out. Check network access."
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "SMTP server disconnected."
    if isinstance(error, smtplib.SMTPConnectError):
        status = error.smtp_code
        if isinstance(status, int) and 100 <= status <= 599:
            return f"SMTP server rejected the connection (status {status})."
        return "SMTP server rejected the connection."
    if isinstance(error, smtplib.SMTPException):
        return "SMTP request failed. Check the provider's sending restrictions."
    if isinstance(error, (socket.gaierror, socket.herror)):
        return "SMTP DNS lookup failed. Check the hostname and the server's DNS settings."
    if isinstance(error, ConnectionRefusedError):
        return "SMTP connection refused. Check the port and outbound firewall rules."
    if isinstance(error, ConnectionResetError):
        return "SMTP connection reset. Check the TLS mode and network filters."
    if isinstance(error, PermissionError):
        return "SMTP connection denied. Check local network permissions and firewall rules."
    if isinstance(error, OSError):
        if error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
            return "SMTP network unreachable. Check the server's internet connection and routes."
        return "SMTP connection failed. Check the host, port and network access."
    return "Message preparation failed. Check mail settings and address format."


def _send_sms(destination, message):
    if not re.fullmatch(r"\+251[79][0-9]{8}", destination):
        return False
    url = urlsplit(settings.SMS_API_URL)
    payload = {"msisdn": destination[1:], "text": message}
    headers = {"Content-Type": "application/json", "KEY": settings.SMS_API_KEY}
    # Never follow redirects with the API key or code.
    with closing(HTTPSConnection(url.hostname, timeout=5)) as connection:
        connection.request("POST", url.path, json.dumps(payload).encode(), headers)
        with connection.getresponse() as response:
            if not 200 <= response.status < 300:
                return False
            body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        return False
    result = json.loads(body)
    if not isinstance(result, dict) or result.get("error") or result.get("success") is False:
        return False
    # SMS Ethiopia documents both response formats. Reject conflicting flags.
    return (
        ("status" in result or "sent" in result)
        and result.get("status", "success") == "success"
        and result.get("sent", True) is True
    )


def _open_email_connection(stack):
    # Retry only before submission. After send_mail starts, a lost reply
    # could mean the provider already accepted the message.
    try:
        return stack.enter_context(get_connection())
    except (smtplib.SMTPServerDisconnected, ConnectionResetError, TimeoutError):
        return stack.enter_context(get_connection())


def send_code(channel, destination, code, *, verifying=False):
    """Only signed-in verification receives an explanation of email errors."""
    if not isinstance(destination, str) or not destination or channel not in available_channels():
        return False
    if not isinstance(code, str) or not re.fullmatch("[0-9]+", code):
        return False
    if verifying:
        subject = _("Tailor Hub verification code")
        message = _("Your Tailor Hub contact verification code is %(code)s. It expires in 10 minutes. Do not share it.")
    else:
        subject = _("Tailor Hub password reset")
        message = _("Your Tailor Hub password reset code is %(code)s. It expires in 10 minutes. Do not share it.")
    started = monotonic()
    stage = "prepare"
    sent = False
    try:
        message %= {"code": code}
        if channel == "sms":
            return _send_sms(destination, message)
        with ExitStack() as stack:
            stage = "connect/login"
            connection = _open_email_connection(stack)
            stage = "send"
            sent = send_mail(
                subject, message, settings.DEFAULT_FROM_EMAIL, [destination], connection=connection,
            ) == 1
            stage = "close"
        if not sent:
            logger.warning("Recovery email failed. No message sent. Check the mail backend.")
        return sent
    except (OSError, HTTPException, ValueError, RecursionError, KeyError, TypeError) as error:
        if channel == "email":
            if sent:
                logger.info("Recovery email accepted. SMTP connection failed to close cleanly.")
                return True
            logger.warning("Recovery email failed. %s Stage=%s port=%d mode=%s elapsed=%.1fs",
                           _email_failure_reason(error), stage, settings.EMAIL_PORT,
                           "SSL" if settings.EMAIL_USE_SSL else "STARTTLS", monotonic() - started)
            if verifying:
                raise VerificationEmailError(_verification_error(error)) from None
        return False
