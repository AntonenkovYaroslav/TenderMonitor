from datetime import datetime
from decimal import Decimal

from tenderwatch.filters import Query, TextQuery
from tenderwatch.models import Tender
from tenderwatch.normalize import MSK
from tenderwatch.storage import Store


def tender(number="1", source="gosplan", title="Капитальный ремонт кровли", **kwargs) -> Tender:
    base = dict(
        source=source,
        law="44",
        number=number,
        title=title,
        price=Decimal("1000"),
        region=39,
        published_at=datetime(2026, 12, 1, 10, 0, tzinfo=MSK),
    )
    base.update(kwargs)
    return Tender(**base)


def test_upsert_insert_and_unchanged(tmp_path):
    with Store(tmp_path / "t.db") as store:
        assert store.upsert(tender()) == "inserted"
        store.commit()
        assert store.upsert(tender()) == "unchanged"
        store.commit()
        assert store.count() == 1


def test_cross_source_dedup_merges_sources(tmp_path):
    with Store(tmp_path / "t.db") as store:
        store.upsert(tender(source="gosplan", url=None))
        assert store.upsert(tender(source="eis", url="https://example.test/1")) == "merged"
        store.commit()
        row = store.conn.execute("SELECT sources, url FROM tenders").fetchone()
        assert sorted(__import__("json").loads(row["sources"])) == ["eis", "gosplan"]
        assert row["url"] == "https://example.test/1"


def test_fts_search_and_filters(tmp_path):
    with Store(tmp_path / "t.db") as store:
        store.upsert(tender(number="1", title="Капитальный ремонт кровли"))
        store.upsert(tender(number="2", title="Поставка мебели", region=77, price=Decimal("5000")))
        store.commit()

        found = store.search(Query(text=TextQuery.parse("кровли")))
        assert [t.number for t in found] == ["1"]

        assert store.search(Query(text=TextQuery.parse("фасад"))) == []
        assert [t.number for t in store.search(Query(regions=frozenset({77})))] == ["2"]
        assert [t.number for t in store.search(Query(price_min=Decimal("2000")))] == ["2"]


def test_search_text_with_exclusion(tmp_path):
    with Store(tmp_path / "t.db") as store:
        store.upsert(tender(number="1", title="Ремонт кровли"))
        store.upsert(tender(number="2", title="Ремонт фасада"))
        store.commit()
        found = store.search(Query(text=TextQuery.parse("ремонт -кровли")))
        assert [t.number for t in found] == ["2"]


def test_sync_state_roundtrip(tmp_path):
    with Store(tmp_path / "t.db") as store:
        assert store.last_sync("gosplan") is None
        store.mark_sync("gosplan", datetime(2026, 12, 3, 12, 0, tzinfo=MSK))
        store.commit()
        assert store.last_sync("gosplan") == datetime(2026, 12, 3, 12, 0, tzinfo=MSK)
