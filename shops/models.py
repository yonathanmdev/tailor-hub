import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models.functions import Lower, Round
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .ethiopian import format_date
from .limits import PLANS, TRIAL_QUESTIONS, check_capacity


phone_number = RegexValidator(
    r"^\+?[0-9][0-9 ()-]{5,22}[0-9]$",
    _("Enter a phone number, for example 0911 234 567."),
)

# One public profile for the entire MEKES site, independent of every shop.
PUBLIC_CONTACT_ID = uuid.UUID("ad68e511-ca0f-4b0a-8f50-7ccac713ab30")


class PublicContact(models.Model):
    id = models.UUIDField(primary_key=True, default=PUBLIC_CONTACT_ID, editable=False)
    phone = models.CharField(max_length=24, blank=True, validators=[phone_number])
    telegram = models.CharField("Telegram username", max_length=33, blank=True, validators=[
        RegexValidator(r"\A@?[A-Za-z][A-Za-z0-9_]{0,31}\Z", "Enter just the Telegram username, with or without @."),
    ])
    whatsapp = models.CharField("WhatsApp number", max_length=24, blank=True, validators=[phone_number])
    email = models.EmailField(blank=True, validators=[
        RegexValidator(r"\A[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z",
                       "Enter a public email address, for example support@example.com."),
    ])

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=PUBLIC_CONTACT_ID), name="single_public_contact"),
        ]

    def clean(self):
        super().clean()
        if self.telegram:
            self.telegram = self.telegram.removeprefix("@")
        errors = {}
        for field in ("phone", "whatsapp"):
            value = getattr(self, field)
            if not value:
                continue
            digits = phone_digits(value)
            if not 7 <= len(digits) <= 15 or value.startswith("+0"):
                errors[field] = "Enter a number with 7 to 15 digits, including any country code."
            elif field == "whatsapp" and digits.startswith("0"):
                if len(digits) != 10 or not digits.startswith(("07", "09")):
                    errors[field] = "Enter an Ethiopian mobile number or include the country code."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean(validate_unique=False, validate_constraints=False)
        return super().save(*args, **kwargs)

    @property
    def has_contacts(self):
        return any((self.phone, self.telegram, self.whatsapp, self.email))

    @property
    def phone_url(self):
        if not self.phone:
            return ""
        digits = phone_digits(self.phone)
        prefix = "+" if self.phone.startswith("+") else ""
        return f"tel:{prefix}{digits}"

    @property
    def telegram_url(self):
        return f"https://t.me/{self.telegram}" if self.telegram else ""

    @property
    def whatsapp_url(self):
        if not self.whatsapp:
            return ""
        digits = phone_digits(self.whatsapp)
        if digits.startswith("0"):
            digits = "251" + digits[1:]
        return f"https://wa.me/{digits}"

    @property
    def email_url(self):
        return f"mailto:{self.email}" if self.email else ""


LANDING_SETTINGS_ID = uuid.UUID("9e14c3ba-c79b-4952-9519-da42a9861fe2")


class LandingSettings(models.Model):
    """One Super Admin decision covers all totals and approved feedback."""

    id = models.UUIDField(primary_key=True, default=LANDING_SETTINGS_ID, editable=False)
    published = models.BooleanField(default=False)

    @classmethod
    def is_published(cls):
        return cls.objects.filter(published=True).exists()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=LANDING_SETTINGS_ID), name="single_landing_settings"),
        ]


