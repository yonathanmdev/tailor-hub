"""One-time codes for contact verification and shop account recovery."""
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from math import ceil
from threading import BoundedSemaphore

from django.db import connections, transaction
from django.utils import timezone, translation
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.debug import sensitive_variables

from . import delivery
from .backends import ShopBackend
from .models import RecoveryCode, User

CONTACT_FIELDS = {"email": "recovery_email", "sms": "recovery_phone"}
LIFETIME = timedelta(minutes=10)
WINDOW = timedelta(minutes=15)
COOLDOWN = timedelta(seconds=60)
MAX_SENDS = 3
MAX_REQUESTS_PER_IP = 10
MAX_ATTEMPTS = 5


def fingerprint(purpose, value):
    return salted_hmac(f"shops.recovery.{purpose}", value, algorithm="sha256").hexdigest()


@sensitive_variables("value")
def digest(record, purpose, value):
    """Bind each secret to the account, contact, access state and specific request."""
    user = record.user
    return fingerprint(purpose, json.dumps([
        str(record.pk), record.channel, record.verifying, record.destination_hash,
        str(user.pk), user.username, str(user.branch_id), user.get_session_auth_hash(),
        user.recovery_email, user.recovery_phone, value,
    ]))


def eligible(user):
    return bool(
        user and user.is_active and not user.is_superuser and user.branch_id
        and user.has_usable_password() and ShopBackend().allowed_user(user)
    )


def wait_seconds(history, now, limit=MAX_SENDS, cooldown=COOLDOWN):
    """Wait until both the most recent cooldown and the rolling limit have expired."""
    dates = list(history.filter(created_at__gt=now - WINDOW).order_by("-created_at")
                 .values_list("created_at", flat=True)[:limit])
    if not dates:
        return 0
    deadline = dates[0] + cooldown
    if len(dates) == limit:
        deadline = max(deadline, dates[-1] + WINDOW)
    return max(0, ceil((deadline - now).total_seconds()))


def source_wait(source, now):
    return wait_seconds(RecoveryCode.objects.filter(source_hash=source), now, MAX_REQUESTS_PER_IP, timedelta())


def verification_wait(record, user, contact):
    """Include the latest IP event and time spent waiting for the delivery provider."""
    now = timezone.now()
    history = RecoveryCode.objects.filter(verifying=True)
    target = fingerprint("destination", contact.casefold())
    return max(
        source_wait(record.source_hash, now),
        wait_seconds(history.filter(user=user, channel=record.channel), now),
        wait_seconds(history.filter(destination_hash=target), now),
    )


@sensitive_variables("code", "destination")
@transaction.atomic
def issue_code(request, username, channel, *, contact=None):
    """Reserve a send before contacting a provider. SQLite transactions use IMMEDIATE."""
    now = timezone.now()
    history = RecoveryCode.objects
    history.filter(created_at__lte=now - WINDOW).delete()
    source = fingerprint("source", request.META.get("REMOTE_ADDR", "local"))
    verifying = contact is not None
    record = RecoveryCode(source_hash=source, channel=channel, created_at=now, verifying=verifying)
    if source_wait(source, now):
        return record, contact, None

    users = User.objects.select_for_update().select_related("branch__shop").filter(
        username=username, is_active=True, is_superuser=False, branch__isnull=False,
    )
    if verifying:
        users = users.filter(pk=request.user.pk, password=request.user.password,
                             session_version=request.user.session_version)
    user = users.first()
    destination = contact if verifying else getattr(user, CONTACT_FIELDS[channel], "")
    code = None
    if destination and eligible(user):
        target = fingerprint("destination", destination.casefold())
        # Verification has a separate budget so newly verified contacts work immediately.
        recent = history.filter(verifying=verifying)
        account = recent.filter(user=user)
        if verifying:
            account = account.filter(channel=channel)
        if not wait_seconds(account, now) and not wait_seconds(recent.filter(destination_hash=target), now):
            account.update(digest="")
            record.user = user
            record.destination_hash = target
            code = f"{secrets.randbelow(1_000_000):06d}"
            record.digest = digest(record, "code", code)
    # Count unknown usernames and suppressed requests towards the same IP limit.
    record.save()
    return record, destination, code


