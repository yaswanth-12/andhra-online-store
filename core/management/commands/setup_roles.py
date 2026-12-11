from django.core.management.base import BaseCommand

from core.roles import sync_roles


class Command(BaseCommand):
    help = "Create or update the back-office role groups (SRS B1)."

    def handle(self, *args, **opts):
        for name in sync_roles():
            self.stdout.write(f"Role ready: {name}")
