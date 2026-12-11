from django.core.management.base import BaseCommand

from logistics.priority import refresh_all


class Command(BaseCommand):
    help = "Recalculate priority for all active orders (B4.8). Run hourly and just after midnight."

    def handle(self, *args, **opts):
        changed = refresh_all()
        self.stdout.write(f"{changed} order(s) changed priority")
