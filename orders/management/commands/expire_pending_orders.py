from django.core.management.base import BaseCommand

from orders.services import expire_stale_orders


class Command(BaseCommand):
    help = "Mark unpaid orders whose payment window has passed as expired. Run every few minutes from cron."

    def handle(self, *args, **opts):
        n = expire_stale_orders()
        self.stdout.write(f"Expired {n} pending order(s).")
