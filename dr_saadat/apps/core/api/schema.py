"""OpenAPI post-processing for the shared HTTP error contract."""

from __future__ import annotations

from typing import Any

_ERROR_RESPONSES = {
    "400": "The request is invalid or failed validation.",
    "401": "Authentication is required or failed.",
    "403": "The authenticated user is not permitted to perform this operation.",
    "404": "The requested resource or route was not found.",
    "405": "The HTTP method is not supported by this resource.",
    "406": "The requested response representation is not supported.",
    "409": "The request conflicts with the current resource state.",
    "415": "The request media type is not supported.",
    "429": "The request was rate limited.",
    "500": "An unexpected server-side failure occurred.",
    "503": "The service or a required dependency is temporarily unavailable.",
}

_ERROR_ENVELOPE = {
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {"$ref": "#/components/schemas/ApiError"},
    },
}

_ERROR_COMPONENTS = {
    "ApiErrorDetail": {
        "type": "object",
        "required": ["field", "code", "message"],
        "properties": {
            "field": {"type": "string", "nullable": True},
            "code": {"type": "string"},
            "message": {"type": "string"},
        },
    },
    "ApiError": {
        "type": "object",
        "required": ["code", "message", "details"],
        "properties": {
            "code": {"type": "string"},
            "message": {"type": "string"},
            "details": {
                "type": "array",
                "items": {"$ref": "#/components/schemas/ApiErrorDetail"},
            },
        },
    },
    "ApiErrorEnvelope": _ERROR_ENVELOPE,
}


def add_standard_error_responses(
    result: dict[str, Any],
    generator: Any,
    request: Any,
    public: bool,
) -> dict[str, Any]:
    """Describe the runtime error envelope and correlation headers on API operations."""
    components = result.setdefault("components", {}).setdefault("schemas", {})
    for name, schema in _ERROR_COMPONENTS.items():
        components.setdefault(name, schema)

    for path, path_item in result.get("paths", {}).items():
        if not path.startswith("/api/v1/"):
            continue
        for method, operation in path_item.items():
            if method.lower() not in {
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "options",
                "head",
                "trace",
            } or not isinstance(operation, dict):
                continue

            responses = operation.setdefault("responses", {})
            for response in responses.values():
                if isinstance(response, dict):
                    response_headers = response.get("headers")
                    if not isinstance(response_headers, dict):
                        response_headers = {}
                        response["headers"] = response_headers
                    response_headers.setdefault(
                        "X-Request-ID",
                        {
                            "description": "Request correlation identifier.",
                            "schema": {"type": "string"},
                        },
                    )
            for status, description in _ERROR_RESPONSES.items():
                response = responses.get(status)
                if not isinstance(response, dict):
                    response = {}
                    responses[status] = response
                response.setdefault("description", description)
                response["content"] = {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ApiErrorEnvelope"}
                    }
                }
                headers = response.get("headers")
                if not isinstance(headers, dict):
                    headers = {}
                    response["headers"] = headers
                headers.setdefault(
                    "X-Request-ID",
                    {
                        "description": "Request correlation identifier.",
                        "schema": {"type": "string"},
                    },
                )
                if status == "429":
                    headers.setdefault(
                        "Retry-After",
                        {
                            "description": "Seconds to wait before retrying, when provided.",
                            "schema": {"type": "integer"},
                        },
                    )

    return result
