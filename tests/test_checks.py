import httpx
import pytest

from tenderwatch.checks import MISSING_MARKERS, check_url, report
from tenderwatch.links import eis_file_url, extract_files

DOCS_HTML = """
<div class="documents">
  <a href="https://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=ABC123">
    Проект контракта.docx</a>
  <a href="http://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=ABC123">
    Проект контракта.docx</a>
  <a href="https://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=DEF456">
    Обоснование НМЦК.xlsx</a>
  <a href="/epz/order/notice/ea20/view/common-info.html?regNumber=1">Назад</a>
</div>
"""


def test_extract_files_returns_each_file_once():
    files = extract_files(DOCS_HTML, "44")
    assert [f["name"] for f in files] == ["Проект контракта.docx", "Обоснование НМЦК.xlsx"]
    assert files[0]["url"] == (
        "https://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=ABC123"
    )


def test_extract_files_normalises_http():
    assert all(f["url"].startswith("https://") for f in extract_files(DOCS_HTML, "44"))


def test_extract_files_ignores_navigation_links():
    assert all("filestore" in f["url"] for f in extract_files(DOCS_HTML, "44"))


def test_extract_files_empty_html():
    assert extract_files("", "44") == []


def test_file_url_per_law():
    assert eis_file_url("44", "abc") == (
        "https://zakupki.gov.ru/44fz/filestore/public/1.0/download/priz/file.html?uid=abc"
    )
    # Для 223-ФЗ шаблона нет: старый адрес /223/purchase/public/download/ был мёртвым,
    # поэтому файлы там берутся только со страницы документов.
    assert eis_file_url("223", 42) is None
    assert eis_file_url("44", "") is None
    assert eis_file_url("torgi", "x") is None


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_check_url_ok():
    with _client(lambda request: httpx.Response(200, text="<html>извещение</html>")) as client:
        result = check_url(client, "https://zakupki.gov.ru/x")
    assert result.ok and result.status == 200


def test_check_url_detects_soft_404():
    marker = MISSING_MARKERS[0]
    with _client(lambda request: httpx.Response(200, text=f"<p>{marker}.</p>")) as client:
        result = check_url(client, "https://zakupki.gov.ru/dead")
    assert not result.ok
    assert result.reason == "страница не существует"


def test_check_url_reports_http_error():
    with _client(lambda request: httpx.Response(500)) as client:
        result = check_url(client, "https://zakupki.gov.ru/x")
    assert not result.ok and result.status == 500


def test_check_url_reports_network_error():
    def boom(request):
        raise httpx.ConnectError("нет сети")

    with _client(boom) as client:
        result = check_url(client, "https://zakupki.gov.ru/x")
    assert not result.ok and result.status is None
    assert result.reason.startswith("сеть:")


def test_report_counts_failures():
    from tenderwatch.checks import LinkCheck

    checks = [
        LinkCheck("a", 200, True, "ok"),
        LinkCheck("b", 404, False, "HTTP 404"),
        LinkCheck("c", 404, False, "HTTP 404"),
    ]
    summary = report(checks)
    assert summary["checked"] == 3 and summary["ok"] == 1 and summary["failed"] == 2
    assert summary["reasons"] == {"HTTP 404": 2}
