from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

LAW_44 = "44"
LAW_223 = "223"
LAW_615 = "615"
LAW_TORGI = "torgi"

LAWS = (LAW_44, LAW_223, LAW_615, LAW_TORGI)

TS_FORMAT = "%Y-%m-%dT%H:%M:%S"


def _ts(value: datetime | None) -> str | None:
    """Единый формат времени: лексикографическое сравнение в SQLite совпадает с хронологическим."""
    return value.strftime(TS_FORMAT) if value else None


@dataclass(slots=True)
class Tender:
    """Нормализованное извещение или лот из любого источника."""

    source: str
    law: str
    number: str
    title: str
    url: str | None = None
    docs_url: str | None = None
    files: list[dict[str, Any]] = field(default_factory=list)
    price: Decimal | None = None
    currency: str = "RUB"
    region: int | None = None
    okpd2: list[str] = field(default_factory=list)
    ktru: list[str] = field(default_factory=list)
    customers: list[str] = field(default_factory=list)
    purchase_type: str | None = None
    stage: str | None = None
    status: str | None = None
    published_at: datetime | None = None
    updated_at: datetime | None = None
    end_at: datetime | None = None
    guarantee: Decimal | None = None
    delivery_places: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def key(self) -> str:
        """Ключ дедупликации: один и тот же номер ЕИС из разных источников схлопывается."""
        return f"{self.law}:{self.number}"

    @property
    def content_hash(self) -> str:
        payload = "|".join(
            [
                self.title.strip().lower(),
                ",".join(self.customers),
                str(self.price or ""),
                str(self.region or ""),
            ]
        )
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    def to_row(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "source": self.source,
            "law": self.law,
            "number": self.number,
            "title": self.title,
            "url": self.url,
            "docs_url": self.docs_url,
            "files": json.dumps(self.files, ensure_ascii=False),
            "price": float(self.price) if self.price is not None else None,
            "currency": self.currency,
            "region": self.region,
            "okpd2": json.dumps(self.okpd2, ensure_ascii=False),
            "ktru": json.dumps(self.ktru, ensure_ascii=False),
            "customers": json.dumps(self.customers, ensure_ascii=False),
            "purchase_type": self.purchase_type,
            "stage": self.stage,
            "status": self.status,
            "published_at": _ts(self.published_at),
            "updated_at": _ts(self.updated_at),
            "end_at": _ts(self.end_at),
            "guarantee": float(self.guarantee) if self.guarantee is not None else None,
            "delivery_places": json.dumps(self.delivery_places, ensure_ascii=False),
            "content_hash": self.content_hash,
            "raw": json.dumps(self.raw, ensure_ascii=False, default=str),
        }
