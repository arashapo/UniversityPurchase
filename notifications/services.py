from .models import Notification


def notify(user, message, link=""):
    if user is None:
        return None
    return Notification.objects.create(recipient=user, message=message[:300], link=link)
