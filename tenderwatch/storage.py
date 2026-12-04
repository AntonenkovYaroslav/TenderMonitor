from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from .filters import Query, TextQuery
from .models import TS_FORMAT, Tender
from .normalize import MSK

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenders (
    key            TEXT PRIMARY KEY,
    source         TEXT NOT NULL,
    sources        TEXT NOT NULL DEFAULT '[]',
    law            TEXT NOT NULL,
    number         TEXT NOT NULL,
    title          TEXT NOT NULL,
    url            TEXT,
    docs_url       TEXT,
    files          TEXT NOT NULL DEFAULT '[]',
    price          REAL,
    currency       TEXT NOT NULL DEFAULT 'RUB',
    region         INTEGER,
    okpd2          TEXT NOT NULL DEFAULT '[]',
    ktru           TEXT NOT NULL DEFAULT '[]',
    customers      TEXT NOT NULL DEFAULT '[]',
    purchase_type  TEXT,
    stage          TEXT,
    status         TEXT,
    published_at   TEXT,
    updated_at     TEXT,
    end_at         TEXT,
    guarantee      REAL,
    delivery_places TEXT NOT NULL DEFAULT '[]',
    content_hash   TEXT NOT NULL,
    raw            TEXT NOT NULL DEFAULT '{}',
    fetched_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tenders_published ON tenders(published_at);
CREATE INDEX IF NOT EXISTS idx_tenders_region ON tenders(region);
CREATE INDEX IF NOT EXISTS idx_tenders_law ON tenders(law);
CREATE INDEX IF NOT EXISTS idx_tenders_price ON tenders(price);

CREATE VIRTUAL TABLE IF NOT EXISTS tenders_fts USING fts5(
    title, number, customers,
    content='tenders', content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS tenders_ai AFTER INSERT ON tenders BEGIN
    INSERT INTO tenders_fts(rowid, title, number, customers)
    VALUES (new.rowid, new.title, new.number, new.customers);
END;
CREATE TRIGGER IF NOT EXISTS tenders_ad AFTER DELETE ON tenders BEGIN
    INSERT INTO tenders_fts(tenders_fts, rowid, title, number, customers)
    VALUES ('delete', old.rowid, old.title, old.number, old.customers);
END;
CREATE TRIGGER IF NOT EXISTS tenders_au AFTER UPDATE ON tenders BEGIN
    INSERT INTO tenders_fts(tenders_fts, rowid, title, number, customers)
    VALUES ('delete', old.rowid, old.title, old.number, old.customers);
    INSERT INTO tenders_fts(rowid, title, number, customers)
    VALUES (new.rowid, new.title, new.number, new.customers);
END;

CREATE TABLE IF NOT EXISTS sync_state (
    provider TEXT PRIMARY KEY,
    last_sync TEXT NOT NULL
);
"""

_TOKEN = re.compile(r"[^\w]+", re.UNICODE)
_COLUMNS = (
    "key, source, sources, law, number, title, url, docs_url, files, price, currency, region, okpd2, ktru, customers, "
    "purchase_type, stage, status, published_at, updated_at, end_at, guarantee, delivery_places, raw"
)


class Store:
    def __init__(self, path: str | Path = "tenders.db") -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """Доращивает схему старых баз: CREATE TABLE IF NOT EXISTS не добавляет колонки."""
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(tenders)")}
        if "docs_url" not in columns:
            self.conn.execute("ALTER TABLE tenders ADD COLUMN docs_url TEXT")
        if "files" not in columns:
            self.conn.execute("ALTER TABLE tenders ADD COLUMN files TEXT NOT NULL DEFAULT '[]'")

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def upsert(self, tender: Tender) -> str:
        """Вставляет или сливает запись. Возвращает inserted / merged / unchanged."""
        row = tender.to_row()
        existing = self.conn.execute(
            "SELECT sources, content_hash, url, docs_url, files, price, published_at FROM tenders WHERE key = ?",
            (tender.key,),
        ).fetchone()
        now = datetime.now(MSK).strftime(TS_FORMAT)
        if existing is None:
            values = (
                row["key"], row["source"], json.dumps([tender.source]), row["law"], row["number"],
                row["title"], row["url"], row["docs_url"], row["files"], row["price"], row["currency"], row["region"],
                row["okpd2"], row["ktru"], row["customers"], row["purchase_type"], row["stage"],
                row["status"], row["published_at"], row["updated_at"], row["end_at"], row["guarantee"],
                row["delivery_places"], row["raw"], row["content_hash"], now,
            )
            self.conn.execute(
                f"INSERT INTO tenders ({_COLUMNS}, content_hash, fetched_at) "
                f"VALUES ({','.join('?' * len(values))})",
                values,
            )
            return "inserted"

        sources = set(json.loads(existing["sources"]))
        new_sources = sources | {tender.source}
        enriched = (
            existing["content_hash"] != row["content_hash"]
            or len(new_sources) > len(sources)
            or (existing["url"] is None and row["url"] is not None)
            or (existing["docs_url"] is None and row["docs_url"] is not None)
            or (existing["price"] is None and row["price"] is not None)
            or (not json.loads(existing["files"]) and json.loads(row["files"]))
        )
        sources = new_sources
        # Ссылки выводятся из номера и версии шаблонов, поэтому свежая запись
        # главнее сохранённой: None тоже значение — значит раздела нет.
        merged_url = row["url"]
        merged_docs = row["docs_url"]
        merged_price = existing["price"] if existing["price"] is not None else row["price"]
        merged_published = existing["published_at"] or row["published_at"]
        merged_files = row["files"] if json.loads(row["files"]) else existing["files"]
        self.conn.execute(
            "UPDATE tenders SET sources = ?, url = ?, docs_url = ?, files = ?, price = ?, published_at = ?, "
            "updated_at = COALESCE(?, updated_at), end_at = COALESCE(end_at, ?), "
            "guarantee = COALESCE(guarantee, ?), raw = ?, content_hash = ?, fetched_at = ? "
            "WHERE key = ?",
            (
                json.dumps(sorted(sources)), merged_url, merged_docs, merged_files, merged_price, merged_published,
                row["updated_at"], row["end_at"], row["guarantee"], row["raw"], row["content_hash"],
                now, tender.key,
            ),
        )
        if enriched:
            return "merged"
        return "unchanged"

    def commit(self) -> None:
        self.conn.commit()

    def search(self, query: Query, *, limit: int = 50, offset: int = 0) -> list[Tender]:
        where: list[str] = []
        params: list[Any] = []
        joins = ""
        if not query.text.is_empty:
            match = _fts_query(query.text)
            if match:
                joins = "JOIN tenders_fts f ON f.rowid = t.rowid"
                where.append("tenders_fts MATCH ?")
                params.append(match)
        if query.laws:
            where.append(f"t.law IN ({','.join('?' * len(query.laws))})")
            params.extend(sorted(query.laws))
        if query.regions:
            where.append(f"t.region IN ({','.join('?' * len(query.regions))})")
            params.extend(sorted(query.regions))
        if query.purchase_types:
            where.append(f"t.purchase_type IN ({','.join('?' * len(query.purchase_types))})")
            params.extend(sorted(query.purchase_types))
        if query.customers:
            placeholders = ",".join("?" * len(query.customers))
            where.append(
                f"EXISTS (SELECT 1 FROM json_each(t.customers) c WHERE c.value IN ({placeholders}))"
            )
            params.extend(sorted(query.customers))
        if query.price_min is not None:
            where.append("t.price >= ?")
            params.append(float(query.price_min))
        if query.price_max is not None:
            where.append("t.price <= ?")
            params.append(float(query.price_max))
        if query.has_price is True:
            where.append("t.price IS NOT NULL")
        if query.has_price is False:
            where.append("t.price IS NULL")
        if query.published_after is not None:
            where.append("t.published_at >= ?")
            params.append(query.published_after.strftime(TS_FORMAT))
        if query.published_before is not None:
            where.append("t.published_at <= ?")
            params.append(query.published_before.strftime(TS_FORMAT))
        if query.end_after is not None:
            where.append("t.end_at >= ?")
            params.append(query.end_after.strftime(TS_FORMAT))
        if query.end_before is not None:
            where.append("t.end_at <= ?")
            params.append(query.end_before.strftime(TS_FORMAT))

        sql = f"SELECT {', '.join('t.' + c.strip() for c in _COLUMNS.split(','))} FROM tenders t {joins}"
        if where:
            sql += " WHERE " + " AND ".join(where)
        if query.text.is_empty:
            sql += " ORDER BY t.published_at DESC"
        else:
            sql += " ORDER BY f.rank"
        sql += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        rows = self.conn.execute(sql, params).fetchall()
        tenders = [row_to_tender(row) for row in rows]
        return [t for t in tenders if query.matches(t)]

    def get(self, key: str) -> Tender | None:
        row = self.conn.execute(
            f"SELECT {_COLUMNS} FROM tenders WHERE key = ?", (key,)
        ).fetchone()
        return row_to_tender(row) if row else None

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM tenders").fetchone()[0])

    def by_source(self) -> dict[str, int]:
        rows = self.conn.execute("SELECT source, COUNT(*) FROM tenders GROUP BY source").fetchall()
        return {row[0]: row[1] for row in rows}

    def last_sync(self, provider: str) -> datetime | None:
        row = self.conn.execute(
            "SELECT last_sync FROM sync_state WHERE provider = ?", (provider,)
        ).fetchone()
        return datetime.strptime(row[0], TS_FORMAT).replace(tzinfo=MSK) if row else None

    def mark_sync(self, provider: str, when: datetime) -> None:
        self.conn.execute(
            "INSERT INTO sync_state(provider, last_sync) VALUES(?, ?) "
            "ON CONFLICT(provider) DO UPDATE SET last_sync = excluded.last_sync",
            (provider, when.strftime(TS_FORMAT)),
        )


def _fts_query(text: TextQuery) -> str | None:
    """Строит FTS5-выражение: фразы, префиксы для слов и NOT для исключений."""
    def escape(value: str) -> str:
        return _TOKEN.sub(" ", value).strip()

    terms: list[str] = []
    for phrase in text.phrases:
        cleaned = escape(phrase)
        if cleaned:
            terms.append(f'"{cleaned}"')
    for word in text.words:
        cleaned = escape(word)
        if cleaned:
            terms.append(f'"{cleaned}"*')
    if not terms:
        return None
    query = " ".join(terms)
    for word in text.excluded:
        cleaned = escape(word)
        if cleaned:
            query = f"({query}) NOT \"{cleaned}\"*"
    return query


def row_to_tender(row: sqlite3.Row) -> Tender:
    def load(name: str) -> list[str]:
        return json.loads(row[name] or "[]")

    def ts(name: str) -> datetime | None:
        value = row[name]
        return datetime.strptime(value, TS_FORMAT).replace(tzinfo=MSK) if value else None

    return Tender(
        source=row["source"],
        law=row["law"],
        number=row["number"],
        title=row["title"],
        url=row["url"],
        docs_url=row["docs_url"],
        files=json.loads(row["files"] or "[]"),
        price=float(row["price"]) if row["price"] is not None else None,
        currency=row["currency"],
        region=row["region"],
        okpd2=load("okpd2"),
        ktru=load("ktru"),
        customers=load("customers"),
        purchase_type=row["purchase_type"],
        stage=row["stage"],
        status=row["status"],
        published_at=ts("published_at"),
        updated_at=ts("updated_at"),
        end_at=ts("end_at"),
        guarantee=float(row["guarantee"]) if row["guarantee"] is not None else None,
        delivery_places=load("delivery_places"),
        raw=json.loads(row["raw"] or "{}"),
    )


def iter_rows(store: Store) -> Iterator[sqlite3.Row]:
    yield from store.conn.execute(f"SELECT {_COLUMNS} FROM tenders")