# Don't expose SMTP or SMS round-trip times to signed-out visitors. Bound the
# outstanding work, including queued messages, on this single-computer server.
_workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="recovery")
_slots = BoundedSemaphore(10)


@sensitive_variables("code", "destination")
def send_reserved_code(channel, destination, code, request_id, *, verifying=False):
    """A pending code stays unusable until the provider accepts the message."""
    reserved = RecoveryCode.objects.filter(pk=request_id)
    sent = False
    try:
        sent = delivery.send_code(channel, destination, code, verifying=verifying)
    finally:
        if sent:
            reserved.update(sent=True)
        else:
            reserved.update(digest="")
    return sent


@sensitive_variables("code", "destination")
def queue_reset(channel, destination, code, request_id):
    if not _slots.acquire(blocking=False):
        return False

    def deliver():
        try:
            with translation.override(language):
                send_reserved_code(channel, destination, code, request_id)
        finally:
            connections.close_all()
            _slots.release()

    language = translation.get_language()
    try:
        _workers.submit(deliver)
    except RuntimeError:
        _slots.release()
        return False
    return True


@sensitive_variables("code", "destination")
def request_reset(request, username, channel):
    record, destination, code = issue_code(request, username, channel)
    request.session.pop("reset_grant", None)
    request_id = str(record.pk)
    if code:
        if not queue_reset(channel, destination, code, record.pk):
            RecoveryCode.objects.filter(pk=record.pk).update(digest="")
    else:
        # A double submit during cooldown must not strand the first code.
        previous = request.session.get("reset_request")
        if previous and RecoveryCode.objects.filter(
            pk=previous, user__username=username, channel=channel, verifying=False,
        ).exists():
            request_id = previous
    # Always update the session cookie, including for unknown usernames and retries.
    request.session["reset_request"] = request_id


def active_code(request_id, *, verifying, lock=True):
    if not request_id:
        return None
    records = RecoveryCode.objects.select_related("user__branch__shop")
    if lock:
        records = records.select_for_update()
    record = records.filter(
        pk=request_id, verifying=verifying, created_at__gt=timezone.now() - LIFETIME,
        attempts__lt=MAX_ATTEMPTS, user__isnull=False, sent=True,
    ).exclude(digest="").first()
    if record and record.channel in delivery.available_channels() and eligible(record.user):
        return record
    return None


def save_contact(user, channel, destination):
    field = CONTACT_FIELDS[channel]
    setattr(user, field, destination)
    user.save(update_fields=[field])
    RecoveryCode.objects.filter(user=user).update(digest="")


@sensitive_variables("code", "grant", "contact")
@transaction.atomic
def verify_code(request, code, *, contact=None):
    """Consume a code once. Only a new session-bound grant can change a password."""
    key = "verify_request" if contact is not None else "reset_request"
    record = active_code(request.session.get(key), verifying=contact is not None)
    if not record:
        return False
    if contact is not None and (
        record.user_id != request.user.pk
        or record.destination_hash != fingerprint("destination", contact.casefold())
    ):
        return False
    if not constant_time_compare(record.digest, digest(record, "code", code)):
        record.attempts += 1
        if record.attempts >= MAX_ATTEMPTS:
            record.digest = ""
        record.save(update_fields=["attempts", "digest"])
        return False

    request.session.pop(key)
    if contact is not None:
        save_contact(record.user, record.channel, contact)
    else:
        grant = secrets.token_urlsafe(32)
        record.digest = digest(record, "grant", grant)
        record.save(update_fields=["digest"])
        request.session.cycle_key()
        request.session["reset_grant"] = [str(record.pk), grant]
    return True


@sensitive_variables("grant")
def authorized_user(request, *, lock=False):
    request_id, grant = request.session.get("reset_grant", (None, None))
    record = active_code(request_id, verifying=False, lock=lock)
    if record and constant_time_compare(record.digest, digest(record, "grant", grant)):
        return record.user
    return None
