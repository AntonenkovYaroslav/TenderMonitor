from datetime import datetime, timedelta
from decimal import Decimal

from tenderwatch.filters import Query, TextQuery, apply
from tenderwatch.models import Tender
from tenderwatch.normalize import MSK


def tender(**kwargs) -> Tender:
    base = dict(
        source="gosplan",
        law="44",
        number="0348300244026000188",
        title="Капитальный ремонт кровли здания",
        price=Decimal("1500000"),
        region=39,
        okpd2=["45.20.10.000"],
        customers=["3906000000"],
        stage="1",
        published_at=datetime(2026, 12, 1, 10, 0, tzinfo=MSK),
        end_at=datetime(2026, 12, 12, 10, 0, tzinfo=MSK),
    )
    base.update(kwargs)
    return Tender(**base)


def test_text_query_parsing():
    tq = TextQuery.parse('ремонт кровли "капитальный ремонт" -скрипка')
    assert tq.phrases == ("капитальный ремонт",)
    assert "ремонт" in tq.words
    assert tq.excluded == ("скрипка",)


def test_text_query_matches_phrase_and_exclusion():
    tq = TextQuery.parse('"капитальный ремонт" -кровли')
    assert not tq.matches("Капитальный ремонт кровли")
    assert tq.matches("Капитальный ремонт фасада")


def test_query_filters_by_region_price_okpd2():
    q = Query(regions=frozenset({39}), price_max=Decimal("2000000"), okpd2=("45.20",))
    assert q.matches(tender())
    assert not q.matches(tender(region=50))
    assert not q.matches(tender(price=Decimal("9000000")))
    assert not q.matches(tender(okpd2=["33.12.10"]))


def test_query_filters_by_dates_and_customers():
    q = Query(
        customers=frozenset({"3906000000"}),
        published_after=datetime(2026, 11, 1, tzinfo=MSK),
        published_before=datetime(2026, 12, 2, tzinfo=MSK),
        end_after=datetime(2026, 12, 10, tzinfo=MSK),
    )
    assert q.matches(tender())
    assert not q.matches(tender(customers=["7701234567"]))
    assert not q.matches(tender(published_at=None))


def test_apply_is_generator_filter():
    items = [tender(region=39), tender(region=50, number="2")]
    assert len(list(apply(Query(regions=frozenset({39})), items))) == 1


def test_gosplan_params_limits():
    regions = frozenset(range(1, 15))
    q = Query(
        regions=regions,
        okpd2=("45", "33"),
        published_after=datetime(2024, 1, 1, tzinfo=MSK),
        published_before=datetime(2026, 12, 1, tzinfo=MSK),
    )
    params = q.gosplan_params()
    assert sum(1 for k, _ in params if k == "region") == 10
    assert ("classifier", "45") in params
    after = dict(params)["published_after"]
    before = dict(params)["published_before"]
    assert datetime.fromisoformat(before) - datetime.fromisoformat(after) <= timedelta(days=365)


def test_gosplan_params_text_and_updated_mode():
    q = Query(text=TextQuery.parse('ремонт -кровли'), customers=frozenset({"3906000000"}))
    params = dict(q.gosplan_params(date_param="updated"))
    assert params["object_info"] == "ремонт -кровли"
    assert ("customer", "3906000000") in q.gosplan_params()
