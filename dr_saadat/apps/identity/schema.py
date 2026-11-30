"""OpenAPI authentication scheme for the clinic session cookie."""

from typing import Any

from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ClinicSessionAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = (
        "dr_saadat.apps.identity.infrastructure.authentication.ClinicSessionAuthentication"
    )
    name = "clinicSessionAuth"

    def get_security_definition(self, auto_schema: Any) -> dict[str, str]:
        return {"type": "apiKey", "in": "cookie", "name": "sessionid"}
