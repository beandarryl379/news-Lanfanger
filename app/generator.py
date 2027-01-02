from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .config import BEIJING_TZ, AppConfig, from_iso, now_beijing, to_iso
from .digest import build_digest, build_digests, build_today_top, rank_analyses
from .fallback import DISCLAIMER, IMPACT_LABELS, STRENGTHS
from .filters import filter_public_items, limit_ranked_analyses
from .storage import Database
from .utils import atomic_write_json, atomic_write_text
from .wecom import build_push_messages

SCHEMA_VERSION = 2
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _public_error(raw: Any) -> str:
    """信源错误可能带请求地址或第三方 token，公开展示前做脱敏。"""
    text = str(raw or "")
    text = re.sub(r"https?://\S+", "[链接已隐藏]", text)
    text = re.sub(
        r"(?i)(token|key|secret|password|authorization|access_token)=([^\s&]+)",
        r"\1=[已隐藏]",
        text,
    )
    text = re.sub(r"\b[A-Za-z0-9_-]{32,}\b", "[已隐藏]", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:180] + ("…" if len(text) > 180 else "")


def _source_list(meta: dict[str, str]) -> list[dict[str, Any]]:
    try:
        sources = json.loads(meta.get("sources_json") or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(sources, list):
        return []
    allowed = {"id", "name", "category", "status", "fetched", "kept", "skipped_old",
               "skipped_global", "error", "duration_ms", "last_success_at", "last_attempt_at"}
    public: list[dict[str, Any]] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        item = {key: value for key, value in source.items() if key in allowed}
        if item.get("error"):
            item["error"] = _public_error(item["error"])
        public.append(item)
    return public


def _industry_index(analyses: list[dict[str, Any]], config: AppConfig) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for item in analyses:
        for industry in item.get("industries") or []:
            counts[industry] = counts.get(industry, 0) + 1
    order = list(config.industry_names)
    return [
        {"name": name, "count": counts[name]}
        for name in order if counts.get(name, 0) > 0
    ]


def _sector_index(analyses: list[dict[str, Any]], config: AppConfig) -> list[dict[str, Any]]:
    counts = Counter(
        str(sector) for item in analyses for sector in (item.get("sectors") or [])
    )
    result: list[dict[str, Any]] = []
    for tag in config.sector_tags:
        name = str(tag.get("name") or "")
        if not name:
            continue
        result.append({
            "name": name,
            "count": int(counts.get(name, 0)),
            "industry": str(tag.get("industry") or ""),
        })
    # Unknown sectors can come from old cached rows; keep them filterable.
    known = {entry["name"] for entry in result}
    for name, count in counts.most_common():
        if name not in known and name:
            result.append({"name": name, "count": int(count), "industry": ""})
    return result


def _stock_index(analyses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for item in analyses:
        for stock in item.get("stocks") or []:
            code = str(stock.get("code") or "")
            name = str(stock.get("name") or "")
            if not code or not name:
                continue
            entry = index.setdefault(code, {"name": name, "code": code, "count": 0})
            entry["count"] += 1
    return sorted(index.values(), key=lambda entry: (-entry["count"], entry["code"]))


def _direction_index(analyses: list[dict[str, Any]]) -> dict[str, int]:
    result = {"利好": 0, "利空": 0, "中性": 0, "混合": 0}
    for item in analyses:
        direction = item.get("direction")
        if direction in result:
            result[direction] += 1
    return result


def _published_date(item: dict[str, Any]) -> date | None:
    try:
        return from_iso(item.get("published_at") or "").astimezone(BEIJING_TZ).date()
    except (TypeError, ValueError, AttributeError):
        return None


def _build_calendar(analyses: list[dict[str, Any]], events: list[dict[str, Any]],
                    now: datetime, config: AppConfig) -> list[dict[str, Any]]:
    days = max(7, int(config.settings.get("display", {}).get("calendar_days", 15)))
    today = now.astimezone(BEIJING_TZ).date()
    by_day: dict[str, list[dict[str, Any]]] = {}
    for item in analyses:
        published = _published_date(item)
        if published is not None:
            by_day.setdefault(published.isoformat(), []).append(item)
    events_by_day: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        events_by_day.setdefault(str(event.get("date") or ""), []).append(event)
    level_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    result: list[dict[str, Any]] = []
    for offset in range(-(days - 1), 1):
        day = today + timedelta(days=offset)
        day_text = day.isoformat()
        items = by_day.get(day_text, [])
        top_level = ""
        if items:
            top_level = min(
                (str(item.get("importance_level") or "P3") for item in items),
                key=lambda value: level_rank.get(value, 9),
            )
        day_events = sorted(events_by_day.get(day_text, []), key=lambda e: str(e.get("time") or ""))
        result.append({
            "date": day_text,
            "weekday": WEEKDAYS[day.weekday()],
            "day": day.day,
            "is_today": offset == 0,
            "count": len(items),
            "has_data": bool(items),
            "top_level": top_level,
            "event_count": len(day_events),
            "events": day_events,
        })
    return result


def _table_rows(analyses: list[dict[str, Any]], now: datetime,
                config: AppConfig) -> list[dict[str, Any]]:
    today = now.astimezone(BEIJING_TZ).date()
    limit = int(config.settings.get("display", {}).get("table_limit", 40))
    today_items = [item for item in analyses if _published_date(item) == today]
    rows: list[dict[str, Any]] = []
    for item in rank_analyses(today_items, config):
        if item.get("direction") != "利好":
            continue
        stocks = item.get("stocks") or []
        sectors = item.get("sectors") or []
        industries = item.get("industries") or []
        target = (
            "、".join(str(stock.get("name") or "") for stock in stocks if stock.get("name"))
            or "、".join(str(sector) for sector in sectors[:2])
            or "、".join(str(industry) for industry in industries[:2])
            or str(item.get("title") or "")[:24]
        )
        rows.append({
            "id": str(item.get("id") or ""),
            "analysis_id": str(item.get("id") or ""),
            "target": target,
            "sectors": sectors,
            "impact_level": item.get("impact_level") or "P4",
            "impact_label": IMPACT_LABELS.get(str(item.get("impact_level") or "P4"), "一般"),
            "sector_impact": item.get("sector_impact") or "中",
            "stock_impact": item.get("stock_impact") or "弱",
            "driver_event": item.get("driver_event") or item.get("title") or "",
            "relevance": item.get("relevance") or "低",
            "stocks": stocks,
            "direction": item.get("direction") or "中性",
            "source": item.get("source") or "",
            "url": item.get("url") or "",
            "published_at": item.get("published_at") or "",
            "title": item.get("title") or "",
            "core_fact": item.get("core_fact") or "",
            "analysis_mode": item.get("analysis_mode") or "rule",
        })
        if len(rows) >= limit:
            break
    return rows


def build_public_data(config: AppConfig, analyses: list[dict[str, Any]],
                      meta: dict[str, str], now: datetime,
                      mode: str = "auto") -> dict[str, Any]:
    now = now.astimezone(BEIJING_TZ)
    clean, filtered_out = filter_public_items(analyses, config)
    if filtered_out:
        # The public JSON is also written by tests/fixtures; never let legacy
        # single-stock housekeeping leak through this publication safety net.
        analyses = clean
    ranked_all = rank_analyses(analyses, config)
    ranked, limited_out = limit_ranked_analyses(ranked_all, config)
    analyses = sorted(ranked, key=lambda item: str(item.get("published_at") or ""), reverse=True)
    digests = build_digests(analyses, now, config)
    if mode == "full":
        digests["full"] = build_digest(analyses, "full", now, config)
        digests["latest"] = digests["full"]
    today_top, today_fallback = build_today_top(analyses, now, config)
    featured = ranked[:8]
    updated_at = meta.get("last_success_at") or ""
    last_checked = meta.get("last_fetch_at") or meta.get("last_attempt_at") or ""
    ai_count = sum(1 for item in analyses if item.get("analysis_mode") == "ai")
    rule_count = len(analyses) - ai_count
    dashboard_url = (os.getenv("DASHBOARD_URL") or meta.get("dashboard_url") or "").strip()
    events = list(config.events)
    calendar = _build_calendar(analyses, events, now, config)
    preview_digest = digests["daily"]
    push_preview = {
        "digest_type": "daily",
        "label": preview_digest.get("label") or "每日总结",
        "window_start": preview_digest.get("window_start") or "",
        "window_end": preview_digest.get("window_end") or "",
        "generated_at": to_iso(now),
        "messages": build_push_messages(preview_digest, config, dashboard_url),
    }
    payload = {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "app_name": config.app_name(),
            "generated_at": to_iso(now),
            "timezone": "Asia/Shanghai",
            "today": now.date().isoformat(),
            "data_updated_at": updated_at,
            "last_checked_at": last_checked,
            "last_push_at": meta.get("last_push_at") or "",
            "last_push_status": meta.get("last_push_status") or "",
            "last_run_status": meta.get("last_run_status") or "",
            "total_articles": int(meta.get("total_articles") or 0),
            "total_events": int(meta.get("total_events") or 0),
            "total_analyses": len(analyses),
            "ai_count": ai_count,
            "rule_count": rule_count,
            "ai_enabled": meta.get("ai_enabled", "false") == "true",
            "retention_days": int(config.settings.get("retention_days", 30)),
            "calendar_days": int(config.settings.get("display", {}).get("calendar_days", 15)),
            "today_top_fallback": today_fallback,
            "dashboard_url": dashboard_url,
            "mode": mode,
            "filtered_out": len(filtered_out),
            "limited_out": int(limited_out),
        },
        "today_top": today_top,
        "featured": featured,
        "digests": digests,
        "push_preview": push_preview,
        "calendar": calendar,
        "events": events,
        "table_rows": _table_rows(analyses, now, config),
        "analyses": ranked,
        "industries": _industry_index(analyses, config),
        "sector_tags": _sector_index(analyses, config),
        "stocks": _stock_index(analyses),
        "directions": _direction_index(analyses),
        "sources": _source_list(meta),
        "disclaimer": DISCLAIMER,
    }
    return payload


def generate_site(config: AppConfig, db: Database, now: datetime | None = None,
                  mode: str = "auto") -> dict[str, Any]:
    now = now or now_beijing()
    analyses = db.get_public_analyses(limit=3000)
    meta = db.get_meta()
    payload = build_public_data(config, analyses, meta, now, mode=mode)
    site_dir = config.paths.site_dir
    site_dir.mkdir(parents=True, exist_ok=True)
    web_dir = config.paths.web_dir
    if web_dir.exists():
        for source in web_dir.iterdir():
            if source.is_file():
                shutil.copy2(source, site_dir / source.name)
            elif source.is_dir():
                shutil.copytree(source, site_dir / source.name, dirs_exist_ok=True)
    atomic_write_text(site_dir / ".nojekyll", "\n")
    atomic_write_json(site_dir / "data.json", payload)
    return payload