class Shop(models.Model):
    """One business (tenant) in the shared database."""

    class Plan(models.TextChoices):
        BASIC = "basic", "Basic"
        STANDARD = "standard", "Standard"
        PREMIUM = "premium", "Premium"
        ENTERPRISE = "enterprise", "Enterprise"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_("Shop name"), max_length=100)
    phone = models.CharField(_("phone"), max_length=24, blank=True, validators=[phone_number])
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    plan = models.CharField(max_length=12, choices=Plan.choices, default=Plan.BASIC)
    max_branches = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)],
        help_text="Optional override. Includes the first branch.",
    )
    max_users = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)],
        help_text="Optional override. Counts active accounts including owners.",
    )
    expires_on = models.DateField(null=True, blank=True, help_text="Last day of access. Blank means no expiry.")
    is_trial = models.BooleanField("Free trial", default=False, db_default=False)
    upgrade_requested_at = models.DateTimeField(null=True, editable=False)
    offline_license = models.BinaryField(default=bytes, editable=False)
    license_issued_at = models.DateTimeField(null=True, editable=False)

    @property
    def branch_limit(self):
        if self.is_trial:
            return 1
        return self.max_branches if self.max_branches is not None else PLANS[self.plan][0]

    @property
    def trial_days_remaining(self):
        if not self.is_trial:
            return None
        if not self.expires_on:
            return 0
        return max(0, (self.expires_on - timezone.localdate()).days + 1)

    @property
    def user_limit(self):
        return self.max_users if self.max_users is not None else PLANS[self.plan][1]

    @property
    def active_users(self):
        return User.objects.filter(branch__shop=self, is_active=True)

    def clean(self):
        super().clean()
        if self.is_trial and not self.expires_on:
            raise ValidationError({"expires_on": "Set the last day of the free trial."})
        if self._state.adding or self.plan not in PLANS:
            return
        if self.branch_limit is not None and self.branches.count() > self.branch_limit:
            raise ValidationError(_("The branch limit is below the number of existing branches."))
        if self.user_limit is not None and self.active_users.count() > self.user_limit:
            raise ValidationError(_("Deactivate extra accounts before lowering the user limit."))

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "active", "suspended", "rejected"]),
                name="valid_shop_status",
            )
        ]

    def __str__(self):
        return self.name


class AssistantPolicy(models.Model):
    """One counter per shop. No questions, replies or customer data are retained."""
    shop = models.OneToOneField(Shop, primary_key=True, related_name="assistant_policy",
                                on_delete=models.CASCADE)
    enabled = models.BooleanField(default=True)
    daily_limit = models.PositiveIntegerField(default=100, help_text="Questions per shop per local day.")
    usage_date = models.DateField(null=True, editable=False)
    used = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        verbose_name = "AI assistant"
        verbose_name_plural = "AI assistants"

    def __str__(self):
        return self.shop.name

    def limit_for(self, shop):
        # Preserve the configured allowance for the day the shop upgrades.
        return min(self.daily_limit, TRIAL_QUESTIONS) if shop.is_trial else self.daily_limit

    @classmethod
    def available(cls, shop):
        return not cls.objects.filter(shop=shop, enabled=False).exists()

    @classmethod
    @transaction.atomic
    def reserve(cls, shop):
        today = timezone.localdate()
        policy, _ = cls.objects.select_for_update().get_or_create(shop=shop)
        if not policy.enabled:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        if policy.usage_date != today:
            policy.used, policy.usage_date = 0, today
        if policy.used >= policy.limit_for(shop):
            return False
        policy.used += 1
        policy.save(update_fields=["usage_date", "used"])
        return True


class BranchNameConstraint(models.UniqueConstraint):
    """Recognize the equivalent generated-column index installed by 0014."""

    def deconstruct(self):
        # SQL and migration state are identical to the original constraint.
        _, args, kwargs = super().deconstruct()
        return "django.db.models.UniqueConstraint", args, kwargs

    def _check(self, model, connection):
        issues = super()._check(model, connection)
        if (connection.vendor != "mysql" or not connection.mysql_is_mariadb
                or not any(issue.id == "models.W044" for issue in issues)):
            return issues
        with connection.cursor() as cursor:
            # A join between metadata tables can scan every tenant on shared MariaDB.
            table = [connection.settings_dict["NAME"], model._meta.db_table]
            cursor.execute("""
                SELECT COLUMN_NAME, NON_UNIQUE, SUB_PART FROM information_schema.STATISTICS
                 WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND INDEX_NAME=%s
                 ORDER BY SEQ_IN_INDEX
            """, [*table, self.name])
            if list(cursor.fetchall()) != [("name_lower", 0, None), ("shop_id", 0, None)]:
                return issues
            cursor.execute("""
                SELECT GENERATION_EXPRESSION FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME='name_lower'
            """, table)
            row = cursor.fetchone()
        if row:
            expression = (row[0] or "").lower().replace("`", "").replace(" ", "")
            if expression in ("lcase(name)", "lower(name)"):
                return [issue for issue in issues if issue.id != "models.W044"]
        return issues


