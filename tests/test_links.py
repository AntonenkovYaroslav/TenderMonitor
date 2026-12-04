import pytest

from tenderwatch.links import (
    eis_docs_url,
    eis_notice_url,
    eis_search_url,
    extract_notice_guid,
    full_version,
    procedure_slug,
    torgi_url,
)


@pytest.mark.parametrize(
    "doc_type, slug",
    [
        ("epNotificationEF2020", "ea20"),
        ("epNotificationEZK2020", "zk20"),
        ("epNotificationEOK2020", "ok20"),
        ("epNotificationEP2020", "ep20"),
    ],
)
def test_44_sections_by_type(doc_type, slug):
    assert procedure_slug("44", doc_type) == slug


def test_615_has_own_section():
    assert procedure_slug("615", "epNotificationEF2020") == "ea615"


def test_unknown_type_has_no_section():
    assert procedure_slug("44", "epNotificationXX2099") is None
    assert procedure_slug("44", None) is None
    # У 223-ФЗ раздел зафиксирован в пути карточки, поэтому он есть всегда.
    assert procedure_slug("223", "purchaseNoticeZKESMBO") == "notice223"


def test_44_notice_and_docs_use_section():
    assert eis_notice_url("44", "0348300244026000188", "epNotificationEF2020") == (
        "https://zakupki.gov.ru/epz/order/notice/ea20/view/common-info.html"
        "?regNumber=0348300244026000188"
    )
    assert eis_docs_url("44", "0348300244026000188", "epNotificationEZK2020") == (
        "https://zakupki.gov.ru/epz/order/notice/zk20/view/documents.html"
        "?regNumber=0348300244026000188"
    )


def test_615_uses_ea615():
    assert eis_notice_url("615", "0835100000125000001").endswith(
        "/epz/order/notice/ea615/view/common-info.html?regNumber=0835100000125000001"
    )
    assert eis_docs_url("615", "0835100000125000001").endswith(
        "/epz/order/notice/ea615/view/documents.html?regNumber=0835100000125000001"
    )


def test_223_notice_url_matches_working_example():
    assert eis_notice_url("223", "32616666317") == (
        "https://zakupki.gov.ru/epz/order/notice/notice223/common-info.html"
        "?regNumber=32616666317"
    )


def test_223_docs_url_needs_notice_guid():
    guid = "e14004b7-6207-49f8-88fb-eb2b7d2aa817"
    assert eis_docs_url("223", "32616666317", notice_guid=guid) == (
        "https://zakupki.gov.ru/epz/order/notice/notice223/documents.html"
        f"?purchaseNoticeNumber=32616666317&noticeGuid={guid}"
    )
    # Без guid адрес не собирается: документы 223-ФЗ адресуются парой номер+guid.
    assert eis_docs_url("223", "32616666317") is None


def test_extract_notice_guid_from_card():
    html = '<a href="/epz/order/notice/notice223/documents.html?purchaseNoticeNumber=1&noticeGuid=e14004b7-6207-49f8-88fb-eb2b7d2aa817">Документы</a>'
    assert extract_notice_guid(html) == "e14004b7-6207-49f8-88fb-eb2b7d2aa817"
    assert extract_notice_guid("<p>нет ссылки</p>") is None


def test_unknown_type_has_no_link():
    # Неизвестный способ закупки: ни мёртвой карточки, ни страницы поиска.
    assert eis_notice_url("44", "0348300244026000188", "epNotificationXX2099") is None
    assert eis_docs_url("44", "0348300244026000188", "epNotificationXX2099") is None


def test_ezt_notice_has_section_and_docs_tab():
    number = "0372200184026000028"
    assert procedure_slug("44", "epNotificationEZT2020") == "ezt20"
    assert eis_notice_url("44", number, "epNotificationEZT2020") == (
        f"https://zakupki.gov.ru/epz/order/notice/ezt20/view/common-info.html?regNumber={number}"
    )
    assert eis_docs_url("44", number, "epNotificationEZT2020") == (
        f"https://zakupki.gov.ru/epz/order/notice/ezt20/view/documents.html?regNumber={number}"
    )


@pytest.mark.parametrize("law", ["44", "223"])
def test_search_url_filters_law(law):
    assert f"fz{law}=on" in eis_search_url("123", law)


def test_search_url_has_required_form_params():
    url = eis_search_url("0348300244026000188", "44")
    for param in ("morphology=on", "pageNumber=1", "sortBy=UPDATE_DATE",
                  "recordsPerPage=_10", "search-filter="):
        assert param in url, param
    assert "fz44=on" in url


def test_search_url_without_law_has_only_number():
    url = eis_search_url("123")
    assert "searchString=123" in url
    assert "fz" not in url.split("results.html")[1]


def test_empty_number_returns_none():
    assert eis_notice_url("44", "") is None
    assert eis_docs_url("44", "") is None
    assert eis_search_url("") is None


def test_generated_links_are_full_site():
    guid = "e14004b7-6207-49f8-88fb-eb2b7d2aa817"
    cases = [
        (eis_notice_url("44", "0368100013926000001", "epNotificationEF2020"),),
        (eis_docs_url("44", "0368100013926000001", "epNotificationEF2020"),),
        (eis_notice_url("615", "0368100013926000001"),),
        (eis_docs_url("615", "0368100013926000001"),),
        (eis_notice_url("223", "32616666317"),),
        (eis_docs_url("223", "32616666317", notice_guid=guid),),
    ]
    for (url,) in cases:
        assert url, "ссылка не должна быть пустой"
        assert "printForm" not in url
        assert "slabovid" not in url


def test_full_version_replaces_print_form_with_search():
    dead = "https://zakupki.gov.ru/epz/order/notice/printForm/view.html?regNumber=0368100013926000001"
    url = full_version(dead)
    assert url == eis_search_url("0368100013926000001")
    assert "printForm" not in url


def test_full_version_keeps_normal_page():
    url = eis_notice_url("44", "0368100013926000001", "epNotificationEF2020")
    assert full_version(url) == url


def test_torgi_prefers_href_and_builds_from_numbers():
    href = "https://torgi.gov.ru/new/public/lots/lot/21000002210000010811_1"
    assert torgi_url(href=href) == href
    assert torgi_url(notice_number="21000002210000010811", lot_number="1") == href
    assert torgi_url() is None
