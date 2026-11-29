from django.db import migrations, models


def normalize_legacy_roles(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    User.objects.filter(requested_role__in=["manager", "warehouse_keeper"]).update(requested_role="normal_user")
    User.objects.filter(approved_role__in=["manager", "warehouse_keeper"]).update(approved_role="normal_user")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_user_last_seen_auditlog")]

    operations = [
        migrations.RunPython(normalize_legacy_roles, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user", name="requested_role",
            field=models.CharField(blank=True, choices=[("purchaser", "کارپرداز"), ("normal_user", "کاربر عادی")], default="", max_length=20),
        ),
        migrations.AlterField(
            model_name="user", name="approved_role",
            field=models.CharField(blank=True, choices=[("purchaser", "کارپرداز"), ("normal_user", "کاربر عادی")], default="", max_length=20),
        ),
    ]