class Branch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shop = models.ForeignKey(Shop, on_delete=models.PROTECT, related_name="branches")
    name = models.CharField(_("Branch name"), max_length=80)
    address = models.CharField(_("address"), max_length=180, blank=True)
    phone = models.CharField(_("phone"), max_length=24, blank=True, validators=[phone_number])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            BranchNameConstraint(Lower("name"), "shop", name="unique_branch_in_shop")
        ]

    def clean(self):
        super().clean()
        if self._state.adding and self.shop_id:
            check_capacity(self.shop, branch=True)
        elif not self._state.adding and Branch.objects.filter(pk=self.pk).exclude(shop_id=self.shop_id).exists():
            raise ValidationError(_("An existing branch cannot move to another shop."))

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding:
            check_capacity(Shop.objects.select_for_update().get(pk=self.shop_id), branch=True)
        else:
            self.clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class User(AbstractUser):
    # Shop accounts belong to a branch. Platform admins are independent of shops.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(_("full name"), max_length=100)
    branch = models.ForeignKey(
        Branch, verbose_name=_("branch"), on_delete=models.PROTECT, related_name="members", null=True
    )
    is_owner = models.BooleanField(default=False)
    session_version = models.PositiveIntegerField(default=0, editable=False)
    # Only the account holder's verified contacts can receive reset codes.
    recovery_email = models.EmailField(blank=True, editable=False)
    recovery_phone = models.CharField(max_length=13, blank=True, editable=False)
    first_name = None
    last_name = None

    REQUIRED_FIELDS = ["full_name"]

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(is_superuser=True, branch__isnull=True, is_owner=False)
                    | models.Q(is_superuser=False, branch__isnull=False)
                ),
                name="branch_required_for_shop_accounts_only",
            )
        ]

    @property
    def shop(self):
        return self.branch.shop if self.branch_id else None

    def check_seat(self, *, lock=False):
        if not self.branch_id or not self.is_active:
            return
        shops = Shop.objects.select_for_update() if lock else Shop.objects
        shop = shops.get(branches__pk=self.branch_id)
        if self._state.adding or not shop.active_users.filter(pk=self.pk).exists():
            check_capacity(shop)

    def clean(self):
        super().clean()
        self.check_seat()

    @transaction.atomic
    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        check_assignments = fields is None or {"branch", "branch_id", "is_active"}.intersection(fields)
        existing = not self._state.adding
        if check_assignments:
            self.check_seat(lock=True)
        super().save(*args, **kwargs)
        if check_assignments and existing and not self.is_superuser:
            orders = self.assigned_orders.all()
            if self.is_active:
                orders = orders.exclude(customer__branch_id=self.branch_id)
            Order.clear_assignments(orders)

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.partition(" ")[0]

    def get_session_auth_hash(self):
        # Disabling an account invalidates old sessions, even after reactivation.
        return f"{super().get_session_auth_hash()}:{self.session_version}"


def active_shops():
    """Hosted shops with current access, including trials through their last day."""
    return Shop.objects.filter(
        models.Q(expires_on__gte=timezone.localdate()) | models.Q(expires_on__isnull=True, is_trial=False),
        status=Shop.Status.ACTIVE,
    )


def landing_counts():
    """The admin preview and published homepage use the same live totals."""
    shops = active_shops()
    return {
        "shops": shops.count(),
        "branches": Branch.objects.filter(shop__in=shops).count(),
        "users": User.objects.filter(branch__shop__in=shops, is_active=True, is_superuser=False).count(),
    }


class Feedback(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    author = models.OneToOneField(User, on_delete=models.CASCADE, related_name="feedback")
    message = models.CharField(max_length=500)
    display_name = models.CharField(max_length=60, blank=True)
    allow_public = models.BooleanField(default=False)
    approved = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "feedback"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(approved=False) | models.Q(allow_public=True),
                name="feedback_approval_requires_consent",
            ),
        ]

    def save(self, *args, **kwargs):
        # Approval is specific to the version the administrator reviewed.
        fields = kwargs.get("update_fields")
        if fields is None or set(fields) & {"author", "author_id", "message", "display_name", "allow_public"}:
            self.approved = False
            if fields is not None:
                kwargs["update_fields"] = {*fields, "approved", "updated_at"}
        return super().save(*args, **kwargs)

    @classmethod
    def public_quotes(cls):
        return cls.objects.filter(
            allow_public=True, approved=True, author__is_active=True, author__is_superuser=False,
            author__branch__shop__in=active_shops(),
        ).order_by("-updated_at", "-pk").values("message", "display_name")[:6]

    def __str__(self):
        return f"Feedback from {self.author.username}"


