from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organization", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="hospitalrole",
            name="role",
            field=models.CharField(
                choices=[
                    ("local_manager", "مدیر محلی"),
                    ("procurement_agent", "کارپرداز"),
                ],
                default="local_manager",
                max_length=20,
            ),
        ),
    ]
