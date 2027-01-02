from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from .config import BEIJING_TZ, AppConfig, to_iso
from .fallback import importance_number
from .utils import keyword_hits, to_unix

SLOT_HOURS = (8, 12, 18, 21)
DAILY_SUMMARY_HOUR = 21


def analysis_score(item: dict[str, Any], config: AppConfig) -> float:
    """Rank industry-level importance, not raw article volume.

    Policy/regulator/central-bank and global-leader events come first via
    authority/category/level bonuses; strong sector impact and high relevance
    increase the score. Breaking news gets a small bounded boost.
    """
    ranking = config.settings.get("ranking", {})
    level = str(item.get("importance_level") or "").upper()
    importance = importance_number(level) if level else int(item.get("importance") or 3)
    authority = int(item.get("authority") or 3)
    category = str(item.get("source_category") or "domestic")
    score = importance * float(ranking.get("importance_weight", 18))
    score += float((ranking.get("level_bonus") or {}).get(level, 0))
    score += authority * float(ranking.get("authority_weight", 3))
    score += float((ranking.get("category_bonus") or {}).get(category, 0))
    text = f"{item.get('title', '')} {item.get('core_fact', '')}"
    if keyword_hits(text, config.keywords.get("policy_keywords", [])):
        score += float(ranking.get("policy_bonus", 8))
    if keyword_hits(text, config.keywords.get("breaking_keywords", [])):
        score += float(ranking.get("breaking_bonus", 6))
    leaders = config.keywords.get("global_leader_keywords") or []
    if keyword_hits(text, leaders):
        score += float(ranking.get("global_leader_bonus", 5))
    strength = item.get("sector_impact") or item.get("strength") or "中"
    score += float((ranking.get("strength_bonus") or {}).get(strength, 0))
    relevance = item.get("relevance") or ""
    score += float((ranking.get("relevance_bonus") or {}).get(relevance, 0))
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


def _slot_bounds(now: datetime) -> tuple[int, datetime, datetime]:
    """Return the latest due Beijing slot and its [previous slot, this slot) window."""
    current = now.astimezone(BEIJING_TZ)
    day = current.date()
    due = [hour for hour in SLOT_HOURS if current >= datetime.combine(day, time(hour), tzinfo=BEIJING_TZ)]
    if due:
        hour = due[-1]
        end = datetime.combine(day, time(hour), tzinfo=BEIJING_TZ)
        if hour == SLOT_HOURS[0]:
            start = datetime.combine(day - timedelta(days=1), time(SLOT_HOURS[-1]), tzinfo=BEIJING_TZ)
        else:
            start = datetime.combine(day, time(SLOT_HOURS[SLOT_HOURS.index(hour) - 1]), tzinfo=BEIJING_TZ)
    else:
        hour = SLOT_HOURS[-1]
        end = datetime.combine(day - timedelta(days=1), time(hour), tzinfo=BEIJING_TZ)
        start = datetime.combine(day - timedelta(days=2), time(SLOT_HOURS[-2]), tzinfo=BEIJING_TZ)
    return hour, start, end


def digest_window(kind: str, now: datetime) -> tuple[datetime, datetime, str, bool]:
    now = now.astimezone(BEIJING_TZ)
    if kind == "full":
        end = now + timedelta(minutes=1)
        start = now - timedelta(days=30)
        return start, end, "全量精选", True
    if kind == "daily":
        # 每日总结按北京时间自然日汇总：定时任务在 21:00 推送时覆盖前一日
        # 21:00 至当日 21:00 的 24 小时；手动预览则取最近 24 小时。
        current = now
        boundary = current.replace(hour=DAILY_SUMMARY_HOUR, minute=0, second=0, microsecond=0)
        if current >= boundary:
            end = boundary
        else:
            end = current + timedelta(minutes=1)
        start = end - timedelta(hours=24)
        return start, end, "每日总结", True
    if kind == "slot":
        hour, start, end = _slot_bounds(now)
        return start, end, f"{hour:02d}:00 时段摘要", True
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
    top_n = int(config.settings.get("ranking", {}).get("digest_top_n", 8))
    selected = ranked[:top_n]
    group_map: dict[str, list[str]] = {}
    for item in selected:
        sectors = item.get("sectors") or []
        industries = item.get("industries") or []
        group_name = str(sectors[0]) if sectors else (str(industries[0]) if industries else "综合")
        group_map.setdefault(group_name, []).append(item["id"])
    groups = [{"name": name, "ids": ids} for name, ids in group_map.items()]
    if kind == "slot":
        hour, _start, _end = _slot_bounds(now)
        digest_type = f"slot_{hour:02d}"
    elif kind == "daily":
        digest_type = "daily"
    else:
        digest_type = kind
    return {
        "type": digest_type,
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
    # slot/latest are kept for compatibility with existing public JSON and
    # tests; "daily" is the 21:00 WeCom summary and frontend preview payload.
    return {
        "slot": build_digest(analyses, "slot", now, config),
        "daily": build_digest(analyses, "daily", now, config),
        "latest": build_digest(analyses, "latest", now, config),
    }


def select_push_digest(digests: dict[str, dict[str, Any]], now: datetime,
                       trigger: str = "schedule") -> dict[str, Any]:
    if trigger in ("schedule", "auto"):
        if "daily" in digests:
            return digests["daily"]
        if "slot" in digests:
            return digests["slot"]
        # Compatibility for older tests/fixtures that only provide latest.
        return digests.get("latest") or next(iter(digests.values()))
    return digests["latest"] if "latest" in digests else next(iter(digests.values()))


def auto_push_due(now: datetime, config: AppConfig) -> bool:
    """Whether an automatic scheduled run should send the daily summary.

    Automatic pushes happen once per day at the configured Beijing hour
    (21:00 by default). Missed 21:00 runs may catch up before the next 08:00
    slot; manual runs use push_policy instead of this helper.
    """
    try:
        target_hour = int(config.settings.get("push", {}).get("daily_summary_hour", DAILY_SUMMARY_HOUR))
    except (TypeError, ValueError):
        target_hour = DAILY_SUMMARY_HOUR
    if target_hour not in SLOT_HOURS:
        target_hour = DAILY_SUMMARY_HOUR
    hour, _start, _end = _slot_bounds(now)
    return hour == target_hour


def build_today_top(analyses: list[dict[str, Any]], now: datetime,
                    config: AppConfig) -> tuple[list[dict[str, Any]], bool]:
    now = now.astimezone(BEIJING_TZ)
    start_ts = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    end_ts = int((now + timedelta(minutes=1)).timestamp())
    today_items = [
        item for item in analyses
        if start_ts <= to_unix(item.get("published_at")) < end_ts
    ]
    top_n = int(
        config.settings.get("display", {}).get("today_top_n")
        or config.settings.get("ranking", {}).get("today_top_n", 6)
    )
    if today_items:
        return rank_analyses(today_items, config)[:top_n], False
    # Do not silently mix yesterday's news into "today"; the calendar is the
    # place to review previous days, and the empty state is explicit.
    return [], True
