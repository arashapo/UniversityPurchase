# Generated for sequential preliminary review signatures.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("purchasing", "0005_purchaseattachment"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PreApprovalReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cycle", models.PositiveIntegerField()),
                ("order", models.PositiveSmallIntegerField()),
                ("status", models.CharField(choices=[("pending", "در انتظار"), ("approved", "امضا شد"), ("cancelled", "لغو شد")], default="pending", max_length=20)),
                ("signature", models.FileField(blank=True, default="", upload_to="pre_review_signatures/")),
                ("signed_at", models.DateTimeField(blank=True, null=True)),
                ("request", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pre_reviews", to="purchasing.purchaserequest")),
                ("reviewer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="pre_approval_reviews", to=settings.AUTH_USER_MODEL)),
                ("selected_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="selected_pre_reviews", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["cycle", "order"]},
        ),
        migrations.AddConstraint(
            model_name="preapprovalreview",
            constraint=models.UniqueConstraint(fields=("request", "cycle", "order"), name="unique_pre_review_order"),
        ),
    ]