class RecoveryCode(models.Model):
    """One request in the rolling rate limit window, including unsuccessful lookups."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    user = models.ForeignKey(User, null=True, on_delete=models.CASCADE)
    source_hash = models.CharField(max_length=64, db_index=True)
    destination_hash = models.CharField(max_length=64, blank=True, db_index=True)
    channel = models.CharField(max_length=5)
    verifying = models.BooleanField(default=False)
    sent = models.BooleanField(default=False)
    digest = models.CharField(max_length=64, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)


def phone_digits(value):
    return "".join(char for char in value if char.isdigit())


class Customer(models.Model):
    """The branch determines the shop, even if the employee later moves."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(
        Branch, verbose_name=_("branch"), on_delete=models.PROTECT, related_name="customers"
    )
    full_name = models.CharField(_("full name"), max_length=120)
    phone = models.CharField(_("phone"), max_length=24, blank=True, validators=[phone_number])
    phone_digits = models.CharField(max_length=24, blank=True, editable=False)
    address = models.CharField(_("address"), max_length=180, blank=True)
    notes = models.TextField(_("Notes"), max_length=1000, blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, editable=False, related_name="customers_created"
    )
    is_archived = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["full_name", "id"]
        indexes = [models.Index(fields=["branch", "is_archived", "full_name"])]

    def clean(self):
        super().clean()
        if self.phone and len(phone_digits(self.phone)) < 7:
            raise ValidationError({"phone": _("Enter a phone number, for example 0911 234 567.")})
        if not self._state.adding and self.branch_id:
            if Customer.objects.filter(pk=self.pk).exclude(branch__shop_id=self.branch.shop_id).exists():
                raise ValidationError(_("A customer cannot move to another shop."))

    @transaction.atomic
    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        check_branch = fields is None or "branch" in fields or "branch_id" in fields
        existing = not self._state.adding
        if check_branch:
            self.clean()
        if fields is None or "phone" in fields:
            self.phone_digits = phone_digits(self.phone)
            if fields is not None:
                kwargs["update_fields"] = set(fields) | {"phone_digits"}
        super().save(*args, **kwargs)
        if check_branch and existing:
            Order.clear_assignments(self.orders.filter(assigned_to__isnull=False).exclude(
                assigned_to__branch_id=self.branch_id
            ))

    def __str__(self):
        return self.full_name


def size_field(label):
    """Measurements can be omitted, but zero is never a valid size."""
    return models.DecimalField(
        label, max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("999.99"))],
    )


