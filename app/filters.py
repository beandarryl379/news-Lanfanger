from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import Any

from .config import BEIJING_TZ, AppConfig, from_iso

LOGGER = logging.getLogger("briefing.filters")


def _compile(patterns: list[Any]) -> list[re.Pattern[str]]:
    compiled: list[re.Pattern[str]] = []
    for raw in patterns or []:
        try:
            compiled.append(re.compile(str(raw), re.IGNORECASE))
        except re.error:
            # A malformed user rule must not stop collection; log and skip it.
            LOGGER.warning("过滤规则正则无效，已跳过：%s", str(raw)[:120])
    return compiled


def classify_noise(item: dict[str, Any], config: AppConfig) -> dict[str, Any]:
    """Classify pure single-stock housekeeping news.

    Rules are intentionally two-stage: a trivial pattern (shareholder sale,
    buyback, pledge, private placement, restructuring, inquiry letter,
    litigation, executive change, etc.) must match, and no industry-level
    context pattern may match. Policy/macro news such as "股票回购增持再贷款"
    or "证监会减持新规" is kept because it matches `keep_patterns`.
    """
    rules = config.filter_rules or {}
    if not rules.get("enabled", True):
        return {"filtered": False, "reason": "", "matched": ""}
    trivial = _compile(list(rules.get("trivial_patterns", [])))
    keep = _compile(list(rules.get("keep_patterns", [])))
    title = str(item.get("title") or "")
    summary = str(item.get("summary") or "")
    full_text = f"{title} {summary}"
    match_text = ""
    matched_pattern = ""
    for pattern in trivial:
        if pattern.search(title):
            matched_pattern = pattern.pattern
            match_text = pattern.search(title).group(0) if pattern.search(title) else ""
            break
    if not matched_pattern:
        for pattern in trivial:
            found = pattern.search(summary)
            if found:
                matched_pattern = pattern.pattern
                match_text = found.group(0)
                break
    if not matched_pattern:
        return {"filtered": False, "reason": "", "matched": ""}
    for pattern in keep:
        if pattern.search(full_text):
            return {
                "filtered": False,
                "reason": "命中行业级重大影响保留规则",
                "matched": pattern.pattern,
            }
    reason = f"纯个股琐事：{match_text[:40]}"
    return {"filtered": True, "reason": reason, "matched": matched_pattern}


def filter_clusters(
    clusters: list[dict[str, Any]], config: AppConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    kept: list[dict[str, Any]] = []
    removed: list[dict[str, str]] = []
    for cluster in clusters:
        verdict = classify_noise(cluster, config)
        if verdict["filtered"]:
            removed.append({
                "id": str(cluster.get("event_cluster_id") or ""),
                "title": str(cluster.get("title") or "")[:100],
                "reason": str(verdict["reason"]),
            })
        else:
            kept.append(cluster)
    return kept, removed


def filter_public_items(
    items: list[dict[str, Any]], config: AppConfig,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Publication-time safety net for legacy rows already in SQLite."""
    kept: list[dict[str, Any]] = []
    removed: list[dict[str, str]] = []
    for item in items:
        verdict = classify_noise(item, config)
        if verdict["filtered"]:
            removed.append({
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or "")[:100],
                "reason": str(verdict["reason"]),
            })
        else:
            kept.append(item)
    return kept, removed


def _slot_key(dt: datetime) -> tuple[str, int]:
    """Return the display slot for an item, anchored at 08/12/18/21 Beijing."""
    dt = dt.astimezone(BEIJING_TZ)
    hour = dt.hour
    if hour < 8:
        boundary = 8
    elif hour < 12:
        boundary = 12
    elif hour < 18:
        boundary = 18
    else:
        boundary = 21
    return dt.date().isoformat(), boundary


def limit_ranked_analyses(
    ranked: list[dict[str, Any]], config: AppConfig,
) -> tuple[list[dict[str, Any]], int]:
    """Apply editorial volume caps to an already-ranked public list.

    The list is ranked high-to-low. Each Beijing calendar day keeps at most
    ``filter_rules.max_daily_news`` items and each 8/12/18/21 slot keeps at
    most ``filter_rules.max_slot_news``. This does not delete data from
    SQLite; it only prevents the public board and pushes from being flooded.
    """
    rules = config.filter_rules or {}
    try:
        max_daily = max(1, int(rules.get("max_daily_news", 40)))
    except (TypeError, ValueError):
        max_daily = 40
    try:
        max_slot = max(1, int(rules.get("max_slot_news", 10)))
    except (TypeError, ValueError):
        max_slot = 10
    daily: dict[str, int] = {}
    slots: dict[tuple[str, int], int] = {}
    kept: list[dict[str, Any]] = []
    dropped = 0
    for item in ranked:
        dt = from_iso(item.get("published_at"))
        if dt is None:
            kept.append(item)
            continue
        day_key = dt.astimezone(BEIJING_TZ).date().isoformat()
        slot_key = _slot_key(dt)
        if daily.get(day_key, 0) >= max_daily or slots.get(slot_key, 0) >= max_slot:
            dropped += 1
            continue
        daily[day_key] = daily.get(day_key, 0) + 1
        slots[slot_key] = slots.get(slot_key, 0) + 1
        kept.append(item)
    return kept, dropped
