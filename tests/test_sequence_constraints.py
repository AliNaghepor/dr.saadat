"""Database-level integrity tests for installation-wide sequence allocators."""

import pytest
from django.db import IntegrityError, transaction

from dr_saadat.apps.appointments.models import AppointmentNumberSequence
from dr_saadat.apps.insurance.models import InsuranceClaimBatchSequence
from dr_saadat.apps.patients.models import PatientNumberSequence


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("model", "counter_field"),
    [
        (AppointmentNumberSequence, "next_value"),
        (PatientNumberSequence, "next_value"),
        (InsuranceClaimBatchSequence, "next_number"),
    ],
)
def test_sequence_counter_must_remain_positive(model, counter_field):
    model.objects.get_or_create(pk=1)

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            model.objects.filter(pk=1).update(**{counter_field: 0})


@pytest.mark.django_db
def test_insurance_claim_sequence_is_a_singleton():
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            InsuranceClaimBatchSequence.objects.create(pk=2, next_number=1)
