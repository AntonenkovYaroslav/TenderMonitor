from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .links import eis_docs_url, eis_notice_url
from .storage import Store


def _direct(built: str | None, stored: str | None) -> str | None:
    """Адрес карточки по шаблону ЕИС важнее сохранённого; поиск в интерфейс не отдаём."""
    if built:
        return built
    if stored and "extendedsearch" not in stored:
        return stored
    return None


def export_dataset(store: Store, *, limit: int = 5000) -> dict[str, Any]:
    """Готовит данные для статического интерфейса: только то, что нужно карточкам."""
    rows = store.conn.execute(
        "SELECT key, source, sources, law, number, title, price, currency, region, okpd2, customers, "
        "purchase_type, status, published_at, end_at, url, docs_url, files "
        "FROM tenders ORDER BY published_at DESC LIMIT ?",
        (limit,),
    ).fetchall()

    items = []
    for row in rows:
        items.append(
            {
                "key": row["key"],
                "source": row["source"],
                "sources": json.loads(row["sources"] or "[]"),
                "law": row["law"],
                "number": row["number"],
                "title": row["title"],
                "price": row["price"],
                "currency": row["currency"],
                "region": row["region"],
                "okpd2": json.loads(row["okpd2"] or "[]"),
                "customers": json.loads(row["customers"] or "[]"),
                "purchase_type": row["purchase_type"],
                "status": row["status"],
                "published_at": row["published_at"],
                "end_at": row["end_at"],
                "url": _direct(
                    eis_notice_url(row["law"], row["number"], row["purchase_type"]), row["url"]
                ),
                "docs_url": _direct(
                    eis_docs_url(row["law"], row["number"], row["purchase_type"]), row["docs_url"]
                ),
                "files": json.loads(row["files"] or "[]"),
            }
        )

    return {
        "generated_at": store.conn.execute("SELECT datetime('now')").fetchone()[0],
        "total": store.count(),
        "by_source": store.by_source(),
        "items": items,
    }


def write_dataset(store: Store, path: str | Path, *, limit: int = 5000) -> int:
    payload = export_dataset(store, limit=limit)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(payload["items"])
