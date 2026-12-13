import secrets

from django.db import migrations, models

import accounts.models

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def give_every_account_an_id(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    used = set()
    for u in User.objects.all():
        while True:
            value = "AOS-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
            if value not in used:
                break
        used.add(value)
        u.account_id = value
        u.save(update_fields=["account_id"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_initial")]

    operations = [
        migrations.AddField("user", "account_id", models.CharField(max_length=14, null=True, editable=False)),
        migrations.RunPython(give_every_account_an_id, migrations.RunPython.noop),
        migrations.AlterField(
            "user", "account_id",
            models.CharField(
                default=accounts.models.new_account_id, editable=False, max_length=14, unique=True,
                help_text="Permanent. Orders, addresses and favourites belong to this account, not to the phone or email.",
            ),
        ),
    ]
