from datetime import datetime
from decimal import Decimal

from tenderwatch.normalize import (
    MSK,
    parse_datetime,
    parse_inn_list,
    parse_okpd2,
    parse_price,
    parse_region,
)


def test_naive_datetime_is_treated_as_moscow():
    dt = parse_datetime("2026-12-04T09:59:59.441000")
    assert dt == datetime(2026, 12, 4, 9, 59, 59, 441000, tzinfo=MSK)


def test_datetime_with_z_and_offset():
    assert parse_datetime("2026-12-04T09:00:00Z").hour == 12
    assert parse_datetime("2026-12-04T09:00:00+03:00").hour == 9


def test_datetime_unix_and_garbage():
    assert parse_datetime(1764846000).tzinfo is not None
    assert parse_datetime("не дата") is None
    assert parse_datetime(None) is None


def test_price_formats():
    assert parse_price("1 234 567,89") == Decimal("1234567.89")
    assert parse_price("1\xa0234\xa0567.89 руб.") == Decimal("1234567.89")
    assert parse_price("1234567") == Decimal("1234567")
    assert parse_price("") is None
    assert parse_price("—") is None


def test_region_codes():
    assert parse_region(39) == 39
    assert parse_region("77") == 77
    assert parse_region(0) is None
    assert parse_region("Москва") is None


def test_okpd2_and_inn():
    assert parse_okpd2(["45.20.10.000", {"code": "33.12.10"}]) == ["45.20.10.000", "33.12.10"]
    assert parse_inn_list([{"inn": "3906000000"}, "7701234567"]) == ["3906000000", "7701234567"]
    assert parse_inn_list(None) == []
