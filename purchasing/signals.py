from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import PurchaseAttachment


@receiver(post_delete, sender=PurchaseAttachment)
def delete_attachment_file(sender, instance, **kwargs):
    """Delete stored bytes after a row or its parent request is committed for deletion."""
    if not instance.file:
        return
    storage = instance.file.storage
    name = instance.file.name
    def cleanup():
        try:
            storage.delete(name)
        except OSError:
            # A storage failure must not turn a successful database deletion into a 500 response.
            pass

    transaction.on_commit(cleanup)
