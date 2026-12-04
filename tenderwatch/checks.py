from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Iterable

import httpx

from .links import (
    GUID_DOCS,
    eis_docs_candidates,
    eis_notice_url,
    extract_files,
    extract_notice_guid,
    extract_notice_guid_from_url,
)
from .models import Tender
from .storage import Store

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# ЕИС отдаёт 200 и на страницу «Запрашиваемая страница не существует»,
# поэтому одного кода мало: проверяем текст-маркер.
MISSING_MARKERS = ("Запрашиваемая страница не существует", "Страница не найдена")


@dataclass
class LinkCheck:
    url: str
    status: int | None
    ok: bool
    reason: str

    def as_dict(self) -> dict:
        return {"url": self.url, "status": self.status, "ok": self.ok, "reason": self.reason}


def _client(**kwargs) -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept-Language": "ru-RU,ru;q=0.9"},
        follow_redirects=True,
        timeout=30.0,
        **kwargs,
    )


def check_url(client: httpx.Client, url: str) -> LinkCheck:
    try:
        response = client.get(url)
    except httpx.HTTPError as exc:
        return LinkCheck(url, None, False, f"сеть: {type(exc).__name__}: {exc}")
    body = response.text[:20000]
    if response.status_code >= 400:
        return LinkCheck(url, response.status_code, False, f"HTTP {response.status_code}")
    for marker in MISSING_MARKERS:
        if marker in body:
            return LinkCheck(url, response.status_code, False, "страница не существует")
    return LinkCheck(url, response.status_code, True, "ok")


def check_tender(client: httpx.Client, tender: Tender) -> list[LinkCheck]:
    urls = [u for u in (tender.url, tender.docs_url) if u]
    urls += [f.get("url", "") for f in tender.files if f.get("url")]
    return [check_url(client, url) for url in urls]


def _is_missing(response: httpx.Response) -> bool:
    """ЕИС отдаёт 200 на страницу «Запрашиваемая страница не существует»."""
    if response.status_code >= 400:
        return True
    head = response.text[:20000]
    return any(marker in head for marker in MISSING_MARKERS)


def _notice_guid(client: httpx.Client, tender: Tender) -> str | None:
    """Читает карточку и достаёт noticeGuid, если он нужен вкладке документов."""
    if tender.law not in GUID_DOCS:
        return None
    url = eis_notice_url(tender.law, tender.number, _doc_type_from_raw(tender))
    if not url:
        return None
    try:
        response = client.get(url)
    except httpx.HTTPError:
        return None
    if _is_missing(response):
        return None
    return extract_notice_guid(response.text)


def fetch_files(
    client: httpx.Client, tender: Tender
) -> tuple[str | None, list[dict[str, str]]]:
    """Ищет рабочую вкладку документов и вытаскивает прямые ссылки на файлы.

    Возвращает (подтверждённый адрес страницы документов или None, файлы).
    Для 223-ФЗ адрес вкладки без noticeGuid из карточки не построить, а для
    44/615 адрес зависит от версии интерфейса — поэтому варианты перебираются,
    а мёртвая ссылка в карточку не попадает.
    """
    doc_type = _doc_type_from_raw(tender)
    guid = None
    if tender.law in GUID_DOCS:
        # Сначала карточка: в ней лежит guid, без него документы не открыть.
        guid = extract_notice_guid_from_url(tender.docs_url) if tender.docs_url else None
        if not guid:
            guid = _notice_guid(client, tender)

    candidates: list[str] = []
    if tender.docs_url and not _is_search(tender.docs_url):
        candidates.append(tender.docs_url)
    candidates += [u for u in eis_docs_candidates(tender.law, tender.number, doc_type, guid)
                   if u not in candidates]
    candidates += [u for u in eis_docs_candidates(tender.law, tender.number, tender.purchase_type, guid)
                   if u not in candidates]

    for url in candidates:
        try:
            response = client.get(url)
        except httpx.HTTPError:
            continue
        if _is_missing(response):
            continue
        files = extract_files(response.text, tender.law)
        return url, files
    return None, []


def _is_search(url: str) -> bool:
    return "extendedsearch" in str(url)


def _doc_type_from_raw(tender: Tender) -> str | None:
    if tender.purchase_type:
        return tender.purchase_type
    docs = tender.raw.get("docs") if isinstance(tender.raw, dict) else None
    if isinstance(docs, list) and docs and isinstance(docs[0], dict):
        return docs[0].get("doc_type")
    return None


def collect_files(
    tenders: Iterable[Tender], *, ca_bundle: str | None = None, insecure: bool = False,
    delay: float = 0.5,
) -> dict[str, dict[str, Any]]:
    """Собирает файлы и подтверждённый адрес документов по каждой закупке."""
    kwargs: dict = {"verify": not insecure}
    if ca_bundle:
        kwargs["verify"] = ca_bundle
    result: dict[str, dict[str, Any]] = {}
    with _client(**kwargs) as client:
        for tender in tenders:
            docs_url, files = fetch_files(client, tender)
            if docs_url:
                result[tender.key] = {"docs_url": docs_url, "files": files}
            time.sleep(delay)
    return result


def save_files(store: Store, mapping: dict[str, dict[str, Any]]) -> int:
    updated = 0
    for key, found in mapping.items():
        store.conn.execute(
            "UPDATE tenders SET docs_url = ?, files = ? WHERE key = ?",
            (found.get("docs_url"), json.dumps(found.get("files") or [], ensure_ascii=False), key),
        )
        updated += 1
    store.conn.commit()
    return updated


def report(checks: list[LinkCheck]) -> dict:
    failed = [c for c in checks if not c.ok]
    grouped: dict[str, int] = {}
    for check in failed:
        grouped[check.reason] = grouped.get(check.reason, 0) + 1
    return {
        "checked": len(checks),
        "ok": len(checks) - len(failed),
        "failed": len(failed),
        "reasons": grouped,
        "failures": [c.as_dict() for c in failed[:50]],
    }
