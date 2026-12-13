from django.db import models

from core.validators import IMAGE_VALIDATORS
from django.urls import reverse
from django.utils import timezone


class BannerQuerySet(models.QuerySet):
    def live(self, now=None):
        now = now or timezone.now()
        return self.filter(is_active=True).filter(
            models.Q(starts_at__isnull=True) | models.Q(starts_at__lte=now)
        ).filter(models.Q(ends_at__isnull=True) | models.Q(ends_at__gte=now))


class Banner(models.Model):
    """Home page banners and festival campaigns, scheduled in advance (B4.14)."""

    title = models.CharField(max_length=120)
    subtitle = models.CharField(max_length=255, blank=True)
    campaign = models.CharField(max_length=80, blank=True, help_text='For example "Sankranti 2027".')
    image = models.ImageField(upload_to="banners/", blank=True, validators=IMAGE_VALIDATORS)
    link_url = models.CharField(max_length=300, blank=True)
    link_text = models.CharField(max_length=40, default="Shop now")
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField("Active", default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    objects = BannerQuerySet.as_manager()

    class Meta:
        ordering = ["sort_order", "-starts_at"]

    def __str__(self):
        return self.title


class Post(models.Model):
    """Optional recipe or blog content (B4.14)."""

    RECIPE = "recipe"
    BLOG = "blog"
    KIND_CHOICES = [(RECIPE, "Recipe"), (BLOG, "Blog")]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=RECIPE)
    title = models.CharField(max_length=150)
    slug = models.SlugField(unique=True)
    summary = models.CharField(max_length=255, blank=True)
    body = models.TextField()
    image = models.ImageField(upload_to="posts/", blank=True, validators=IMAGE_VALIDATORS)
    products = models.ManyToManyField("catalog.Product", blank=True, help_text="Products used in this recipe.")
    published_at = models.DateTimeField(null=True, blank=True, help_text="Blank = draft.")

    class Meta:
        ordering = ["-published_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("content:post", args=[self.slug])
