from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import PinCode


@receiver(pre_save, sender=PinCode)
def remember_status(sender, instance, **kwargs):
    instance._old_status = None
    if instance.pk:
        instance._old_status = PinCode.objects.filter(pk=instance.pk).values_list("status", flat=True).first()


@receiver(post_save, sender=PinCode)
def on_status_change(sender, instance, created, **kwargs):
    old = getattr(instance, "_old_status", None)
    if old == instance.status:
        return
    if instance.status == PinCode.INACTIVE and old is not None:
        from orders.lifecycle import flag_open_orders_for_pin

        flag_open_orders_for_pin(instance, f"PIN code {instance.code} was set to Inactive. Review this open order.")
    if instance.status == PinCode.ACTIVE:
        from core.models import SiteSettings

        if SiteSettings.get().notify_auto_send:
            from .notify import send_launch_emails

            send_launch_emails(instance, actor="automatic on PIN activation")
