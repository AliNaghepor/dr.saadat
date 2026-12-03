import json
import logging

from dr_saadat.apps.core.api.logging import SafeJSONFormatter
from dr_saadat.apps.core.api.request_context import (
    reset_current_request_id,
    set_current_request_id,
)


def test_json_formatter_emits_stable_fields_and_request_context() -> None:
    request_id = "d1f6b6c4-a812-4d37-b109-4d4a0b0e9a1f"
    token = set_current_request_id(request_id)
    try:
        record = logging.LogRecord(
            "dr_saadat.apps.patients",
            logging.INFO,
            __file__,
            10,
            "Patient search completed",
            (),
            None,
        )
        payload = json.loads(SafeJSONFormatter().format(record))
    finally:
        reset_current_request_id(token)

    assert payload["level"] == "INFO"
    assert payload["logger"] == "dr_saadat.apps.patients"
    assert payload["message"] == "Patient search completed"
    assert payload["request_id"] == request_id
    assert payload["timestamp"].endswith("+00:00")
    assert set(payload) == {"timestamp", "level", "logger", "message", "request_id"}


def test_json_formatter_redacts_credentials_and_bearer_tokens() -> None:
    record = logging.LogRecord(
        "dr_saadat",
        logging.ERROR,
        __file__,
        20,
        (
            "database=postgresql://clinic-user:db-password@db.internal/clinic "
            "password=plain-password token=secret-token "
            "Authorization: Bearer abc.def.ghi"
        ),
        (),
        None,
    )

    payload = json.loads(SafeJSONFormatter().format(record))

    assert "db-password" not in payload["message"]
    assert "plain-password" not in payload["message"]
    assert "secret-token" not in payload["message"]
    assert "abc.def.ghi" not in payload["message"]
    assert "postgresql://[REDACTED]@" in payload["message"]
    assert payload["request_id"] == "unavailable"


def test_json_formatter_does_not_emit_exception_tracebacks_or_extra_fields() -> None:
    record = logging.LogRecord(
        "dr_saadat",
        logging.ERROR,
        __file__,
        30,
        "Unhandled API exception type=RuntimeError",
        (),
        (RuntimeError, RuntimeError("sensitive exception detail"), None),
    )
    record.patient_name = "Sensitive Patient"

    payload = json.loads(SafeJSONFormatter().format(record))

    assert payload["message"] == "Unhandled API exception type=RuntimeError"
    assert "Sensitive Patient" not in json.dumps(payload)
    assert "sensitive exception detail" not in json.dumps(payload)
    assert "patient_name" not in payload
