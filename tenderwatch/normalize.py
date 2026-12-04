from __future__ import annotations

from datetime import date, datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

MSK = timezone(timedelta(hours=3))
_MIN_DATE = datetime(2000, 1, 1, tzinfo=MSK)


def parse_datetime(value: Any) -> datetime | None:
    """Приводит дату из разных источников к aware-datetime в МСК.

    ЕИС отдаёт время без зоны (московское), поэтому naive-значения
    трактуются как MSK, а не как UTC.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.astimezone(MSK) if value.tzinfo else value.replace(tzinfo=MSK)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=MSK)
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(seconds, tz=timezone.utc).astimezone(MSK)
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00").replace(",", ".")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    return dt.astimezone(MSK) if dt.tzinfo else dt.replace(tzinfo=MSK)


def parse_price(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    cleaned = (
        str(value)
        .replace("\xa0", "")
        .replace(" ", "")
        .replace("₽", "")
        .replace("руб.", "")
        .replace("руб", "")
        .strip()
    )
    if not cleaned:
        return None
    if cleaned.count(",") == 1 and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def parse_region(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        code = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return code if 1 <= code <= 99 else None


def parse_okpd2(value: Any) -> list[str]:
    """Приводит ОКПД2 к списку кодов без пробелов: ['45.20.10.000']."""
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    result: list[str] = []
    for item in items:
        if not item:
            continue
        if isinstance(item, dict):
            item = item.get("code") or item.get("okpd2") or ""
        code = str(item).replace(" ", "").strip()
        if code and code not in result:
            result.append(code)
    return result


def parse_inn_list(value: Any) -> list[str]:
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    result: list[str] = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("inn") or item.get("value") or ""
        inn = "".join(ch for ch in str(item) if ch.isdigit())
        if inn and inn not in result:
            result.append(inn)
    return result


def first_present(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None
