from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterator

from .config import now_beijing, to_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_category TEXT NOT NULL,
    authority INTEGER NOT NULL DEFAULT 3,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    published_ts INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    external_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_articles_published_ts ON articles(published_ts);
CREATE INDEX IF NOT EXISTS idx_articles_source_id ON articles(source_id);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    source_names_json TEXT NOT NULL DEFAULT '[]',
    sources_json TEXT NOT NULL DEFAULT '[]',
    source_count INTEGER NOT NULL DEFAULT 1,
    url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    published_ts INTEGER NOT NULL,
    latest_ts INTEGER NOT NULL,
    authority INTEGER NOT NULL DEFAULT 3,
    source_category TEXT NOT NULL DEFAULT 'domestic',
    article_ids_json TEXT NOT NULL DEFAULT '[]',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_latest_ts ON events(latest_ts);

CREATE TABLE IF NOT EXISTS analyses (
    event_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    published_at TEXT NOT NULL,
    core_fact TEXT NOT NULL,
    importance INTEGER NOT NULL DEFAULT 3,
    direction TEXT NOT NULL DEFAULT '中性',
    industries_json TEXT NOT NULL DEFAULT '[]',
    sectors_json TEXT NOT NULL DEFAULT '[]',
    stocks_json TEXT NOT NULL DEFAULT '[]',
    logic TEXT NOT NULL DEFAULT '',
    strength TEXT NOT NULL DEFAULT '中',
    confidence TEXT NOT NULL DEFAULT '低',
    risks TEXT NOT NULL DEFAULT '',
    disclaimer TEXT NOT NULL,
    analysis_mode TEXT NOT NULL DEFAULT 'rule',
    is_degraded INTEGER NOT NULL DEFAULT 1,
    analyzed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analyses_published_at ON analyses(published_at);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    trigger TEXT NOT NULL DEFAULT 'manual',
    mode TEXT NOT NULL DEFAULT 'auto',
    status TEXT NOT NULL DEFAULT 'running',
    message TEXT NOT NULL DEFAULT '',
    stats_json TEXT NOT NULL DEFAULT '{}'
);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.path), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 30000")
            conn.execute("PRAGMA journal_mode = WAL")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def set_meta(self, values: dict[str, Any]) -> None:
        if not values:
            return
        with self.connect() as conn:
            for key, value in values.items():
                stored = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                conn.execute(
                    "INSERT INTO meta(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, stored),
                )

    def get_meta(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM meta").fetchall()
        return {row["key"]: row["value"] for row in rows}

    def start_run(self, trigger: str, mode: str, started_at: str | None = None) -> int:
        started_at = started_at or to_iso(now_beijing())
        with self.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO runs(started_at, trigger, mode, status) VALUES(?, ?, ?, 'running')",
                (started_at, trigger, mode),
            )
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, status: str, message: str, stats: dict[str, Any],
                   finished_at: str | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE runs SET finished_at = ?, status = ?, message = ?, stats_json = ? WHERE id = ?",
                (
                    finished_at or to_iso(now_beijing()), status, message[:1000],
                    json.dumps(stats, ensure_ascii=False, default=str), run_id,
                ),
            )

    def get_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["stats"] = json.loads(item.pop("stats_json", "{}") or "{}")
            except json.JSONDecodeError:
                item["stats"] = {}
            result.append(item)
        return result

    def upsert_articles(self, articles: list[dict[str, Any]]) -> int:
        if not articles:
            return 0
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO articles(
                    id, source_id, source_name, source_category, authority,
                    title, summary, url, published_at, published_ts, fetched_at, external_id
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_id = excluded.source_id,
                    source_name = excluded.source_name,
                    source_category = excluded.source_category,
                    authority = excluded.authority,
                    title = excluded.title,
                    summary = excluded.summary,
                    url = excluded.url,
                    published_at = excluded.published_at,
                    published_ts = excluded.published_ts,
                    fetched_at = excluded.fetched_at,
                    external_id = excluded.external_id
                """,
                [
                    (
                        article["id"], article["source_id"], article["source_name"],
                        article["source_category"], int(article.get("authority", 3)),
                        article["title"], article.get("summary", ""), article["url"],
                        article["published_at"], int(article["published_ts"]),
                        article["fetched_at"], article.get("external_id", ""),
                    )
                    for article in articles
                ],
            )
        return len(articles)

    def upsert_events(self, clusters: list[dict[str, Any]], seen_at: str) -> int:
        if not clusters:
            return 0
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO events(
                    id, title, summary, source, source_names_json, sources_json, source_count,
                    url, published_at, published_ts, latest_ts, authority, source_category,
                    article_ids_json, first_seen_at, last_seen_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title = excluded.title,
                    summary = excluded.summary,
                    source = excluded.source,
                    source_names_json = excluded.source_names_json,
                    sources_json = excluded.sources_json,
                    source_count = excluded.source_count,
                    url = excluded.url,
                    published_at = excluded.published_at,
                    published_ts = excluded.published_ts,
                    latest_ts = excluded.latest_ts,
                    authority = excluded.authority,
                    source_category = excluded.source_category,
                    article_ids_json = excluded.article_ids_json,
                    last_seen_at = excluded.last_seen_at
                """,
                [
                    (
                        cluster["event_cluster_id"], cluster["title"], cluster.get("summary", ""),
                        cluster.get("source", ""),
                        json.dumps(cluster.get("source_names", []), ensure_ascii=False),
                        json.dumps(cluster.get("sources", []), ensure_ascii=False),
                        int(cluster.get("source_count", 1)), cluster["url"],
                        cluster["published_at"], int(cluster["published_ts"]),
                        int(cluster["latest_ts"]), int(cluster.get("authority", 3)),
                        cluster.get("source_category", "domestic"),
                        json.dumps(cluster.get("article_ids", []), ensure_ascii=False),
                        seen_at, seen_at,
                    )
                    for cluster in clusters
                ],
            )
        return len(clusters)

    def remove_stale_events(self, valid_ids: list[str]) -> dict[str, int]:
        """Drop events/analyses no longer present in the current 30-day clustering."""
        if not valid_ids:
            return {"events": 0, "analyses": 0}
        with self.connect() as conn:
            conn.execute("CREATE TEMP TABLE keep_events(id TEXT PRIMARY KEY)")
            conn.executemany(
                "INSERT OR IGNORE INTO keep_events(id) VALUES(?)",
                [(str(event_id),) for event_id in valid_ids],
            )
            analyses = conn.execute(
                "DELETE FROM analyses WHERE event_id NOT IN (SELECT id FROM keep_events)"
            ).rowcount
            events = conn.execute(
                "DELETE FROM events WHERE id NOT IN (SELECT id FROM keep_events)"
            ).rowcount
        return {"events": int(events), "analyses": int(analyses)}

    def get_recent_articles(self, days: int = 30, now_ts: int | None = None,
                            limit: int = 2000) -> list[dict[str, Any]]:
        now = now_beijing()
        current_ts = int(now.timestamp()) if now_ts is None else int(now_ts)
        cutoff = current_ts - int(timedelta(days=days).total_seconds())
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM articles WHERE published_ts >= ? "
                "ORDER BY published_ts DESC LIMIT ?",
                (cutoff, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_analysis(self, event_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT a.*, e.latest_ts AS event_latest_ts, e.published_ts AS event_published_ts, "
                "e.authority AS event_authority, e.source_category AS event_category "
                "FROM analyses a LEFT JOIN events e ON e.id = a.event_id WHERE a.event_id = ?",
                (event_id,),
            ).fetchone()
        if row is None:
            return None
        return self._analysis_row(row)

    def _analysis_row(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            stocks = json.loads(row["stocks_json"] or "[]")
        except json.JSONDecodeError:
            stocks = []
        return {
            "id": row["event_id"],
            "event_cluster_id": row["event_id"],
            "title": row["title"],
            "source": row["source"],
            "url": row["url"],
            "published_at": row["published_at"],
            "core_fact": row["core_fact"],
            "importance": int(row["importance"]),
            "direction": row["direction"],
            "industries": _loads_list(row["industries_json"]),
            "sectors": _loads_list(row["sectors_json"]),
            "stocks": stocks if isinstance(stocks, list) else [],
            "logic": row["logic"],
            "strength": row["strength"],
            "confidence": row["confidence"],
            "risks": row["risks"],
            "disclaimer": row["disclaimer"],
            "analysis_mode": row["analysis_mode"],
            "is_degraded": bool(row["is_degraded"]),
            "analyzed_at": row["analyzed_at"],
            "event_latest_ts": int(row["event_latest_ts"]) if "event_latest_ts" in row.keys() and row["event_latest_ts"] is not None else None,
            "authority": int(row["event_authority"]) if "event_authority" in row.keys() and row["event_authority"] is not None else 3,
            "source_category": row["event_category"] if "event_category" in row.keys() and row["event_category"] else "domestic",
        }

    def save_analysis(self, event_id: str, analysis: dict[str, Any], analyzed_at: str | None = None) -> None:
        analyzed_at = analyzed_at or to_iso(now_beijing())
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO analyses(
                    event_id, title, source, url, published_at, core_fact, importance, direction,
                    industries_json, sectors_json, stocks_json, logic, strength, confidence, risks,
                    disclaimer, analysis_mode, is_degraded, analyzed_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    title = excluded.title,
                    source = excluded.source,
                    url = excluded.url,
                    published_at = excluded.published_at,
                    core_fact = excluded.core_fact,
                    importance = excluded.importance,
                    direction = excluded.direction,
                    industries_json = excluded.industries_json,
                    sectors_json = excluded.sectors_json,
                    stocks_json = excluded.stocks_json,
                    logic = excluded.logic,
                    strength = excluded.strength,
                    confidence = excluded.confidence,
                    risks = excluded.risks,
                    disclaimer = excluded.disclaimer,
                    analysis_mode = excluded.analysis_mode,
                    is_degraded = excluded.is_degraded,
                    analyzed_at = excluded.analyzed_at
                """,
                (
                    event_id, analysis.get("title", ""), analysis.get("source", ""),
                    analysis.get("url", ""), analysis.get("published_at", ""),
                    analysis.get("core_fact", ""), int(analysis.get("importance", 3)),
                    analysis.get("direction", "中性"),
                    json.dumps(analysis.get("industries", []), ensure_ascii=False),
                    json.dumps(analysis.get("sectors", []), ensure_ascii=False),
                    json.dumps(analysis.get("stocks", []), ensure_ascii=False),
                    analysis.get("logic", ""), analysis.get("strength", "中"),
                    analysis.get("confidence", "低"), analysis.get("risks", ""),
                    analysis.get("disclaimer", ""),
                    analysis.get("analysis_mode", "rule"),
                    1 if analysis.get("is_degraded") else 0,
                    analyzed_at,
                ),
            )

    def prune(self, retention_days: int = 30, now_ts: int | None = None) -> dict[str, int]:
        current_ts = int(now_beijing().timestamp()) if now_ts is None else int(now_ts)
        cutoff = current_ts - int(timedelta(days=retention_days).total_seconds())
        with self.connect() as conn:
            articles = conn.execute("DELETE FROM articles WHERE published_ts < ?", (cutoff,)).rowcount
            events = conn.execute("DELETE FROM events WHERE latest_ts < ?", (cutoff,)).rowcount
            analyses = conn.execute(
                "DELETE FROM analyses WHERE event_id NOT IN (SELECT id FROM events)"
            ).rowcount
            conn.execute("DELETE FROM runs WHERE started_at < ?", (
                to_iso(now_beijing() - timedelta(days=max(retention_days, 90))),
            ))
        return {"articles": articles, "events": events, "analyses": analyses}

    def get_public_analyses(self, limit: int = 500) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT a.event_id, a.title, a.source, a.url, a.published_at, a.core_fact,
                       a.importance, a.direction, a.industries_json, a.sectors_json,
                       a.stocks_json, a.logic, a.strength, a.confidence, a.risks,
                       a.disclaimer, a.analysis_mode, a.is_degraded, a.analyzed_at,
                       e.latest_ts AS event_latest_ts, e.source_names_json, e.sources_json,
                       e.article_ids_json, e.first_seen_at, e.last_seen_at,
                       e.authority AS event_authority, e.source_category AS event_category,
                       e.source_count
                FROM analyses a JOIN events e ON e.id = a.event_id
                ORDER BY a.published_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = self._analysis_row(row)
            try:
                item["source_names"] = json.loads(row["source_names_json"] or "[]")
            except json.JSONDecodeError:
                item["source_names"] = []
            try:
                item["sources"] = json.loads(row["sources_json"] or "[]")
            except json.JSONDecodeError:
                item["sources"] = []
            try:
                item["article_ids"] = json.loads(row["article_ids_json"] or "[]")
            except json.JSONDecodeError:
                item["article_ids"] = []
            item["source_count"] = len(item["source_names"]) or 1
            item["authority"] = int(row["event_authority"] or 3)
            item["source_category"] = row["event_category"] or "domestic"
            item["source_count"] = int(row["source_count"] or item["source_count"])
            item["event_latest_ts"] = int(row["event_latest_ts"])
            item["first_seen_at"] = row["first_seen_at"]
            item["last_seen_at"] = row["last_seen_at"]
            result.append(item)
        return result

    def count_articles(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])

    def count_events(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    def checkpoint(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _loads_list(value: str | None) -> list[Any]:
    try:
        data = json.loads(value or "[]")
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []
