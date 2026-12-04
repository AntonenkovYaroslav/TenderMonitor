from __future__ import annotations

import re
from urllib.parse import quote

EIS = "https://zakupki.gov.ru"
TORGI = "https://torgi.gov.ru"

# Пути страниц ЕИС по закону: `{slug}` — раздел способа закупки, который
# подставляется для 44-ФЗ. У остальных законов раздел зафиксирован в пути.
LAW_PATHS: dict[str, dict[str, str]] = {
    "44": {
        "notice": "/epz/order/notice/{slug}/view/common-info.html",
        "docs": "/epz/order/notice/{slug}/view/documents.html",
    },
    "615": {
        "notice": "/epz/order/notice/ea615/view/common-info.html",
        "docs": "/epz/order/notice/ea615/view/documents.html",
    },
    "223": {
        "notice": "/epz/order/notice/notice223/common-info.html",
        # Документам 223-ФЗ нужен noticeGuid из карточки, поэтому адрес
        # собирается отдельной функцией, а не подстановкой regNumber.
        "docs": "/epz/order/notice/notice223/documents.html",
    },
}

# Способ закупки 44-ФЗ задаёт раздел ЕИС: у аукциона, котировок и конкурса
# свои адреса. Тип приходит в данных извещения.
SECTION_BY_TYPE: dict[str, str] = {
    "epNotificationEF2020": "ea20",
    "epNotificationEF2020N": "ea20",
    "epNotificationEZK2020": "zk20",
    "epNotificationEOK2020": "ok20",
    "epNotificationEP2020": "ep20",
    "epNotificationEZT2020": "ezt20",
    "purchaseNoticeAESMBO": "ea20",
    "purchaseNoticeZKESMBO": "zk20",
}

# Законы, у которых вкладка документов адресуется парой «номер + noticeGuid»:
# guid выдаёт карточка, в реестровом номере его нет.
GUID_DOCS = frozenset({"223"})

SEARCH_LAW_PARAMS = {"44": "&fz44=on", "223": "&fz223=on"}
SLUG_PLACEHOLDER = "{slug}"

# Признаки «специальной» версии ЕИС: печатная форма и режимы для слабовидящих.
# Такие адреса открывают урезанную страницу, поэтому в ссылках их не оставляем.
SPECIAL_VERSION_MARKERS = ("printForm", "slabovid", "mode=accessible", "specialVersion")


def full_version(url: str) -> str | None:
    """Возвращает адрес полноценной версии ЕИС.

    Печатная форма и режим для слабовидящих отдают урезанную страницу, поэтому
    такой адрес заменяем поиском по номеру извещения — он всегда открывает
    обычную версию сайта.
    """
    if not url:
        return url
    if not any(marker in url for marker in SPECIAL_VERSION_MARKERS):
        return url
    match = re.search(r"[?&]regNumber=([^&#]+)", url)
    return eis_search_url(match.group(1)) if match else None


def _q(value: str) -> str:
    return quote(str(value).strip(), safe="")


def procedure_slug(law: str, doc_type: str | None) -> str | None:
    """Раздел ЕИС («ea20», «ea615») или None, если он не определён."""
    template = LAW_PATHS.get(law, {}).get("notice", "")
    if SLUG_PLACEHOLDER in template:
        return SECTION_BY_TYPE.get(doc_type or "")
    match = re.search(r"/notice/([A-Za-z0-9]+)/", template)
    return match.group(1) if match else None


def eis_search_url(number: str, law: str | None = None) -> str | None:
    """Поиск ЕИС по номеру в виде, который открывает страницу результатов.

    Голый `?searchString=` ЕИС не принимает и отвечает «Запрашиваемая страница
    не существует»: форме нужны режим морфологии, фильтр даты, сортировка и
    пагинация. Без них ссылка в карточке мертва.
    """
    if not number or not str(number).strip():
        return None
    fz = SEARCH_LAW_PARAMS.get(law or "", "")
    params = [
        f"searchString={_q(number)}",
        "morphology=on",
        "search-filter=Дата+размещения",
        "pageNumber=1",
        "sortDirection=false",
        "recordsPerPage=_10",
        "showLotsInfoHidden=false",
        "sortBy=UPDATE_DATE",
        "af=on",
        "ca=on",
        "pc=on",
        "pa=on",
    ]
    if fz:
        params.append(fz.lstrip("&"))
    return f"{EIS}/epz/order/extendedsearch/results.html?" + "&".join(params)


def _page(kind: str, law: str, number: str, doc_type: str | None) -> str | None:
    if not number or not str(number).strip():
        return None
    template = LAW_PATHS.get(law, {}).get(kind)
    if template is None:
        return eis_search_url(number, law) if kind == "notice" else None
    if SLUG_PLACEHOLDER in template:
        slug = SECTION_BY_TYPE.get(doc_type or "")
        if slug is None:
            # Раздела нет — не отдаём ни мёртвую страницу, ни поиск.
            return None
        template = template.replace(SLUG_PLACEHOLDER, slug)
    return full_version(f"{EIS}{template}?regNumber={_q(number)}")


def eis_notice_url(law: str, number: str, doc_type: str | None = None) -> str | None:
    return _page("notice", law, number, doc_type)


