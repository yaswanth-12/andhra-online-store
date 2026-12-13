import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from locations.models import pin_validator

phone_validator = RegexValidator(r"^[6-9][0-9]{9}$", "Enter a 10-digit Indian mobile number.")


def normalize_phone(value):
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


_ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I, easy to read out over the phone


def new_account_id():
    """A permanent, non-guessable account number like AOS-7KQ2M9XP. It never changes, even when
    the customer later changes their email or mobile number."""
    return "AOS-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email=None, phone=None, password=None, **extra):
        if not email and not phone:
            raise ValueError("An email or phone number is required.")
        email = self.normalize_email(email) if email else None
        phone = normalize_phone(phone) if phone else None
        user = self.model(email=email, phone=phone, **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_user(self, email=None, phone=None, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, phone, password, **extra)

    def create_superuser(self, email, password, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self._create_user(email, None, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Customer or staff account. Customers sign in with email or phone (A3.9)."""

    account_id = models.CharField(max_length=14, unique=True, editable=False, default=new_account_id,
                                  help_text="Permanent. Orders, addresses and favourites belong to this account, not to the phone or email.")
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=10, unique=True, null=True, blank=True, validators=[phone_validator])
    full_name = models.CharField(max_length=150, blank=True)
    preferred_pincode = models.CharField(max_length=6, blank=True, validators=[pin_validator])
    is_staff = models.BooleanField(default=False, help_text="Can sign in to the back office.")
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self):
        return self.full_name or self.email or self.phone or f"User {self.pk}"

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return (self.full_name or "").split(" ")[0] or str(self)

    def save(self, *args, **kwargs):
        if self.email == "":
            self.email = None
        if self.phone == "":
            self.phone = None
        if self.phone:
            self.phone = normalize_phone(self.phone)
        super().save(*args, **kwargs)


class OTPCode(models.Model):
    """One-time password for login (A3.9: OTP login is the preferred method)."""

    EMAIL = "email"
    PHONE = "phone"
    CHANNEL_CHOICES = [(EMAIL, "Email"), (PHONE, "Phone")]
    MAX_ATTEMPTS = 5
    TTL_MINUTES = 10

    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES)
    target = models.CharField(max_length=254, db_index=True)
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @staticmethod
    def _hash(code):
        return hashlib.sha256(code.encode()).hexdigest()

    @classmethod
    def issue(cls, channel, target):
        code = f"{secrets.randbelow(1_000_000):06d}"
        cls.objects.filter(target=target, used_at__isnull=True).update(used_at=timezone.now())
        otp = cls.objects.create(
            channel=channel, target=target, code_hash=cls._hash(code),
            expires_at=timezone.now() + timedelta(minutes=cls.TTL_MINUTES),
        )
        return otp, code

    @classmethod
    def recent_count(cls, target, minutes=15):
        return cls.objects.filter(target=target, created_at__gte=timezone.now() - timedelta(minutes=minutes)).count()

    def verify(self, code):
        if self.used_at or self.expires_at < timezone.now() or self.attempts >= self.MAX_ATTEMPTS:
            return False
        self.attempts += 1
        ok = secrets.compare_digest(self.code_hash, self._hash(code.strip()))
        if ok:
            self.used_at = timezone.now()
        self.save(update_fields=["attempts", "used_at"])
        return ok


MAX_ADDRESSES = 5  # saved addresses per account
ADDRESS_LIMIT_MESSAGE = f"You can save up to {MAX_ADDRESSES} addresses. Delete one you no longer use to add another."


def add_address(user, **fields):
    """Create a saved address unless the account already has MAX_ADDRESSES. Returns the Address or None.
    The account row is locked while counting, so two requests at once cannot both slip past the limit."""
    from django.db import transaction

    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        if user.addresses.count() >= MAX_ADDRESSES:
            return None
        if fields.get("is_default") is None:
            fields["is_default"] = not user.addresses.exists()
        return Address.objects.create(user=user, **fields)


class Address(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="addresses")
    label = models.CharField(max_length=40, blank=True, help_text='For example "Home" or "Office".')
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=10, validators=[phone_validator])
    line1 = models.CharField("House / flat, building", max_length=200)
    line2 = models.CharField("Street, area", max_length=200, blank=True)
    landmark = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=60)
    state = models.CharField(max_length=60, default="Telangana")
    pincode = models.CharField(max_length=6, validators=[pin_validator])
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        verbose_name_plural = "addresses"

    def __str__(self):
        return f"{self.label or self.full_name}: {self.one_line()}"

    def one_line(self):
        parts = [self.line1, self.line2, self.landmark, self.city, self.state, self.pincode]
        return ", ".join(p for p in parts if p)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            Address.objects.filter(user=self.user).exclude(pk=self.pk).update(is_default=False)


class Favourite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favourites")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="favourited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "product"], name="unique_favourite")]
