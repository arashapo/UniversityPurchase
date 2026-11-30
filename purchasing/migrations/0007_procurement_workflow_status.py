from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("purchasing", "0006_preapprovalreview")]

    operations = [
        migrations.AddField(
            model_name="procuremententry",
            name="status",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AlterField(
            model_name="procuremententry",
            name="kind",
            field=models.CharField(
                choices=[
                    ("workflow_status", "وضعیت گردش کارپردازی"),
                    ("purchase_status", "وضعیت خرید"),
                    ("supply_status", "وضعیت تأمین کالا"),
                    ("progress", "میزان پیشرفت"),
                    ("delivery_partial", "تحویل جزئی"),
                    ("delivery_full", "تحویل کامل"),
                    ("note", "یادداشت کارپردازی"),
                ],
                max_length=20,
            ),
        ),
    ]
