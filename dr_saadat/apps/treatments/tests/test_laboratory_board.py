from datetime import timedelta

import pytest
from django.utils import timezone

from .test_api import _admin, _limited_client, _patient

URL = "/api/v1/treatments/laboratory-orders/"


@pytest.mark.django_db
def test_work_teeth_note_and_tracking_survive_real_reads_and_edit() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    today = timezone.localdate()
    note = "دندان ۲۴: اینله سرامیکی\nدندان ۲۶: روکش PFM"
    data = {
        "patient_id": str(patient.pk),
        "laboratory_name": "لابراتوار آزمایشی",
        "sent_on": (today - timedelta(days=2)).isoformat(),
        "expected_on": (today - timedelta(days=1)).isoformat(),
        "work_types": ["اینله سرامیکی", "روکش PFM"],
        "tooth_numbers": [24, 26],
        "shade": "A2",
        "note": note,
    }
    created = client.post(URL, data, format="json")
    assert created.status_code == 201, created.data
    code = created.data["tracking_code"]
    assert code.startswith("LAB-")
    detail = URL + created.data["id"] + "/"
    saved = client.get(detail)
    assert saved.data["work_types"] == data["work_types"]
    assert saved.data["tooth_numbers"] == [24, 26]
    assert saved.data["note"] == note and saved.data["shade"] == "A2"
    assert client.get(URL, {"board": "true", "view": "overdue"}).data["counts"]["overdue"] == 1
    result = client.patch(
        detail,
        {
            "updated_at": saved.data["updated_at"],
            "work_types": ["روکش PFM", "ونیر سرامیکی"],
            "tooth_numbers": [26, 34],
            "note": "۲۶: روکش PFM\n۳۴: ونیر سرامیکی",
            "expected_on": today.isoformat(),
            "shade": "A3",
        },
        format="json",
    )
    assert result.status_code == 200, result.data
    assert result.data["tracking_code"] != code
    packet = client.get(URL, {"board": "true", "query_unused": "value"})
    assert packet.status_code == 400
    packet = client.get(URL, {"board": "true", "work": "ونیر سرامیکی", "view": "today", "q": code})
    assert packet.status_code == 200, packet.data
    assert packet.data["count"] == 1
    row = packet.data["results"][0]
    assert row["patient"]["id"] == str(patient.pk)
    assert row["patient"]["file_number"] == patient.file_number
    assert row["tooth_numbers"] == [26, 34]
    assert row["note"] == "۲۶: روکش PFM\n۳۴: ونیر سرامیکی"
    assert row["shade"] == "A3" and row["order_reference"] == code
    assert [event["kind"] for event in row["history"]] == ["created", "edited"]
    assert client.get(URL, {"board": "true", "work": "اینله سرامیکی"}).data["count"] == 0


@pytest.mark.django_db
def test_rejects_bad_selections_and_preserves_legacy_text() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    today = timezone.localdate().isoformat()
    data = {
        "patient_id": str(patient.pk),
        "laboratory_name": "Test lab",
        "sent_on": today,
        "expected_on": today,
    }
    invalid_selections: tuple[dict[str, list[str] | list[int]], ...] = (
        {"work_types": []},
        {"work_types": ["PFM", "pfm"]},
        {"work_types": ["Crown"], "tooth_numbers": [24, 24]},
        {"work_types": ["Crown"], "tooth_numbers": [99]},
    )
    for changes in invalid_selections:
        assert client.post(URL, {**data, **changes}, format="json").status_code == 400
    legacy = client.post(URL, {**data, "work_description": "Legacy work note: 24"}, format="json")
    assert legacy.status_code == 201, legacy.data
    row = client.get(URL, {"board": "true"}).data["results"][0]
    assert row["work_description"] == "Legacy work note: 24"
    assert row["work_types"] == [] and row["tooth_numbers"] == []
    reader = _limited_client("patients.read", "treatments.lab.read")
    assert reader.get(URL, {"board": "true"}).status_code == 200
    assert (
        reader.patch(
            URL + row["id"] + "/",
            {"updated_at": row["updated_at"], "tooth_numbers": [24]},
            format="json",
        ).status_code
        == 403
    )
