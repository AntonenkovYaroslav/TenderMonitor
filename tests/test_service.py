from decimal import Decimal

from tenderwatch.models import Tender
from tenderwatch.service import dedupe, merge_tenders


def test_merge_fills_only_empty_fields():
    primary = Tender(source="gosplan", law="44", number="1", title="Коротко", price=Decimal("10"))
    duplicate = Tender(
        source="eis",
        law="44",
        number="1",
        title="Более подробное описание закупки",
        price=Decimal("999"),
        url="https://example.test/1",
        region=39,
        customers=["3906000000"],
    )
    merged = merge_tenders(primary, duplicate)
    assert merged.price == Decimal("10")
    assert merged.region == 39
    assert merged.customers == ["3906000000"]
    assert merged.title.startswith("Более подробное")


def test_dedupe_collapses_same_number_across_sources():
    a = Tender(source="gosplan", law="44", number="1", title="Закупка", region=39)
    b = Tender(source="eis", law="44", number="1", title="Закупка", region=None)
    c = Tender(source="torgi", law="torgi", number="1", title="Лот")
    result = dedupe([a, b, c])
    assert len(result) == 2
    assert {t.law for t in result} == {"44", "torgi"}


def test_dedupe_drops_records_without_number():
    assert dedupe([Tender(source="x", law="44", number="", title="без номера")]) == []
