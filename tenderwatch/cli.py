from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Sequence

from .export import write_dataset
from .checks import _client, check_tender, collect_files, report, save_files
from .filters import Query, TextQuery
from .models import LAWS, Tender
from .normalize import parse_datetime
from .providers import PROVIDERS, GosplanProvider
from .providers.base import ProviderError
from .service import sync as sync_query
from .storage import Store
from .tls import ENV_CA_BUNDLE

DEFAULT_DB = "tenders.db"


def make_provider(name: str, *, test: bool = False, ca_bundle: str | None = None, insecure: bool = False):
    cls = PROVIDERS[name]
    kwargs = {"ca_bundle": ca_bundle, "insecure": insecure or None}
    if cls is GosplanProvider:
        return cls(use_test=test, **kwargs)
    return cls(**kwargs)


def _add_filters(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--text", help='поиск: слова, "фраза в кавычках", -исключение')
    parser.add_argument("--law", action="append", choices=LAWS, help="44, 223, 615, torgi")
    parser.add_argument("--region", action="append", type=int, help="код региона, например 39")
    parser.add_argument("--okpd2", action="append", default=[], help="префикс ОКПД2, например 45.20")
    parser.add_argument("--customer", action="append", default=[], help="ИНН заказчика")
    parser.add_argument("--purchase-type", action="append", default=[], help="код способа закупки")
    parser.add_argument("--status", action="append", default=[], help="статус извещения или лота")
    parser.add_argument("--stage", action="append", default=[], help="этап закупки")
    parser.add_argument("--price-min", type=Decimal)
    parser.add_argument("--price-max", type=Decimal)
    parser.add_argument("--guarantee-max", type=Decimal)
    parser.add_argument("--published-after")
    parser.add_argument("--published-before")
    parser.add_argument("--end-after")
    parser.add_argument("--end-before")
    parser.add_argument("--has-price", action="store_true", default=None)
    parser.add_argument("--no-price", dest="has_price", action="store_false")


def query_from_args(args: argparse.Namespace) -> Query:
    def dt(value: str | None):
        if not value:
            return None
        parsed = parse_datetime(value)
        if parsed is None:
            raise SystemExit(f"не удалось разобрать дату: {value}")
        return parsed

    return Query(
        text=TextQuery.parse(getattr(args, "text", None)),
        laws=frozenset(getattr(args, "law", None) or ()),
        regions=frozenset(getattr(args, "region", None) or ()),
        okpd2=tuple(getattr(args, "okpd2", None) or ()),
        customers=frozenset(getattr(args, "customer", None) or ()),
        purchase_types=frozenset(getattr(args, "purchase_type", None) or ()),
        statuses=frozenset(getattr(args, "status", None) or ()),
        stages=frozenset(getattr(args, "stage", None) or ()),
        price_min=getattr(args, "price_min", None),
        price_max=getattr(args, "price_max", None),
        guarantee_max=getattr(args, "guarantee_max", None),
        published_after=dt(getattr(args, "published_after", None)),
        published_before=dt(getattr(args, "published_before", None)),
        end_after=dt(getattr(args, "end_after", None)),
        end_before=dt(getattr(args, "end_before", None)),
        has_price=getattr(args, "has_price", None),
    )


def _fmt_price(tender: Tender) -> str:
    if tender.price is None:
        return "—"
    return f"{tender.price:,.0f}".replace(",", " ")


def print_table(tenders: Sequence[Tender]) -> None:
    if not tenders:
        print("ничего не найдено")
        return
    for tender in tenders:
        published = tender.published_at.strftime("%d.%m.%Y") if tender.published_at else "—"
        end = tender.end_at.strftime("%d.%m.%Y") if tender.end_at else "—"
        print(f"[{tender.law}/{tender.source}] {tender.number}  {published} → {end}  {_fmt_price(tender)} ₽")
        print(f"  {tender.title.strip()[:160]}")
        extra = []
        if tender.region:
            extra.append(f"регион {tender.region}")
        if tender.okpd2:
            extra.append("ОКПД2 " + ",".join(tender.okpd2[:3]))
        if tender.customers:
            extra.append("ИНН " + ",".join(tender.customers[:2]))
        if tender.purchase_type:
            extra.append(f"способ {tender.purchase_type}")
        if extra:
            print("  " + " | ".join(extra))
        print()


def print_json(tenders: Sequence[Tender]) -> None:
    payload = []
    for tender in tenders:
        item = tender.to_row()
        item.pop("raw", None)
        item["sources"] = [tender.source]
        payload.append(item)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_sources(args: argparse.Namespace) -> int:
    for name, cls in PROVIDERS.items():
        laws = getattr(cls, "laws", None)
        print(f"{name}: {cls.description}")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    query = query_from_args(args)
    with Store(args.db) as store:
        providers = [
            make_provider(name, test=args.test, ca_bundle=args.ca_bundle, insecure=args.insecure)
            for name in args.provider
        ]
        stats = sync_query(store, providers, query, limit=args.limit, incremental=not args.full)
        print(json.dumps(stats.as_dict(), ensure_ascii=False, indent=2))
        print(f"в базе: {store.count()} извещений")
    return 0 if not stats.errors else 1


def cmd_search(args: argparse.Namespace) -> int:
    query = query_from_args(args)
    with Store(args.db) as store:
        if args.live:
            providers = [
                make_provider(name, test=args.test, ca_bundle=args.ca_bundle, insecure=args.insecure)
                for name in args.provider
            ]
            stats = sync_query(store, providers, query, limit=args.limit, incremental=not args.full)
            if stats.errors:
                print(json.dumps(stats.errors, ensure_ascii=False), file=sys.stderr)
        tenders = store.search(query, limit=args.limit, offset=args.offset)
    print_json(tenders) if args.json else print_table(tenders)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        tender = store.get(args.key)
    if tender is None:
        print(f"нет записи {args.key}", file=sys.stderr)
        return 1
    print(json.dumps(tender.to_row(), ensure_ascii=False, indent=2))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        print(json.dumps({"total": store.count(), "by_source": store.by_source()}, ensure_ascii=False, indent=2))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    with Store(args.db) as store:
        count = write_dataset(store, args.out, limit=args.limit)
    print(f"экспортировано {count} извещений в {args.out}")
    return 0


def cmd_files(args: argparse.Namespace) -> int:
    """Догружает списки файлов со страниц документов ЕИС."""
    with Store(args.db) as store:
        tenders = store.search(query_from_args(args), limit=args.limit, offset=0)
        mapping = collect_files(tenders, ca_bundle=args.ca_bundle, insecure=args.insecure)
        updated = save_files(store, mapping)
        with_files = sum(1 for found in mapping.values() if found.get("files"))
    print(json.dumps({"tenders": len(tenders), "docs_found": updated, "with_files": with_files},
                     ensure_ascii=False))
    return 0


def cmd_check_links(args: argparse.Namespace) -> int:
    """Проверяет доступность ссылок извещений, документов и файлов."""
    with Store(args.db) as store:
        tenders = store.search(query_from_args(args), limit=args.limit, offset=0)
        kwargs: dict = {"verify": not args.insecure}
        if args.ca_bundle:
            kwargs["verify"] = args.ca_bundle
        checks = []
        with _client(**kwargs) as client:
            for tender in tenders:
                checks.extend(check_tender(client, tender))
    result = report(checks)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["failed"] == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tenderwatch", description="Парсер и поиск по тендерам")
    parser.add_argument("--db", default=DEFAULT_DB, help=f"файл базы SQLite (по умолчанию {DEFAULT_DB})")
    parser.add_argument(
        "--ca-bundle",
        help="PEM с дополнительными корневыми сертификатами (НУЦ Минцифры); "
        f"можно задать через {ENV_CA_BUNDLE}, несколько путей — через {os.pathsep}",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="не проверять TLS-сертификат источника (только для отладки)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sources = sub.add_parser("sources", help="список источников")
    p_sources.set_defaults(func=cmd_sources)

    p_sync = sub.add_parser("sync", help="загрузить извещения из источников в базу")
    _add_filters(p_sync)
    p_sync.add_argument("--provider", action="append", choices=sorted(PROVIDERS), default=None)
    p_sync.add_argument("--limit", type=int, default=200)
    p_sync.add_argument("--test", action="store_true", help="тестовый сервер ГосПлан (без ключа)")
    p_sync.add_argument("--full", action="store_true", help="игнорировать курсор последней синхронизации")
    p_sync.set_defaults(func=cmd_sync)

    p_search = sub.add_parser("search", help="поиск по локальной базе")
    _add_filters(p_search)
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--offset", type=int, default=0)
    p_search.add_argument("--json", action="store_true")
    p_search.add_argument("--live", action="store_true", help="сначала догрузить из источников")
    p_search.add_argument("--provider", action="append", choices=sorted(PROVIDERS), default=None)
    p_search.add_argument("--test", action="store_true")
    p_search.add_argument("--full", action="store_true")
    p_search.set_defaults(func=cmd_search)

    p_show = sub.add_parser("show", help="показать извещение по ключу, например 44:0348300244026000188")
    p_show.add_argument("key")
    p_show.set_defaults(func=cmd_show)

    p_stats = sub.add_parser("stats", help="содержимое базы")
    p_stats.set_defaults(func=cmd_stats)

    p_export = sub.add_parser("export", help="выгрузить базу в JSON для интерфейса")
    p_export.add_argument("--out", default="data.json")
    p_export.add_argument("--limit", type=int, default=5000)
    p_export.set_defaults(func=cmd_export)

    p_files = sub.add_parser("files", help="собрать прямые ссылки на файлы закупок")
    _add_filters(p_files)
    p_files.add_argument("--limit", type=int, default=200)
    p_files.set_defaults(func=cmd_files)

    p_check = sub.add_parser("check-links", help="проверить доступность ссылок")
    _add_filters(p_check)
    p_check.add_argument("--limit", type=int, default=50)
    p_check.set_defaults(func=cmd_check_links)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "provider", None) is None and hasattr(args, "provider"):
        args.provider = sorted(PROVIDERS)
    try:
        return int(args.func(args))
    except ProviderError as exc:
        print(f"ошибка источника: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
