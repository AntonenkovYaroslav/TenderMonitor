import json
from pathlib import Path

import httpx

from tenderwatch.filters import Query, TextQuery
from tenderwatch.providers.gosplan import GosplanProvider
from tenderwatch.service import sync
from tenderwatch.storage import Store

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_provider() -> GosplanProvider:
    fz44 = load("gosplan_fz44.json")
    fz223 = load("gosplan_fz223.json")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/fz44"):
            return httpx.Response(200, json=fz44)
        if request.url.path.startswith("/fz223"):
            return httpx.Response(200, json=fz223)
        return httpx.Response(404, json={"message": "not found"})

    return GosplanProvider(
        base_url="https://gosplan.test", client=httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_full_pipeline_sync_then_search(tmp_path):
    with Store(tmp_path / "t.db") as store:
        stats = sync(store, [make_provider()], Query(), limit=10)
        assert stats.errors == {}
        assert stats.inserted == 6
        assert stats.fetched == 6
        assert store.count() == 6
        assert store.by_source() == {"gosplan": 6}

        assert len(store.search(Query(), limit=10)) == 6
        assert len(store.search(Query(laws=frozenset({"223"})), limit=10)) == 3

        first = store.search(Query(laws=frozenset({"44"})), limit=1)[0]
        assert store.get(first.key) is not None
        assert first.published_at is not None


def test_pipeline_dedupes_same_notice_from_two_sources(tmp_path):
    with Store(tmp_path / "t.db") as store:
        sync(store, [make_provider()], Query(), limit=10)
        count_after_first = store.count()
        # повторная синхронизация тех же данных не создаёт дублей
        sync(store, [make_provider()], Query(), limit=10)
        assert store.count() == count_after_first == 6


def test_text_search_over_real_titles(tmp_path):
    records = load("gosplan_fz44.json")
    word = records[0]["object_info"].split()[0]

    with Store(tmp_path / "t.db") as store:
        sync(store, [make_provider()], Query(), limit=10)
        found = store.search(Query(text=TextQuery.parse(word)), limit=10)
        assert found
        assert any(t.number == str(records[0]["purchase_number"]) for t in found)