class Measurement(models.Model):
    """One fitting for one customer. The customer's branch controls access."""

    class Garment(models.TextChoices):
        SHIRT = "shirt", _("Shirt")
        TROUSERS = "trousers", _("Trousers")
        DRESS = "dress", _("Dress")
        JACKET = "jacket", _("Jacket")
        SKIRT = "skirt", _("Skirt")
        TRADITIONAL = "traditional", _("Traditional wear")
        OTHER = "other", _("Other")

    class Unit(models.TextChoices):
        CM = "cm", _("Centimetres (cm)")
        INCH = "in", _("Inches (in)")

    class Fit(models.TextChoices):
        SLIM = "slim", _("Slim fit")
        REGULAR = "regular", _("Regular fit")
        LOOSE = "loose", _("Loose fit")

    class StandardSize(models.TextChoices):
        S = "S", "S"
        M = "M", "M"
        L = "L", "L"
        XL = "XL", "XL"
        XXL = "XXL", "XXL"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    customer = models.ForeignKey(
        Customer, on_delete=models.PROTECT, related_name="measurements", editable=False
    )
    measured_on = models.DateField(
        _("Measurement date"), default=timezone.localdate,
        validators=[MaxValueValidator(timezone.localdate, _("Choose today or an earlier date."))],
    )
    garment = models.CharField(_("Garment"), max_length=16, choices=Garment.choices)
    unit = models.CharField(_("Unit"), max_length=2, choices=Unit.choices, default=Unit.CM)
    fit = models.CharField(_("Fit"), max_length=8, choices=Fit.choices, blank=True)
    standard_size = models.CharField(_("Standard size"), max_length=3, choices=StandardSize.choices, blank=True)
    custom_sizes = models.JSONField(default=dict, blank=True, editable=False)

    chest = size_field(_("Chest / bust"))
    waist = size_field(_("Waist"))
    hips = size_field(_("Hips"))
    shoulder = size_field(_("Shoulder width"))
    neck = size_field(_("Neck"))
    back_length = size_field(_("Back length"))
    bust_height = size_field(_("Bust height"))
    length = size_field(_("Garment length"))
    sleeve = size_field(_("Sleeve length"))
    armhole = size_field(_("Armhole"))
    upper_arm = size_field(_("Upper arm"))
    wrist = size_field(_("Wrist"))
    inseam = size_field(_("Inseam"))
    outseam = size_field(_("Outseam"))
    rise = size_field(_("Rise"))
    thigh = size_field(_("Thigh"))
    knee = size_field(_("Knee"))
    leg_opening = size_field(_("Leg opening"))

    BODY = ("chest", "waist", "hips", "shoulder", "neck", "back_length", "bust_height", "length")
    ARMS = ("sleeve", "armhole", "upper_arm", "wrist")
    LEGS = ("inseam", "outseam", "rise", "thigh", "knee", "leg_opening")
    SIZE_FIELDS = BODY + ARMS + LEGS
    # These are suggestions. A tailor can show all fields for a different cut.
    GARMENT_FIELDS = {
        Garment.SHIRT: ("neck", "shoulder", "chest", "waist", "length", "sleeve", "armhole", "wrist"),
        Garment.TROUSERS: ("waist", "hips", *LEGS),
        Garment.DRESS: (*BODY, *ARMS),
        Garment.JACKET: ("chest", "waist", "hips", "shoulder", "back_length", "length", *ARMS),
        Garment.SKIRT: ("waist", "hips", "length"),
        Garment.TRADITIONAL: ("chest", "waist", "hips", "shoulder", "neck", "length", "sleeve", "armhole"),
        Garment.OTHER: SIZE_FIELDS,
    }

    notes = models.TextField(_("Notes"), max_length=1000, blank=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, editable=False, related_name="measurements_created"
    )
    is_archived = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-measured_on", "-created_at", "-id"]
        indexes = [models.Index(fields=["customer", "is_archived", "-measured_on", "-created_at"])]

    def clean_fields(self, exclude=None):
        super().clean_fields(exclude=exclude)
        # The form excludes malformed sizes and already shows their field errors.
        if exclude and set(self.SIZE_FIELDS).intersection(exclude):
            return
        if not self.custom_sizes and all(getattr(self, name) is None for name in self.SIZE_FIELDS):
            raise ValidationError(_("Enter at least one measurement."))

    @property
    def sizes(self):
        return [
            (self._meta.get_field(name).verbose_name, getattr(self, name))
            for name in self.SIZE_FIELDS if getattr(self, name) is not None
        ] + list(self.custom_sizes.items())

    def __str__(self):
        return f"{self.get_garment_display()} · {format_date(self.measured_on)}"


