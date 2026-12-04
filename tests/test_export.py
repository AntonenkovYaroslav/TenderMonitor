import json
from decimal import Decimal

from tenderwatch.export import export_dataset, write_dataset
from tenderwatch.models import Tender
from tenderwatch.storage import Store


def seed(store: Store) -> None:
    store.upsert(
        Tender(
            source="gosplan",
            law="44",
            number="0348300244026000188",
            title="Поставка лекарственных препаратов",
            price=Decimal("83646.42"),
            region=50,
            okpd2=["21.20.10"],
            customers=["5001000000"],
        )
    )
    store.upsert(
        Tender(source="torgi", law="torgi", number="123", title="Аренда помещения", region=39)
    )
    store.commit()


def test_export_dataset_shape(tmp_path):
    with Store(tmp_path / "t.db") as store:
        seed(store)
        payload = export_dataset(store)
    assert payload["total"] == 2
    assert len(payload["items"]) == 2
    assert set(payload["items"][0]) == {
        "key", "source", "sources", "law", "number", "title", "price", "currency", "region",
        "okpd2", "customers", "purchase_type", "status", "published_at", "end_at", "url",
        "docs_url",
        "files",
    }
    laws = {item["law"] for item in payload["items"]}
    assert laws == {"44", "torgi"}


def test_write_dataset_is_readable_json(tmp_path):
    with Store(tmp_path / "t.db") as store:
        seed(store)
        target = tmp_path / "web" / "data.json"
        assert write_dataset(store, target) == 2
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["total"] == 2
    assert payload["generated_at"]


def test_export_respects_limit(tmp_path):
    with Store(tmp_path / "t.db") as store:
        seed(store)
        assert len(export_dataset(store, limit=1)["items"]) == 1
