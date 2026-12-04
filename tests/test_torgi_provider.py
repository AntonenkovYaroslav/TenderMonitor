from tenderwatch.providers.torgi import _items, parse_lot


def test_items_from_page_payload():
    assert _items({"content": [{"id": 1}, {"id": 2}], "totalElements": 2}) == [{"id": 1}, {"id": 2}]
    assert _items([{"id": 1}]) == [{"id": 1}]
    assert _items({"totalElements": 0}) == []


def test_parse_lot_mapping():
    tender = parse_lot(
        {
            "id": 12345,
            "lotName": "Аренда нежилого помещения, Калининград",
            "lotStatus": "PUBLISHED",
            "biddType": "Аукцион",
            "priceMin": "1 200 000,50",
            "dynSubjRF": "39",
            "firstVersionPublicationDate": "2026-11-20T10:00:00",
            "bidEndDate": "2026-12-15T18:00:00",
        }
    )
    assert tender.key == "torgi:12345"
    assert tender.law == "torgi"
    assert tender.title.startswith("Аренда нежилого")
    assert str(tender.price) == "1200000.50"
    assert tender.region == 39
    assert tender.end_at.day == 15
    assert tender.raw["id"] == 12345


def test_parse_lot_builds_lot_url_from_href():
    tender = parse_lot(
        {"id": "abc", "lotName": "Лот", "href": "https://torgi.gov.ru/new/public/lots/lot/1_2"}
    )
    assert tender.url == "https://torgi.gov.ru/new/public/lots/lot/1_2"
    assert tender.docs_url == tender.url


def test_parse_lot_builds_lot_url_from_numbers():
    tender = parse_lot({"id": "abc", "lotName": "Лот", "noticeNumber": "21000002210000010811", "lotNumber": 1})
    assert tender.url == "https://torgi.gov.ru/new/public/lots/lot/21000002210000010811_1"


def test_parse_lot_without_lot_path_has_no_url():
    assert parse_lot({"id": "abc", "lotName": "Лот"}).url is None


def test_parse_lot_tolerates_alternative_field_names():
    tender = parse_lot(
        {
            "lotId": 7,
            "noticeObject": "Земельный участок",
            "startPrice": 500000,
            "subjectRFCode": 77,
            "createDate": "2026-10-01",
        }
    )
    assert tender.number == "7"
    assert tender.region == 77
    assert tender.price == 500000
