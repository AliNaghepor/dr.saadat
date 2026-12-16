from django.db import models


class ManagerRecoveryReceipt(models.Model):
    """Consumed signed recovery nonce; persists even if a user is removed."""

    nonce = models.UUIDField(primary_key=True, editable=False)
    installation = models.ForeignKey("clinic.Installation", on_delete=models.PROTECT)
    target_user_id = models.PositiveBigIntegerField()
    artifact_digest = models.CharField(max_length=64)
    support_case = models.CharField(max_length=128)
    consumed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return str(self.nonce)
