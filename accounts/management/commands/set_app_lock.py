from datetime import datetime

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import SiteSettings


class Command(BaseCommand):
    help = "تاریخ قفل خودکار سامانه و کد فعال‌سازی را تنظیم می‌کند، یا با --clear غیرفعال می‌کند."

    def add_arguments(self, parser):
        parser.add_argument("--date", help="تاریخ قفل، به شکل YYYY-MM-DD، مثل 2027-03-01")
        parser.add_argument("--code", help="کدی که برای باز کردن قفل لازم خواهد بود")
        parser.add_argument("--clear", action="store_true", help="غیرفعال کردن کامل قفل خودکار")

    def handle(self, *args, **opts):
        s = SiteSettings.load()
        if opts["clear"]:
            s.lock_date = None
            s.unlock_code_hash = ""
            s.unlocked_at = None
            s.unlock_fail_count = 0
            s.unlock_fail_until = None
            s.save()
            self.stdout.write(self.style.SUCCESS("قفل خودکار سامانه غیرفعال شد."))
            return

        if not opts["date"] or not opts["code"]:
            raise CommandError("برای تنظیم قفل، هر دو مقدار --date و --code لازم است (یا به‌جای آن‌ها --clear بزنید).")
        try:
            d = datetime.strptime(opts["date"], "%Y-%m-%d")
        except ValueError:
            raise CommandError("تاریخ باید به شکل YYYY-MM-DD باشد، مثل 2027-03-01")

        s.lock_date = timezone.make_aware(d)
        s.unlock_code_hash = make_password(opts["code"])
        s.unlocked_at = None
        s.unlock_fail_count = 0
        s.unlock_fail_until = None
        s.save()
        self.stdout.write(self.style.SUCCESS(
            f"از تاریخ {opts['date']} سامانه قفل خواهد شد. کد فعال‌سازی ثبت شد "
            "(در دیتابیس فقط هش آن ذخیره شده، نه خود کد)."
        ))
