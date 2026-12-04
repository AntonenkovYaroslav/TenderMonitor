from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Sequence

from .filters import Query
from .models import Tender
from .providers.base import HttpProvider, ProviderError
from .storage import Store

_FILL_FIELDS = (
    "url", "price", "region", "purchase_type", "status", "published_at", "updated_at", "end_at",
    "guarantee",
)


def merge_tenders(primary: Tender, duplicate: Tender) -> Tender:
    """Сливает дубль в основную запись, заполняя только пустые поля."""
    for name in _FILL_FIELDS:
        if getattr(primary, name) in (None, "", []):
            setattr(primary, name, getattr(duplicate, name))
    if not primary.okpd2:
        primary.okpd2 = list(duplicate.okpd2)
    if not primary.customers:
        primary.customers = list(duplicate.customers)
    if not primary.delivery_places:
        primary.delivery_places = list(duplicate.delivery_places)
    if len(duplicate.title) > len(primary.title):
        primary.title = duplicate.title
    return primary


@dataclass
class SyncStats:
    inserted: int = 0
    merged: int = 0
    unchanged: int = 0
    fetched: int = 0
    errors: dict[str, str] = field(default_factory=dict)

    def add(self, status: str) -> None:
        setattr(self, status, getattr(self, status) + 1)

    def as_dict(self) -> dict[str, object]:
        return {
            "fetched": self.fetched,
            "inserted": self.inserted,
            "merged": self.merged,
            "unchanged": self.unchanged,
            "errors": self.errors,
        }


def dedupe(tenders: Iterable[Tender]) -> list[Tender]:
    """Схлопывает записи одного извещения, пришедшие из разных источников."""
    by_key: dict[str, Tender] = {}
    for tender in tenders:
        if not tender.number:
            continue
        existing = by_key.get(tender.key)
        by_key[tender.key] = merge_tenders(existing, tender) if existing else tender
    return list(by_key.values())


def sync(
    store: Store,
    providers: Sequence[HttpProvider],
    query: Query,
    *,
    limit: int = 200,
    incremental: bool = True,
) -> SyncStats:
    stats = SyncStats()
    batch: list[Tender] = []
    for provider in providers:
        provider_query = query
        if incremental:
            last = store.last_sync(provider.name)
            if last and query.updated_after is None:
                provider_query = Query(**{**query.__dict__, "updated_after": last})
        try:
            batch.extend(provider.fetch(provider_query, limit=limit))
        except ProviderError as exc:
            stats.errors[provider.name] = str(exc)
    stats.fetched = len(batch)
    for tender in dedupe(batch):
        stats.add(store.upsert(tender))
    store.commit()
    if not stats.errors:
        now = datetime.now().astimezone()
        for provider in providers:
            store.mark_sync(provider.name, now)
        store.commit()
    return stats
