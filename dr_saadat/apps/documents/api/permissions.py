from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


class HasDocumentPermissions(BasePermission):
    """Require every clinic permission declared by a document endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permissions", ())
        return bool(required) and all(request.user.has_perm(code) for code in required)
