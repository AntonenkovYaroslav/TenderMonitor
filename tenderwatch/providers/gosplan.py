from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Iterator

from ..filters import Query
from ..models import LAW_223, LAW_44, LAW_615, Tender
from ..normalize import (
    first_present,
    parse_datetime,
    parse_inn_list,
    parse_okpd2,
    parse_price,
    parse_region,
)
from ..links import eis_docs_url, eis_notice_url
from .base import HttpProvider

PROD_URL = "https://v2.gosplan.info"
TEST_URL = "https://v2test.gosplan.info"

LAW_PATHS = {
    LAW_44: "/fz44/purchases",
    LAW_223: "/fz223/purchases",
    LAW_615: "/pprf615/purchases",
}

DEFAULT_LAWS = (LAW_44, LAW_223)


class GosplanProvider(HttpProvider):
    """Открытые данные ЕИС через REST API ГосПлан (44-ФЗ, 223-ФЗ, ППРФ-615)."""

    name = "gosplan"
    description = "ЕИС Закупки через REST API ГосПлан; тестовый сервер работает без ключа"

    def __init__(self, *, use_test: bool = False, api_key: str | None = None, **kwargs: Any) -> None:
        base_url = kwargs.pop("base_url", None) or (TEST_URL if use_test else PROD_URL)
        api_key = api_key or os.environ.get("GOSPLAN_API_KEY")
        super().__init__(base_url=base_url, api_key=api_key, **kwargs)

    def fetch(self, query: Query, *, limit: int = 100, laws: tuple[str, ...] | None = None) -> Iterator[Tender]:
        laws = laws or tuple(sorted(query.laws)) or DEFAULT_LAWS
        for law in laws:
            path = LAW_PATHS.get(law)
            if not path:
                continue
            yield from self._fetch_law(path, law, query, limit=limit)

    def _fetch_law(self, path: str, law: str, query: Query, *, limit: int) -> Iterator[Tender]:
        page_size = min(limit, 100)
        skip = 0
        emitted = 0
        date_param = "updated" if query.updated_after else "published"
        base_params = query.gosplan_params(date_param=date_param)
        while emitted < limit and skip <= 1000:
            params = [*base_params, ("limit", str(page_size)), ("skip", str(skip)), ("sort", "published_at_desc")]
            batch = self._get_json(path, params)
            if not isinstance(batch, list) or not batch:
                return
            for record in batch:
                yield parse_record(record, law)
                emitted += 1
                if emitted >= limit:
                    return
            if len(batch) < page_size:
                return
            skip += page_size


def _doc_type(record: dict[str, Any]) -> str | None:
    """Тип извещения: purchase_type, иначе doc_type первого документа."""
    if record.get("purchase_type"):
        return str(record["purchase_type"])
    docs = record.get("docs")
    if isinstance(docs, list) and docs and isinstance(docs[0], dict):
        dt = docs[0].get("doc_type")
        return str(dt) if dt else None
    return None


def parse_record(record: dict[str, Any], law: str) -> Tender:
    """Маппинг записи индексного ответа ГосПлан в Tender.

    Схема полей проверена на живых ответах 44-ФЗ и 223-ФЗ: часть полей
    необязательна и отсутствует у отдельных извещений.
    """
    number = str(first_present(record.get("purchase_number"), record.get("reg_num"), record.get("id")) or "")
    title = str(first_present(record.get("object_info"), record.get("subject"), "") or "")
    doc_type = _doc_type(record)
    return Tender(
        source="gosplan",
        law=law,
        number=number,
        title=title or f"Извещение {number}".strip(),
        url=eis_notice_url(law, number, doc_type),
        docs_url=eis_docs_url(law, number, doc_type),
        price=parse_price(record.get("max_price")),
        currency=str(record.get("currency_code") or "RUB"),
        region=parse_region(record.get("region")),
        okpd2=parse_okpd2(record.get("okpd2")),
        ktru=parse_okpd2(record.get("ktru")),
        customers=parse_inn_list(
            first_present(record.get("customers"), record.get("customer"), record.get("owners"))
        ),
        purchase_type=record.get("purchase_type"),
        stage=str(record["stage"]) if record.get("stage") is not None else None,
        status=str(record["status"]) if record.get("status") is not None else None,
        published_at=parse_datetime(record.get("published_at") or record.get("doc_created_at")),
        updated_at=parse_datetime(record.get("updated_at") or record.get("doc_updated_at")),
        end_at=parse_datetime(
            first_present(record.get("collecting_finished_at"), record.get("submission_close_at"))
        ),
        guarantee=parse_price(record.get("contract_guarantee_amount")),
        delivery_places=_str_list(record.get("delivery_places")),
        raw=record,
    )


def _str_list(value: Any) -> list[str]:
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    return [str(item) for item in items if item]


def since_to_datetime(value: str | datetime | None) -> datetime | None:
    return parse_datetime(value) if value else None