def eis_docs_url(law: str, number: str, doc_type: str | None = None,
                 notice_guid: str | None = None) -> str | None:
    """Адрес вкладки документов; для законов из GUID_DOCS нужен noticeGuid."""
    if law in GUID_DOCS:
        return eis_docs_url_guid(law, number, notice_guid, doc_type)
    return _page("docs", law, number, doc_type)


def eis_docs_url_guid(law: str, number: str, notice_guid: str | None,
                      doc_type: str | None = None) -> str | None:
    path = LAW_PATHS.get(law, {}).get("docs")
    if not path or not number or not str(number).strip():
        return None
    if not notice_guid or not str(notice_guid).strip():
        return None
    return (
        f"{EIS}{path}?purchaseNoticeNumber={_q(number)}"
        f"&noticeGuid={_q(str(notice_guid).strip())}"
    )


GUID_RE = re.compile(
    r"noticeGuid=(?P<guid>[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
)


def eis_docs_url_number(law: str, number: str) -> str | None:
    """Адрес вкладки документов без noticeGuid — если ЕИС принимает только номер."""
    path = LAW_PATHS.get(law, {}).get("docs")
    if not path or not number or not str(number).strip():
        return None
    return f"{EIS}{path}?purchaseNoticeNumber={_q(number)}"


def extract_notice_guid(html: str) -> str | None:
    """Достаёт noticeGuid из карточки 223-ФЗ: без него нет вкладки документов."""
    match = GUID_RE.search(html or "")
    return match.group("guid") if match else None


def extract_notice_guid_from_url(url: str | None) -> str | None:
    """noticeGuid из готового адреса вкладки документов."""
    if not url:
        return None
    match = GUID_RE.search(str(url))
    return match.group("guid") if match else None


# Варианты страницы документов: у ЕИС адрес зависит от версии интерфейса, и
# угадать её нельзя — поэтому пробуем по очереди, пока не откроется настоящая.
DOCS_CANDIDATES = {
    "44": [
        "/epz/order/notice/{slug}/view/documents.html",
        "/epz/order/notice/{slug}/documents.html",
    ],
    "615": [
        "/epz/order/notice/ea615/view/documents.html",
        "/epz/order/notice/ea615/documents.html",
    ],
    "223": [],
}


def eis_docs_candidates(law: str, number: str, doc_type: str | None = None,
                        notice_guid: str | None = None) -> list[str]:
    """Все известные адреса вкладки документов для этой закупки, по порядку."""
    if not number or not str(number).strip():
        return []
    if law in GUID_DOCS:
        urls: list[str] = []
        with_guid = eis_docs_url_guid(law, number, notice_guid, doc_type)
        if with_guid:
            urls.append(with_guid)
        without_guid = eis_docs_url_number(law, number)
        if without_guid and without_guid not in urls:
            urls.append(without_guid)
        return urls
    templates = DOCS_CANDIDATES.get(law, [])
    if not templates:
        return []
    slug = None
    if any(SLUG_PLACEHOLDER in template for template in templates):
        slug = SECTION_BY_TYPE.get(doc_type or "")
    urls: list[str] = []
    for template in templates:
        if SLUG_PLACEHOLDER in template and slug is None:
            continue
        path = template.replace(SLUG_PLACEHOLDER, slug or "")
        url = f"{EIS}{path}?regNumber={_q(number)}"
        if url not in urls:
            urls.append(url)
    return urls


def torgi_url(href: str | None = None, notice_number: str | None = None,
              lot_number: str | None = None) -> str | None:
    """Страница лота: готовый href из API, иначе сборка из номеров."""
    if href and str(href).strip():
        return str(href).strip()
    if notice_number and lot_number:
        return f"{TORGI}/new/public/lots/lot/{_q(notice_number)}_{_q(lot_number)}"
    return None


# Прямые адреса файлов закупки, когда номер вложения известен заранее.
# Для 223-ФЗ шаблона нет: там файлы берём только со страницы документов.
FILE_URL = {
    "44": EIS + "/44fz/filestore/public/1.0/download/priz/file.html?uid={uid}",
    "615": EIS + "/44fz/filestore/public/1.0/download/priz/file.html?uid={uid}",
}


def eis_file_url(law: str, attachment_id: str | int | None, name: str | None = None) -> str | None:
    """Ссылка на скачивание одного вложения извещения."""
    if attachment_id is None or not str(attachment_id).strip():
        return None
    template = FILE_URL.get(law)
    if template is None:
        return None
    return template.format(uid=_q(str(attachment_id)))


# Признаки ссылки на скачивание вложения в ЕИС: разные разделы отдают файлы
# разными путями, поэтому ловим по общим маркерам, а не по одному шаблону.
FILE_LINK_RE = re.compile(
    r'<a[^>]+href="(?P<href>https://zakupki\.gov\.ru/[^"]*'
    r'(?:filestore/[^"]*file\.html|/download[^"]*download\.html)[^"]*)"[^>]*>(?P<name>[^<]+)</a>',
    re.IGNORECASE,
)


def extract_files(html: str, law: str) -> list[dict[str, str]]:
    """Достаёт вложения из загруженной карточки: имя и прямой адрес скачивания."""
    found: list[dict[str, str]] = []
    seen: set[str] = set()
    for match in FILE_LINK_RE.finditer(html or ""):
        href = match.group("href").replace("http://", "https://")
        if href in seen:
            continue
        seen.add(href)
        name = re.sub(r"\s+", " ", match.group("name")).strip() or "Файл"
        found.append({"name": name, "url": href})
    return found
