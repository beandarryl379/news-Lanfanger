from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .config import BEIJING_TZ, AppConfig, to_iso
from .utils import keyword_hits, to_unix


def analysis_score(item: dict[str, Any], config: AppConfig) -> float:
    ranking = config.settings.get("ranking", {})
    importance = int(item.get("importance") or 3)
    authority = int(item.get("authority") or 3)
    category = str(item.get("source_category") or "domestic")
    score = importance * float(ranking.get("importance_weight", 15))
    score += authority * float(ranking.get("authority_weight", 4))
    score += float((ranking.get("category_bonus") or {}).get(category, 0))
    text = f"{item.get('title', '')} {item.get('core_fact', '')}"
    if keyword_hits(text, config.keywords.get("policy_keywords", [])):
        score += float(ranking.get("policy_bonus", 8))
    if keyword_hits(text, config.keywords.get("breaking_keywords", [])):
        score += float(ranking.get("breaking_bonus", 6))
    score += float((ranking.get("strength_bonus") or {}).get(item.get("strength"), 0))
    score += min(int(item.get("source_count") or 1), 4) * 1.5
    return round(score, 2)


def rank_analyses(analyses: list[dict[str, Any]], config: AppConfig) -> list[dict[str, Any]]:
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for item in analyses:
        enriched = dict(item)
        enriched["score"] = analysis_score(item, config)
        ts = int(item.get("event_latest_ts") or to_unix(item.get("published_at")))
        scored.append((enriched["score"], ts, enriched))
    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [entry[2] for entry in scored]


def _at(now: datetime, days_offset: int, hour: int, minute: int = 0) -> datetime:
    target = (now + timedelta(days=days_offset)).astimezone(BEIJING_TZ)
    return target.replace(hour=hour, minute=minute, second=0, microsecond=0)


def digest_window(kind: str, now: datetime) -> tuple[datetime, datetime, str, bool]:
    now = now.astimezone(BEIJING_TZ)
    if kind == "full":
        end = now + timedelta(minutes=1)
        start = now - timedelta(days=30)
        return start, end, "全量精选", True
    if kind == "morning":
        start = _at(now, -1, 21)
        scheduled_end = _at(now, 0, 9)
        end = min(now, scheduled_end) if now < scheduled_end else scheduled_end
        return start, end, "早报", now >= scheduled_end
    if kind == "evening":
        start = _at(now, 0, 9)
        scheduled_end = _at(now, 0, 21)
        end = now if now < scheduled_end else scheduled_end
        return start, end, "晚报", now >= scheduled_end
    end = now + timedelta(minutes=1)
    start = now - timedelta(hours=24)
    return start, end, "最新摘要", True


def build_digest(analyses: list[dict[str, Any]], kind: str, now: datetime,
                 config: AppConfig) -> dict[str, Any]:
    now = now.astimezone(BEIJING_TZ)
    start, end, label, complete = digest_window(kind, now)
    start_ts, end_ts = int(start.timestamp()), int(end.timestamp())
    in_window = [
        item for item in analyses
        if start_ts <= to_unix(item.get("published_at")) < end_ts
    ]
    ranked = rank_analyses(in_window, config)
    top_n = int(config.settings.get("ranking", {}).get("digest_top_n", 15))
    selected = ranked[:top_n]
    group_map: dict[str, list[str]] = {}
    for item in selected:
        industries = item.get("industries") or []
        group_name = industries[0] if industries else "综合"
        group_map.setdefault(group_name, []).append(item["id"])
    order = list(config.industry_names) + ["综合"]
    groups = [
        {"name": name, "ids": group_map[name]}
        for name in order if name in group_map
    ]
    return {
        "type": kind,
        "label": label,
        "window_start": to_iso(start),
        "window_end": to_iso(end),
        "window_start_ts": start_ts,
        "window_end_ts": end_ts,
        "complete": complete,
        "generated_at": to_iso(now),
        "top_n": top_n,
        "window_count": len(in_window),
        "items": selected,
        "groups": groups,
    }


def build_digests(analyses: list[dict[str, Any]], now: datetime,
                  config: AppConfig) -> dict[str, dict[str, Any]]:
    return {
        "morning": build_digest(analyses, "morning", now, config),
        "evening": build_digest(analyses, "evening", now, config),
        "latest": build_digest(analyses, "latest", now, config),
    }


def select_push_digest(digests: dict[str, dict[str, Any]], now: datetime,
                       trigger: str = "schedule") -> dict[str, Any]:
    if trigger in ("schedule", "auto"):
        return digests["morning"] if now.astimezone(BEIJING_TZ).hour < 12 else digests["evening"]
    return digests["latest"]


def build_today_top(analyses: list[dict[str, Any]], now: datetime,
                    config: AppConfig) -> tuple[list[dict[str, Any]], bool]:
    now = now.astimezone(BEIJING_TZ)
    start_ts = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    today_items = [item for item in analyses if to_unix(item.get("published_at")) >= start_ts]
    top_n = int(config.settings.get("ranking", {}).get("today_top_n", 4))
    if today_items:
        return rank_analyses(today_items, config)[:top_n], False
    # A quiet day (or a date mismatch in a test environment) still deserves a useful page.
    return rank_analyses(analyses, config)[:top_n], True
