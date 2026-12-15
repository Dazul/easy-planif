from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class CustomUser(AbstractUser):
    THEME_CHOICES = (
        ("light", _("Light")),
        ("dark", _("Dark")),
    )

    must_change_password = models.BooleanField(default=False)
    theme_preference = models.CharField(
        max_length=5,
        choices=THEME_CHOICES,
        default="light",
        verbose_name=_("Theme preference"),
    )

    def __str__(self):
        return self.username


class SiteSettings(models.Model):
    setting_id = models.PositiveSmallIntegerField(
        primary_key=True,
        default=1,
        editable=False,
    )
    logo = models.ImageField(upload_to="site-logo/", blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("site settings")
        verbose_name_plural = _("site settings")

    @classmethod
    def get_solo(cls):
        return cls.objects.get_or_create(setting_id=1)[0]

    def save(self, *args, **kwargs):
        old_logo = None
        if self.pk:
            old_logo = type(self).objects.filter(pk=self.pk).values_list(
                "logo",
                flat=True,
            ).first()

        super().save(*args, **kwargs)

        if old_logo and old_logo != self.logo.name:
            self.logo.storage.delete(old_logo)
