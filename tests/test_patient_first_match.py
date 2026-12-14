"""Single-result patient lookup must not change ordinary directory queries."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.patients.models import Patient

pytestmark = pytest.mark.django_db


def test_patient_first_match_prioritizes_exact_file_and_identity_then_earliest_file():
    actor = get_user_model().objects.create_superuser(
        username="first-match-test", password="Not-a-real-password-123!"
    )

    def patient(number, name, identifier, **extra):
        return Patient.objects.create(
            file_number=number,
            first_name=name,
            last_name="آزمایشی",
            alternate_identifier=identifier,
            created_by=actor,
            updated_by=actor,
            **extra,
        )

    earliest = patient("1", "بیمار 120", "MATCH-1", mobile="09121200000")
    exact = patient("120", "بیمار", "MATCH-120")
    duplicate_name = patient("12", "بیمار 120", "MATCH-12")
    client = APIClient()
    client.force_authenticate(actor)

    def lookup(term, expected):
        response = client.get(
            "/api/v1/patients/",
            {"q": term, "match": "first", "ordering": "-file_number", "page_size": 1},
        )
        assert response.status_code == 200, response.data
        assert response.data["count"] == 1
        assert [row["id"] for row in response.data["results"]] == [str(expected.pk)]
        assert response.data["next"] is None

    lookup("۱۲۰", exact)
    lookup("MATCH-12", duplicate_name)
    lookup("بیمار 120", earliest)
    lookup("09121200000", earliest)
    response = client.get("/api/v1/patients/", {"q": "120"})
    assert response.status_code == 200
    assert response.data["count"] >= 2
    response = client.get("/api/v1/patients/", {"q": "ناموجود", "match": "first"})
    assert response.status_code == 200
    assert response.data["count"] == 0
