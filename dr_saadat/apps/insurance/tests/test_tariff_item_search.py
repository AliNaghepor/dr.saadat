import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.insurance.models import InsuranceTariffItem, InsuranceTariffVersion, Insurer


@pytest.mark.django_db
def test_active_tariff_item_search_filters_and_paginates() -> None:
    admin = get_user_model().objects.create_superuser(
        username="tariff-search-admin", password="unused"
    )
    client = APIClient()
    client.force_authenticate(admin)

    def plan(code: str, active: bool = True) -> Insurer:
        return Insurer.objects.create(
            code=code, name=code, is_active=active, created_by=admin, updated_by=admin
        )

    def item(
        insurer: Insurer, version: int, active: bool, code: str, price: int
    ) -> InsuranceTariffItem:
        tariff = InsuranceTariffVersion.objects.create(
            insurer=insurer,
            version_number=version,
            is_active=active,
            created_by=admin,
        )
        return InsuranceTariffItem.objects.create(
            tariff_version=tariff,
            code=code,
            description="دندان‌پزشكي نمونه",
            price_rial=price,
        )

    a = plan("A")
    b = plan("B")
    ended = plan("C", False)
    first = item(a, 2, True, "١٢A", 500)
    item(a, 1, False, "12Z", 50)
    second = item(b, 1, True, "12B", 600)
    item(ended, 1, True, "12C", 100)
    path = "/api/v1/insurance/tariff-items/"
    query = "دندان پزشکی ۱۲"
    results = client.get(
        path, {key: str(value) for key, value in ({"q": query, "page_size": 1}).items()}
    )
    assert results.status_code == 200 and results.data["count"] == 2, results.data
    assert len(results.data["results"]) == 1 and results.data["next"]
    ids = {
        results.data["results"][0]["id"],
        client.get(
            path,
            {key: str(value) for key, value in ({"q": query, "page_size": 1, "page": 2}).items()},
        ).data["results"][0]["id"],
    }
    assert ids == {str(first.pk), str(second.pk)}
    filtered = client.get(
        path, {"q": "دندانپزشکی ۱۲", "insurer_id": str(a.pk), "max_price_rial": "۵۰۰"}
    ).data
    assert filtered["results"] == [
        {
            "id": str(first.pk),
            "code": first.code,
            "description": first.description,
            "price_rial": 500,
            "insurer_id": str(a.pk),
            "insurer_name": "A",
            "version_number": 2,
        }
    ]
    assert client.get(path, {"q": " ‌ "}).data["results"] == []
    for params in [{"insurer_id": "nope"}, {"max_price_rial": "-1"}, {"max_price_rial": "1.5"}]:
        assert client.get(path, {"q": query, **params}).status_code == 400
    client.force_authenticate(get_user_model().objects.create_user(username="tariff-search-denied"))
    assert client.get(path, {"q": query}).status_code == 403
