"""One subscription policy for the web app, Django admin and customer build."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .licensing import LicenseError, device_id, verify_license

# Included branches and active accounts, including the owner. None means unlimited.
PLANS = {
    "basic": (1, 3),
    "standard": (3, 10),
    "premium": (10, 30),
    "enterprise": (None, None),
}
TRIAL_DAYS = 30
TRIAL_QUESTIONS = 20

BRANCH_FULL = _("Branch limit reached. Contact the administrator to increase your limit.")
USER_FULL = _("Active user limit reached. Deactivate a team member or request a higher limit.")
EXPIRED = _("Your subscription has expired. Contact the administrator to renew it.")
TRIAL_EXPIRED = _("Your free trial has ended. Your shop records are saved.")
LICENSE_REQUIRED = _("This computer needs a valid MEKES license.")


def verify_device_file(data):
    try:
        from config.customer_key import PUBLIC_KEY
    except ImportError:
        raise LicenseError("key_unavailable") from None
    return verify_license(bytes(data), PUBLIC_KEY, device=device_id(), today=timezone.localdate())


def subscription_error(shop):
    """A signed license is mandatory in the installed Windows edition."""
    if shop.is_trial:
        if not shop.trial_days_remaining:
            return TRIAL_EXPIRED
        if settings.CUSTOMER_MODE:
            return LICENSE_REQUIRED
    elif shop.expires_on and shop.expires_on < timezone.localdate():
        return EXPIRED
    if settings.CUSTOMER_MODE:
        try:
            license_data = verify_device_file(shop.offline_license)
        except LicenseError as error:
            return EXPIRED if error.code == "expired" else LICENSE_REQUIRED
        expected = {
            "shop_id": str(shop.pk), "shop_name": shop.name, "plan": shop.plan,
            "max_branches": shop.branch_limit, "max_users": shop.user_limit,
            "expires_on": shop.expires_on.isoformat() if shop.expires_on else None,
        }
        if any(license_data[key] != value for key, value in expected.items()):
            return LICENSE_REQUIRED
    return None


def check_capacity(shop, *, branch=False):
    """Call inside the write transaction with a fresh, locked shop row."""
    error = subscription_error(shop)
    if error:
        raise ValidationError(error)
    if branch:
        if shop.branch_limit is not None and shop.branches.count() >= shop.branch_limit:
            raise ValidationError(BRANCH_FULL)
    elif shop.user_limit is not None and shop.active_users.count() >= shop.user_limit:
        raise ValidationError(USER_FULL)
