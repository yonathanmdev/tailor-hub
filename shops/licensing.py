"""Offline checks shared by the issuer and the customer application."""

import base64
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

from Cryptodome.Signature import eddsa


MAX_LICENSE_BYTES = 8192
FIELDS = {
    "version", "shop_id", "shop_name", "device_id", "plan", "max_branches",
    "max_users", "expires_on", "issued_at",
}
PLANS = {"basic", "standard", "premium", "enterprise"}


class LicenseError(ValueError):
    def __init__(self, code="invalid"):
        self.code = code
        super().__init__({
            "invalid": "The license is invalid or its signature does not match.",
            "expired": "The subscription has expired.",
            "wrong_device": "This license is for another computer.",
            "device_unavailable": "Could not read a stable device identifier.",
            "inactive": "Only active shops can receive a license.",
            "hosted_trial": "Free trials run online. Upgrade the shop before issuing an offline license.",
            "key_unavailable": "The signing key is unavailable or does not match the public key.",
        }[code])


def _machine_id():
    if sys.platform == "win32":
        import winreg

        path = r"SOFTWARE\Microsoft\Cryptography"
        access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path, 0, access) as key:
            return winreg.QueryValueEx(key, "MachineGuid")[0]
    if sys.platform.startswith("linux"):
        return Path("/etc/machine-id").read_text(encoding="ascii")
    raise LicenseError("device_unavailable")


def device_id():
    """Only the application-specific hash leaves the installation."""
    try:
        machine = UUID(_machine_id().strip())
        if not machine.int:
            raise ValueError
    except (OSError, ValueError, TypeError, AttributeError):
        raise LicenseError("device_unavailable") from None
    return hashlib.sha256(b"Tailor Hub device v1\0" + machine.bytes).hexdigest().upper()


def validate_device_id(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Fa-f0-9]{64}", text.strip()):
        raise LicenseError()
    return text.strip().upper()


def signed_bytes(payload):
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return b"Tailor Hub license v1\0" + body.encode("utf-8")


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise LicenseError()
    return obj


def _check_fields(payload, device, today):
    if not isinstance(payload, dict) or payload.keys() != FIELDS:
        raise LicenseError()
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise LicenseError()
    if str(UUID(payload["shop_id"])) != payload["shop_id"] or payload["plan"] not in PLANS:
        raise LicenseError()
    name = payload["shop_name"]
    if not isinstance(name, str) or not name.strip() or len(name) > 100 or "\0" in name:
        raise LicenseError()
    for limit in (payload["max_branches"], payload["max_users"]):
        if limit is not None and not (type(limit) is int and 1 <= limit <= 2147483647):
            raise LicenseError()
    if validate_device_id(payload["device_id"]) != payload["device_id"]:
        raise LicenseError()
    if payload["device_id"] != validate_device_id(device):
        raise LicenseError("wrong_device")
    issued = datetime.strptime(payload["issued_at"], "%Y-%m-%dT%H:%M:%S.%fZ")
    if issued.strftime("%Y-%m-%dT%H:%M:%S.%fZ") != payload["issued_at"] or issued.date() > today:
        raise LicenseError()
    if payload["expires_on"] is not None:
        expiry = date.fromisoformat(payload["expires_on"])
        if expiry.isoformat() != payload["expires_on"]:
            raise LicenseError()
        if expiry < today:
            raise LicenseError("expired")


def verify_license(data: bytes, public_key: str, *, device: str, today: date) -> dict:
    """Verify the issuer's signature before trusting any license fields."""
    if not isinstance(data, bytes) or len(data) > MAX_LICENSE_BYTES:
        raise LicenseError()
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_fields)
        if not isinstance(document, dict) or document.keys() != {"payload", "signature"}:
            raise LicenseError()
        payload = document["payload"]
        raw_key = base64.b64decode(public_key, validate=True)
        signature = base64.b64decode(document["signature"], validate=True)
        if len(raw_key) != 32 or base64.b64encode(signature).decode("ascii") != document["signature"]:
            raise LicenseError()
        verifier = eddsa.new(eddsa.import_public_key(raw_key), "rfc8032")
        verifier.verify(signed_bytes(payload), signature)
        _check_fields(payload, device, today)
        return payload
    except LicenseError:
        raise
    except (ValueError, TypeError, AttributeError, RecursionError, OverflowError, IndexError):
        raise LicenseError() from None