class SizeChart(models.Model):
    """Reusable measurements shared by the branches of one shop."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shop = models.ForeignKey(Shop, on_delete=models.CASCADE, related_name="size_charts")
    garment = models.CharField(_("Garment"), max_length=16, choices=Measurement.Garment.choices)
    size = models.CharField(_("Standard size"), max_length=3, choices=Measurement.StandardSize.choices)
    unit = models.CharField(_("Unit"), max_length=2, choices=Measurement.Unit.choices, default=Measurement.Unit.CM)
    sizes = models.JSONField(default=dict, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["shop", "garment", "size"], name="unique_shop_garment_size"),
        ]


def order_number():
    return "TH-" + uuid.uuid4().hex[:12].upper()


class OrderStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    CUTTING = "cutting", _("Cutting")
    SEWING = "sewing", _("Sewing")
    FITTING = "fitting", _("Fitting")
    ADJUSTMENT = "adjustment", _("Adjustment")
    READY = "ready", _("Ready")
    DELIVERED = "delivered", _("Delivered")
    CANCELLED = "cancelled", _("Cancelled")


class Order(models.Model):
    """One garment and quantity, with the sizes agreed for this order."""

    APPOINTMENT_BACKDATE_DAYS = 30
    PAYMENT_FIELDS = {"quantity", "unit_price", "deposit"}
    Status = OrderStatus
    IN_PROGRESS_STATUSES = (Status.CUTTING, Status.SEWING, Status.FITTING, Status.ADJUSTMENT)
    CLOSED_STATUSES = (Status.DELIVERED, Status.CANCELLED)
    NEXT_STATUSES = {
        Status.PENDING: (Status.CUTTING,),
        Status.CUTTING: (Status.SEWING,),
        Status.SEWING: (Status.FITTING, Status.READY),
        Status.FITTING: (Status.ADJUSTMENT, Status.READY),
        Status.ADJUSTMENT: (Status.FITTING, Status.READY),
        Status.READY: (Status.ADJUSTMENT, Status.DELIVERED),
    }

    @classmethod
    def earliest_appointment(cls):
        return timezone.localdate() - timedelta(days=cls.APPOINTMENT_BACKDATE_DAYS)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=15, default=order_number, unique=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders", editable=False)
    status = models.CharField(
        _("Order status"), max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True,
    )
    assigned_to = models.ForeignKey(
        User, verbose_name=_("Tailor"), related_name="assigned_orders", on_delete=models.SET_NULL,
        null=True, blank=True, editable=False,
    )
    delivered_at = models.DateTimeField(null=True, editable=False, db_index=True)
    ordered_on = models.DateField(
        _("Order date"), default=timezone.localdate,
        validators=[MaxValueValidator(timezone.localdate, _("Choose today or an earlier date."))],
    )
    appointment_on = models.DateField(_("Appointment date"), null=True, blank=True, db_index=True)
    appointment_time = models.TimeField(_("Appointment time"), null=True, blank=True)
    delivery_on = models.DateField(_("Delivery date"), null=True, blank=True, db_index=True)
    garment = models.CharField(_("Garment"), max_length=16, choices=Measurement.Garment.choices)
    quantity = models.PositiveSmallIntegerField(
        _("Quantity"), default=1, validators=[MinValueValidator(1), MaxValueValidator(999)]
    )
    unit_price = models.DecimalField(
        _("Unit price (ETB)"), max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    deposit = models.DecimalField(
        _("Deposit (ETB)"), max_digits=13, decimal_places=2, blank=True, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    fabric = models.CharField(_("Fabric and colour"), max_length=150, blank=True)
    notes = models.TextField(_("Order notes"), max_length=1000, blank=True)
    measurement = models.ForeignKey(
        Measurement, verbose_name=_("Measurements"), related_name="orders",
        on_delete=models.PROTECT, null=True, blank=True,
    )
    measurement_snapshot = models.JSONField(default=dict, editable=False)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, editable=False, related_name="orders_created"
    )
    is_archived = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-ordered_on", "-created_at", "-id"]
        indexes = [models.Index(fields=["customer", "is_archived", "-ordered_on", "-created_at"])]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=OrderStatus.values), name="valid_order_status"),
            models.CheckConstraint(
                condition=(models.Q(status="delivered", delivered_at__isnull=False)
                           | (~models.Q(status="delivered") & models.Q(delivered_at__isnull=True))),
                name="delivery_time_matches_order_status",
            ),
            models.CheckConstraint(condition=models.Q(quantity__range=(1, 999)), name="valid_order_quantity"),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="nonnegative_order_price"),
            models.CheckConstraint(
                # SQLite multiplies prices as floats, so compare at cent precision.
                condition=models.Q(deposit__gte=0) & (
                    models.Q(unit_price__isnull=True)
                    | models.Q(deposit__lte=Round(models.F("unit_price") * models.F("quantity"), 2))
                ),
                name="valid_order_deposit",
            ),
            models.CheckConstraint(
                condition=models.Q(appointment_time__isnull=True) | models.Q(appointment_on__isnull=False),
                name="appointment_time_requires_date",
            ),
            models.CheckConstraint(
                condition=models.Q(appointment_on__gte=models.F("ordered_on")),
                name="appointment_on_or_after_order",
            ),
            models.CheckConstraint(
                condition=models.Q(delivery_on__gte=models.F("ordered_on"))
                & models.Q(delivery_on__gte=models.F("appointment_on")),
                name="delivery_on_or_after_order_and_appointment",
            ),
        ]

    @classmethod
    def status_filter(cls, status, today):
        if status == "delivered_today":
            # Shared MySQL hosts may not have named time zone tables.
            midnight = timezone.make_aware(datetime.combine(today, time.min))
            return models.Q(
                status=cls.Status.DELIVERED,
                delivered_at__gte=midnight,
                delivered_at__lt=midnight + timedelta(days=1),
            )
        active = ~models.Q(status__in=cls.CLOSED_STATUSES)
        return {
            "open": active,
            "in_progress": models.Q(status__in=cls.IN_PROGRESS_STATUSES),
            "overdue": active & models.Q(delivery_on__lt=today),
            "due_today": active & models.Q(delivery_on=today),
        }.get(status, models.Q(status=status))

    @property
    def is_closed(self):
        return self.status in self.CLOSED_STATUSES

    @property
    def is_overdue(self):
        return bool(self.delivery_on and not self.is_closed and self.delivery_on < timezone.localdate())

    @property
    def is_due_today(self):
        return not self.is_closed and self.delivery_on == timezone.localdate()

    @classmethod
    def clear_assignments(cls, orders):
        # Called inside the customer or team member transaction. Preserve the old name in history.
        for order in orders.select_for_update():
            order.assigned_to = None
            order.save(update_fields=["assigned_to", "updated_at"])

    @property
    def total(self):
        return self.quantity * self.unit_price if self.unit_price is not None else None

    @property
    def amount_paid(self):
        if self.status == self.Status.CANCELLED:
            return None
        # Delivery settles the priced order. Reopening restores the original deposit.
        if self.status == self.Status.DELIVERED and self.unit_price is not None:
            return self.total
        return self.deposit

    @property
    def balance_due(self):
        if self.unit_price is None or self.status == self.Status.CANCELLED:
            return None
        return self.total - self.amount_paid

    @property
    def sizes(self):
        sizes = self.measurement_snapshot.get("sizes", {})
        return [(Measurement._meta.get_field(name).verbose_name, sizes[name])
                for name in Measurement.SIZE_FIELDS if name in sizes] + list(
                    self.measurement_snapshot.get("custom_sizes", {}).items()
                )

    @property
    def measurement_fit(self):
        return dict(Measurement.Fit.choices).get(self.measurement_snapshot.get("fit"), "")

    def clean_fields(self, exclude=None):
        # Normalize optional inputs before checking the total, including direct model saves.
        if self.unit_price == "":
            self.unit_price = None
        if self.deposit in (None, ""):
            self.deposit = Decimal("0")
        super().clean_fields(exclude=exclude)
        if exclude and self.PAYMENT_FIELDS.intersection(exclude):
            return  # The form already has an error for the invalid field.
        if self.total is not None and self.deposit > self.total:
            raise ValidationError({"deposit": _("The deposit cannot exceed the order total.")})
        if self.status == self.Status.CANCELLED:
            previous = Decimal("0") if self._state.adding else Order.objects.only("deposit").get(pk=self.pk).deposit
            if self.deposit != previous:
                raise ValidationError({"deposit": _("The deposit cannot be changed on a cancelled order.")})

    def clean(self):
        super().clean()
        errors = {}
        # save() can receive Gregorian ISO strings directly, before Django converts them.
        for name in ("ordered_on", "appointment_on", "delivery_on"):
            try:
                setattr(self, name, self._meta.get_field(name).to_python(getattr(self, name)))
            except ValidationError as error:
                errors[name] = error
        if errors:
            raise ValidationError(errors)
        if self.appointment_time is not None and not self.appointment_on:
            errors["appointment_on"] = _("Choose a fitting date for this time.")
        elif self.appointment_on and self.appointment_on < self.earliest_appointment():
            # An old appointment can stay on its original order when other fields change.
            if self._state.adding or not Order.objects.filter(pk=self.pk, appointment_on=self.appointment_on).exists():
                errors["appointment_on"] = _("Fittings can be backdated by at most %(days)d days.") % {
                    "days": self.APPOINTMENT_BACKDATE_DAYS,
                }
        if self.appointment_on and self.ordered_on and self.appointment_on < self.ordered_on:
            errors.setdefault("appointment_on", _("The fitting date cannot be before the order date."))
        if self.delivery_on:
            if self.ordered_on and self.delivery_on < self.ordered_on:
                errors["delivery_on"] = _("The pickup date cannot be before the order date.")
            elif self.appointment_on and self.delivery_on < self.appointment_on:
                errors["delivery_on"] = _("The pickup date cannot be before the fitting date.")
        if errors:
            raise ValidationError(errors)
        if not self.measurement_id:
            return
        source = self.measurement
        saved = self.measurement_snapshot
        keeping = saved.get("id") == str(source.pk)
        if source.customer_id != self.customer_id or (source.is_archived and not keeping):
            raise ValidationError({"measurement": _("Choose active measurements for this customer.")})
        # A later correction to the customer's fitting must not change an existing order.
        garment = saved["garment"] if keeping else source.garment
        if self.garment and self.garment != garment:
            raise ValidationError({"measurement": _("Choose measurements for the selected garment.")})

    def _prepare_progress(self, fields):
        """Keep the actual handover time separate from the planned delivery date."""
        previous = None
        if not self._state.adding:
            previous = Order.objects.select_for_update().select_related("assigned_to").get(pk=self.pk)
            if fields is not None:
                if "status" not in fields:
                    self.status = previous.status
                if not {"assigned_to", "assigned_to_id"}.intersection(fields):
                    self.assigned_to = previous.assigned_to
        if self.assigned_to_id and not User.objects.filter(
            pk=self.assigned_to_id, branch_id=self.customer.branch_id, is_active=True, is_superuser=False,
        ).exists():
            raise ValidationError({"assigned_to": _("Choose an active tailor in this branch.")})
        if self.status != self.Status.DELIVERED:
            self.delivered_at = None
        elif previous and previous.status == self.Status.DELIVERED:
            self.delivered_at = previous.delivered_at
        elif previous or not self.delivered_at:
            self.delivered_at = timezone.now()
        return previous

    def _record_progress(self, previous, actor, note):
        if previous and (previous.status, previous.assigned_to_id) == (self.status, self.assigned_to_id):
            return
        if not previous and not actor:
            actor = self.created_by
        old_name = previous.tailor_name if previous else ""
        new_name = self.tailor_name
        if previous and old_name and old_name == new_name and previous.assigned_to_id != self.assigned_to_id:
            # Disambiguate two people with the same display name.
            old_name, new_name = previous.assigned_to.username, self.assigned_to.username
        self.history.create(
            changed_by=actor, actor_name=(actor.full_name or actor.username) if actor else "",
            previous_status=previous.status if previous else "", status=self.status,
            previous_assigned_name=old_name, assigned_name=new_name, note=note,
        )

    @transaction.atomic
    def save(self, *args, actor=None, progress_note="", **kwargs):
        fields = kwargs.get("update_fields")
        progress = fields is None or bool({"status", "assigned_to", "assigned_to_id"}.intersection(fields))
        if progress:
            previous = self._prepare_progress(fields)
            if fields is not None and "status" in fields:
                kwargs["update_fields"] = set(fields) | {"delivered_at"}
        update_measurement = fields is None or bool(
            {"measurement", "measurement_id", "customer", "customer_id", "garment"}.intersection(fields)
        )
        if update_measurement or {"ordered_on", "appointment_on", "appointment_time", "delivery_on"}.intersection(fields):
            self.clean()
        if fields is None or self.PAYMENT_FIELDS.intersection(fields):
            if fields is not None and not self._state.adding:
                # Validate partial writes against the price and status that will remain in the database.
                if not progress:
                    previous = Order.objects.select_for_update().get(pk=self.pk)
                for name in (self.PAYMENT_FIELDS | {"status"}).difference(fields):
                    setattr(self, name, getattr(previous, name))
            self.clean_fields(exclude={f.name for f in self._meta.fields} - self.PAYMENT_FIELDS)
        if update_measurement:
            if not self.measurement_id:
                self.measurement_snapshot = {}
            elif self.measurement_snapshot.get("id") != str(self.measurement_id):
                source = self.measurement
                self.measurement_snapshot = {
                    "id": str(source.pk), "garment": source.garment,
                    "unit": source.unit, "measured_on": source.measured_on.isoformat(),
                    "fit": source.fit, "standard_size": source.standard_size,
                    "custom_sizes": source.custom_sizes.copy(),
                    "sizes": {name: str(getattr(source, name)) for name in Measurement.SIZE_FIELDS
                              if getattr(source, name) is not None},
                    "notes": source.notes,
                }
            if fields is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"measurement_snapshot"}
        super().save(*args, **kwargs)
        if progress:
            self._record_progress(previous, actor, progress_note)

    @property
    def tailor_name(self):
        return (self.assigned_to.full_name or self.assigned_to.username) if self.assigned_to_id else ""

    def __str__(self):
        return self.number


class OrderStatusChange(models.Model):
    """Names are captured at the time of the event, even if an account changes later."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="history")
    changed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="order_changes")
    actor_name = models.CharField(max_length=150, blank=True)
    previous_status = models.CharField(max_length=12, choices=OrderStatus.choices, blank=True)
    status = models.CharField(max_length=12, choices=OrderStatus.choices)
    previous_assigned_name = models.CharField(max_length=150, blank=True)
    assigned_name = models.CharField(max_length=150, blank=True)
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["order", "-created_at"])]
