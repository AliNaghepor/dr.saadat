from django.apps import AppConfig


class IdentityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "dr_saadat.apps.identity"
    label = "identity"
    verbose_name = "Identity"

    def ready(self) -> None:
        from dr_saadat.apps.identity import schema  # noqa: F401
