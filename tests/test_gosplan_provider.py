import json
from pathlib import Path

from tenderwatch.normalize import MSK
from tenderwatch.providers.gosplan import parse_record

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parse_live_fz44_records():
    records = load("gosplan_fz44.json")
    assert records
    tenders = [parse_record(record, "44") for record in records]
    for tender, record in zip(tenders, records):
        assert tender.law == "44"
        assert tender.source == "gosplan"
        assert tender.number == str(record["purchase_number"])
        assert tender.title
        assert tender.published_at is not None and tender.published_at.tzinfo == MSK
        assert tender.purchase_type == record["purchase_type"]
        assert tender.raw is record


def test_parse_live_fz223_records():
    tenders = [parse_record(record, "223") for record in load("gosplan_fz223.json")]
    assert tenders
    assert all(t.law == "223" and t.number for t in tenders)
    assert any(t.customers for t in tenders)


def test_key_ignores_source_for_dedup():
    tender = parse_record(load("gosplan_fz44.json")[0], "44")
    assert tender.key == f"44:{tender.number}"
    assert tender.key.startswith("44:0") or tender.number.startswith("0")
