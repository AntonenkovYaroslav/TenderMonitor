from __future__ import annotations

from typing import Any, Iterator

from ..filters import Query
from ..links import torgi_url
from ..models import LAW_TORGI, Tender
from ..normalize import first_present, parse_datetime, parse_price, parse_region
from .base import HttpProvider, ProviderError

PROD_URL = "https://torgi.gov.ru/new/api/public"


class TorgiProvider(HttpProvider):
    """ГИС Торги: аренда и продажа госимущества, земля, лоты банкротства.

    Контракт снят с публичной документации /new/api/public/lotcards/search;
    имена полей лота в ответе сервис менял между версиями, поэтому маппинг
    перебирает несколько известных вариантов и заполняет пропуски безопасно.
    Ответ сериализуется либо как список, либо как страница {content: [...]}.
    """

    name = "torgi"
    description = "ГИС Торги, лоты имущественных торгов (аренда, продажа, банкротство)"

    def __init__(self, *, api_key: str | None = None, **kwargs: Any) -> None:
        super().__init__(base_url=kwargs.pop("base_url", None) or PROD_URL, api_key=api_key, **kwargs)

    def fetch(self, query: Query, *, limit: int = 100, page_size: int = 50) -> Iterator[Tender]:
        statuses = sorted(query.statuses) or ["PUBLISHED"]
        regions = sorted(query.regions)
        emitted = 0
        for status in statuses:
            page = 0
            while emitted < limit:
                size = min(page_size, limit - emitted)
                # Сервис принимает поиск POST с телом: статус, регион и сортировка
                # передаются полями, а не query-параметрами.
                body: dict[str, Any] = {
                    "page": page,
                    "size": size,
                    "lotStatus": [status],
                    "sort": {"field": "firstVersionPublicationDate", "order": "DESC"},
                }
                if regions:
                    body["dynSubjRF"] = [str(code) for code in regions]
                items = _items(self._search(body, page=page, size=size, status=status, regions=regions))
                if not items:
                    return
                for item in items:
                    yield parse_lot(item)
                    emitted += 1
                    if emitted >= limit:
                        return
                if len(items) < size:
                    break
                page += 1

    def _search(self, body: dict[str, Any], **fallback: Any) -> Any:
        """Поиск карточек. POST — актуальный контракт; если сервис ответил
        ошибкой на тело, повторяем GET-параметрами, чтобы источник не «молчал»."""
        try:
            return self._post_json("/lotcards/search", body)
        except ProviderError:
            params: list[tuple[str, str]] = [
                ("lotStatus", str(fallback["status"])),
                ("page", str(fallback["page"])),
                ("size", str(fallback["size"])),
                ("sort", "firstVersionPublicationDate,desc"),
            ]
            regions = fallback.get("regions") or []
            if regions:
                params.append(("dynSubjRF", str(regions[0])))
            return self._get_json("/lotcards/search", params)


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("content", "items", "data", "lotCards"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
    return []


def parse_lot(item: dict[str, Any]) -> Tender:
    lot_id = first_present(item.get("id"), item.get("lotId"), item.get("lotCardId"))
    title = first_present(
        item.get("lotName"), item.get("noticeObject"), item.get("lotDescription"), item.get("name")
    )
    lot_url = torgi_url(
        href=first_present(item.get("href"), item.get("url")),
        notice_number=first_present(item.get("noticeNumber"), item.get("noticeId")),
        lot_number=first_present(item.get("lotNumber"), lot_id),
    )
    return Tender(
        source="torgi",
        law=LAW_TORGI,
        number=str(lot_id) if lot_id is not None else "",
        title=str(title or (f"Лот {lot_id}" if lot_id is not None else "Лот без описания")),
        url=lot_url,
        docs_url=lot_url,
        price=parse_price(first_present(item.get("priceMin"), item.get("startPrice"), item.get("price"))),
        region=parse_region(first_present(item.get("dynSubjRF"), item.get("subjectRFCode"))),
        purchase_type=first_present(item.get("biddType"), item.get("biddForm")),
        status=item.get("lotStatus"),
        published_at=parse_datetime(
            first_present(item.get("firstVersionPublicationDate"), item.get("createDate"))
        ),
        updated_at=parse_datetime(
            first_present(item.get("lastVersionPublicationDate"), item.get("modifyDate"))
        ),
        end_at=parse_datetime(
            first_present(item.get("bidEndDate"), item.get("applicationEndDate"), item.get("biddEndTime"))
        ),
        raw=item,
    )
