from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import BEIJING_TZ, AppConfig, now_beijing, to_iso
from .digest import build_digest, build_digests, build_today_top, rank_analyses
from .fallback import DISCLAIMER
from .storage import Database
from .utils import atomic_write_json, atomic_write_text

SCHEMA_VERSION = 1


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
    # Only expose fields that are safe to publish.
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


def build_public_data(config: AppConfig, analyses: list[dict[str, Any]],
                      meta: dict[str, str], now: datetime,
                      mode: str = "auto") -> dict[str, Any]:
    now = now.astimezone(BEIJING_TZ)
    ranked = rank_analyses(analyses, config)
    digests = build_digests(analyses, now, config)
    if mode == "full":
        digests["latest"] = build_digest(analyses, "full", now, config)
    today_top, today_fallback = build_today_top(analyses, now, config)
    featured = ranked[:6]
    updated_at = meta.get("last_success_at") or ""
    last_checked = meta.get("last_fetch_at") or meta.get("last_attempt_at") or ""
    ai_count = sum(1 for item in analyses if item.get("analysis_mode") == "ai")
    rule_count = len(analyses) - ai_count
    dashboard_url = (os.getenv("DASHBOARD_URL") or meta.get("dashboard_url") or "").strip()
    payload = {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "app_name": config.app_name(),
            "generated_at": to_iso(now),
            "timezone": "Asia/Shanghai",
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
            "today_top_fallback": today_fallback,
            "dashboard_url": dashboard_url,
            "mode": mode,
        },
        "today_top": today_top,
        "featured": featured,
        "digests": digests,
        "analyses": ranked,
        "industries": _industry_index(analyses, config),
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
