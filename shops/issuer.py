"""Private Ed25519 licensing functions, excluded from customer builds."""

import base64
import json
from pathlib import Path

from Cryptodome.PublicKey import ECC
from Cryptodome.Signature import eddsa
from django.conf import settings
from django.utils import timezone

from .licensing import LicenseError, signed_bytes, validate_device_id, verify_license


def read_signing_key():
    try:
        key = ECC.import_key(Path(settings.SIGNING_KEY_PATH).read_bytes())
    except (OSError, ValueError, TypeError, IndexError):
        raise LicenseError("key_unavailable") from None
    if key.curve != "Ed25519" or not key.has_private():
        raise LicenseError("key_unavailable")
    return key


def public_value(key):
    return base64.b64encode(key.public_key().export_key(format="raw")).decode("ascii")


def issue_license(shop, device: str) -> bytes:
    """Issue one signed snapshot of the active shop's current entitlement."""
    if shop.status != "active":
        raise LicenseError("inactive")
    if shop.is_trial:
        raise LicenseError("hosted_trial")
    device = validate_device_id(device)
    key = read_signing_key()
    try:
        from config.customer_key import PUBLIC_KEY
    except ImportError:
        raise LicenseError("key_unavailable") from None
    if public_value(key) != PUBLIC_KEY:
        raise LicenseError("key_unavailable")

    now = timezone.now()
    today = timezone.localdate(now)
    if shop.expires_on and shop.expires_on < today:
        raise LicenseError("expired")
    payload = {
        "version": 1,
        "shop_id": str(shop.pk),
        "shop_name": shop.name,
        "device_id": device,
        "plan": shop.plan,
        "max_branches": shop.branch_limit,
        "max_users": shop.user_limit,
        "expires_on": shop.expires_on.isoformat() if shop.expires_on else None,
        "issued_at": now.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    }
    signature = eddsa.new(key, "rfc8032").sign(signed_bytes(payload))
    document = {"payload": payload, "signature": base64.b64encode(signature).decode("ascii")}
    data = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
    verify_license(data, PUBLIC_KEY, device=device, today=today)
    return data
