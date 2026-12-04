from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Iterable, Iterator

from .models import Tender

MAX_REGIONS_PER_REQUEST = 10
MAX_CLASSIFIERS_PER_REQUEST = 10
MAX_PUBLISHED_INTERVAL = timedelta(days=365)

_QUOTED = re.compile(r'"([^"]+)"|«([^»]+)»')


def _collapse(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").split())


@dataclass(frozen=True)
class TextQuery:
    """Разбор поисковой строки: фразы в кавычках, обычные слова и исключения через минус."""

    phrases: tuple[str, ...] = ()
    words: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()

    @classmethod
    def parse(cls, raw: str | None) -> "TextQuery":
        if not raw or not raw.strip():
            return cls()
        text = raw
        phrases: list[str] = []
        for match in _QUOTED.finditer(text):
            phrase = match.group(1) or match.group(2) or ""
            if phrase.strip():
                phrases.append(_collapse(phrase))
            text = text.replace(match.group(0), " ")
        words: list[str] = []
        excluded: list[str] = []
        for token in text.split():
            token = token.strip(",.;:!?()").lower().replace("ё", "е")
            if not token:
                continue
            if token.startswith("-") and len(token) > 1:
                excluded.append(token[1:])
            else:
                words.append(token)
        return cls(tuple(phrases), tuple(words), tuple(excluded))

    @property
    def is_empty(self) -> bool:
        return not (self.phrases or self.words)

    def matches(self, text: str) -> bool:
        haystack = _collapse(text)
        if any(word in haystack for word in self.excluded):
            return False
        if any(phrase not in haystack for phrase in self.phrases):
            return False
        return all(word in haystack for word in self.words)

    def as_provider_text(self) -> str | None:
        parts = [f'"{p}"' for p in self.phrases] + list(self.words)
        parts += [f"-{w}" for w in self.excluded]
        return " ".join(parts) or None


@dataclass(frozen=True)
class Query:
    """Фильтры по всем группам. Пустое значение означает «не фильтровать»."""

    text: TextQuery = field(default_factory=TextQuery)
    laws: frozenset[str] = frozenset()
    sources: frozenset[str] = frozenset()
    regions: frozenset[int] = frozenset()
    okpd2: tuple[str, ...] = ()
    purchase_types: frozenset[str] = frozenset()
    stages: frozenset[str] = frozenset()
    statuses: frozenset[str] = frozenset()
    customers: frozenset[str] = frozenset()
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    guarantee_max: Decimal | None = None
    published_after: datetime | None = None
    published_before: datetime | None = None
    updated_after: datetime | None = None
    updated_before: datetime | None = None
    end_after: datetime | None = None
    end_before: datetime | None = None
    has_price: bool | None = None

    def matches(self, tender: Tender) -> bool:
        if self.laws and tender.law not in self.laws:
            return False
        if self.sources and tender.source not in self.sources:
            return False
        if self.regions and tender.region not in self.regions:
            return False
        if self.okpd2 and not any(code.startswith(p) for code in tender.okpd2 for p in self.okpd2):
            return False
        if self.purchase_types and (tender.purchase_type or "") not in self.purchase_types:
            return False
        if self.stages and str(tender.stage) not in self.stages:
            return False
        if self.statuses and (tender.status or "") not in self.statuses:
            return False
        if self.customers and not (self.customers & set(tender.customers)):
            return False
        if self.has_price is True and tender.price is None:
            return False
        if self.has_price is False and tender.price is not None:
            return False
        if self.price_min is not None and (tender.price is None or tender.price < self.price_min):
            return False
        if self.price_max is not None and (tender.price is None or tender.price > self.price_max):
            return False
        if self.guarantee_max is not None and (
            tender.guarantee is None or tender.guarantee > self.guarantee_max
        ):
            return False
        if not self._in_range(tender.published_at, self.published_after, self.published_before):
            return False
        if not self._in_range(tender.updated_at, self.updated_after, self.updated_before):
            return False
        if not self._in_range(tender.end_at, self.end_after, self.end_before):
            return False
        if not self.text.is_empty:
            haystack = " ".join(
                [tender.title, tender.number, " ".join(tender.okpd2), " ".join(tender.customers)]
            )
            if not self.text.matches(haystack):
                return False
        return True

    @staticmethod
    def _in_range(value: datetime | None, after: datetime | None, before: datetime | None) -> bool:
        if after is None and before is None:
            return True
        if value is None:
            return False
        if after is not None and value < after:
            return False
        if before is not None and value > before:
            return False
        return True

    def gosplan_params(self, *, date_param: str = "published") -> list[tuple[str, str]]:
        """Параметры запроса к API ГосПлан. Даты — только те, что поддерживает сервис."""
        params: list[tuple[str, str]] = []
        for region in sorted(self.regions)[:MAX_REGIONS_PER_REQUEST]:
            params.append(("region", str(region)))
        for code in list(self.okpd2)[:MAX_CLASSIFIERS_PER_REQUEST]:
            params.append(("classifier", code))
        if self.customers:
            for inn in sorted(self.customers):
                params.append(("customer", inn))
        text = self.text.as_provider_text()
        if text:
            params.append(("object_info", text))
        if self.published_after or self.published_before:
            after, before = self._clamp_interval(self.published_after, self.published_before)
            if after:
                params.append((f"{date_param}_after", after))
            if before:
                params.append((f"{date_param}_before", before))
        return params

    @staticmethod
    def _clamp_interval(
        after: datetime | None, before: datetime | None
    ) -> tuple[str | None, str | None]:
        if after and before and before - after > MAX_PUBLISHED_INTERVAL:
            after = before - MAX_PUBLISHED_INTERVAL
        return (
            after.isoformat() if after else None,
            before.isoformat() if before else None,
        )

    def describe(self) -> str:
        parts: list[str] = []
        for name in (
            "laws",
            "sources",
            "regions",
            "okpd2",
            "purchase_types",
            "stages",
            "statuses",
            "customers",
            "price_min",
            "price_max",
            "guarantee_max",
            "published_after",
            "published_before",
            "end_after",
        ):
            value = getattr(self, name)
            if value:
                parts.append(f"{name}={sorted(value) if isinstance(value, (frozenset, tuple)) else value}")
        if not self.text.is_empty:
            parts.append(f"text={self.text.as_provider_text()}")
        return "; ".join(parts) or "без фильтров"


def apply(query: Query, tenders: Iterable[Tender]) -> Iterator[Tender]:
    return (t for t in tenders if query.matches(t))
