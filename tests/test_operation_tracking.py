"""Public tracking numbers are stable, short, and isolated by workflow."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import close_old_connections, connections, transaction

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.audit.models import AuditEvent


@pytest.mark.django_db(transaction=True)
def test_tracking_counters_are_atomic_and_independent() -> None:
    with pytest.raises(RuntimeError), transaction.atomic():
        record_event(action="test.rolled-back", module="patients", tracking_prefix="PAT")
        raise RuntimeError("roll back the operation")
    barrier = Barrier(4)

    def allocate(_: int) -> str | None:
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return record_event(
                action="test.pat", module="patients", tracking_prefix="PAT"
            ).tracking_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=4) as executor:
        codes = list(executor.map(allocate, range(4)))
    assert set(codes) == {"PAT-1", "PAT-2", "PAT-3", "PAT-4"}
    assert (
        record_event(action="test.lab", module="treatments", tracking_prefix="LAB").tracking_code
        == "LAB-1"
    )
    assert (
        record_event(action="test.trt", module="treatments", tracking_prefix="TRT").tracking_code
        == "TRT-1"
    )
    assert (
        record_event(action="test.pat", module="patients", tracking_prefix="PAT").tracking_code
        == "PAT-5"
    )
    assert not AuditEvent.objects.filter(action="test.rolled-back").exists()
