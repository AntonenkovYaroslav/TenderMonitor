import httpx
import pytest

from tenderwatch.checks import MISSING_MARKERS, fetch_files
from tenderwatch.links import eis_docs_candidates, eis_notice_url
from tenderwatch.models import Tender

FILE_LINK = (
    'https://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=ABC123'
)
DOCS_PAGE = f'<a href="{FILE_LINK}">Проект контракта.docx</a>'


def _tender(**kwargs):
    data = dict(source="gosplan", law="44", number="0348300244026000188",
                title="Тест", purchase_type="epNotificationEF2020")
    data.update(kwargs)
    return Tender(**data)


def _client(pages: dict[str, httpx.Response]):
    def handler(request):
        return pages.get(str(request.url), httpx.Response(404, text="нет"))

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_candidates_for_44_use_section():
    urls = eis_docs_candidates("44", "0348300244026000188", "epNotificationEF2020")
    assert urls[0] == (
        "https://zakupki.gov.ru/epz/order/notice/ea20/view/documents.html"
        "?regNumber=0348300244026000188"
    )


def test_candidates_for_unknown_44_type_are_empty():
    assert eis_docs_candidates("44", "1", "epNotificationXX2099") == []


def test_candidates_for_ezt_type_hit_ezt20_tab():
    urls = eis_docs_candidates("44", "1", "epNotificationEZT2020")
    assert urls[0] == (
        "https://zakupki.gov.ru/epz/order/notice/ezt20/view/documents.html?regNumber=1"
    )
    # Второй вариант — старый путь без /view/: мёртвый отсеет проверка страницы.
    assert all("/epz/order/notice/ezt20/" in u for u in urls)


def test_candidates_for_223_guid_first_then_number():
    guid = "e14004b7-6207-49f8-88fb-eb2b7d2aa817"
    by_guid = (
        "https://zakupki.gov.ru/epz/order/notice/notice223/documents.html"
        f"?purchaseNoticeNumber=32616666317&noticeGuid={guid}"
    )
    by_number = (
        "https://zakupki.gov.ru/epz/order/notice/notice223/documents.html"
        "?purchaseNoticeNumber=32616666317"
    )
    assert eis_docs_candidates("223", "32616666317", notice_guid=guid) == [by_guid, by_number]
    # Без guid адрес по номеру остаётся резервным: живую страницу отсеет проверка.
    assert eis_docs_candidates("223", "32616666317") == [by_number]


def test_candidates_without_number_are_empty():
    assert eis_docs_candidates("44", "") == []


def test_fetch_files_skips_dead_page_and_takes_next():
    dead_url = eis_docs_candidates("44", "0348300244026000188", "epNotificationEF2020")[0]
    live_url = eis_docs_candidates("44", "0348300244026000188", "epNotificationEF2020")[1]
    pages = {
        dead_url: httpx.Response(200, text=f"<p>{MISSING_MARKERS[0]}.</p>"),
        live_url: httpx.Response(200, text=DOCS_PAGE),
    }
    with _client(pages) as client:
        docs_url, files = fetch_files(client, _tender())
    assert docs_url == live_url
    assert [f["name"] for f in files] == ["Проект контракта.docx"]
    assert files[0]["url"] == FILE_LINK


def test_fetch_files_returns_nothing_when_all_pages_dead():
    pages = {u: httpx.Response(200, text=MISSING_MARKERS[0])
             for u in eis_docs_candidates("44", "0348300244026000188", "epNotificationEF2020")}
    with _client(pages) as client:
        docs_url, files = fetch_files(client, _tender())
    assert docs_url is None and files == []


def test_fetch_files_reads_guid_from_223_card():
    tender = _tender(law="223", number="32616666317", purchase_type="purchaseNoticeZKESMBO")
    card = eis_notice_url("223", "32616666317")
    docs = (
        "https://zakupki.gov.ru/epz/order/notice/notice223/documents.html"
        "?purchaseNoticeNumber=32616666317&noticeGuid=e14004b7-6207-49f8-88fb-eb2b7d2aa817"
    )
    card_html = f'<a href="/epz/order/notice/notice223/documents.html?purchaseNoticeNumber=32616666317&noticeGuid=e14004b7-6207-49f8-88fb-eb2b7d2aa817">Документы</a>'
    pages = {card: httpx.Response(200, text=card_html), docs: httpx.Response(200, text=DOCS_PAGE)}
    with _client(pages) as client:
        docs_url, files = fetch_files(client, tender)
    assert docs_url == docs
    assert [f["name"] for f in files] == ["Проект контракта.docx"]


@pytest.mark.parametrize("files,expected", [([], 0), ([{"name": "a", "url": "b"}], 1)])
def test_save_files_writes_docs_and_files(tmp_path, files, expected):
    from tenderwatch.checks import save_files
    from tenderwatch.storage import Store

    with Store(tmp_path / "t.db") as store:
        store.upsert(_tender())
        save_files(store, {_tender().key: {"docs_url": "https://example.org/d", "files": files}})
        row = store.conn.execute("SELECT docs_url, files FROM tenders").fetchone()
    assert row["docs_url"] == "https://example.org/d"
    assert len(__import__("json").loads(row["files"])) == expected
