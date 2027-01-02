from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any

from .ai import AIError, DeepSeekClient
from .config import BEIJING_TZ, AppConfig, load_config, now_beijing, to_iso
from .dedupe import cluster_articles
from .digest import auto_push_due, rank_analyses, select_push_digest
from .fallback import build_rule_analysis
from .fetchers import fetch_all
from .filters import filter_clusters, filter_public_items
from .generator import generate_site
from .storage import Database
from .utils import to_unix
from .wecom import push_digest

LOGGER = logging.getLogger("briefing.pipeline")


def _load_json_list(value: str | None) -> list[dict[str, Any]]:
    try:
        data = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _refreshed(analysis: dict[str, Any], cluster: dict[str, Any]) -> dict[str, Any]:
    updated = dict(analysis)
    updated["title"] = cluster.get("title") or updated.get("title", "")
    updated["source"] = cluster.get("source") or updated.get("source", "")
    updated["url"] = cluster.get("url") or updated.get("url", "")
    updated["published_at"] = cluster.get("published_at") or updated.get("published_at", "")
    return updated


def _source_health(previous_meta: dict[str, str], results: list[dict[str, Any]],
                   now_iso: str) -> list[dict[str, Any]]:
    previous = {str(item.get("id")): item for item in _load_json_list(previous_meta.get("sources_json"))}
    health: list[dict[str, Any]] = []
    for result in results:
        entry = dict(result)
        old = previous.get(str(entry.get("id")), {})
        entry["last_attempt_at"] = now_iso
        entry["last_success_at"] = old.get("last_success_at") or ""
        reached = entry.get("status") == "ok" or (
            entry.get("status") == "empty" and int(entry.get("fetched") or 0) > 0
        )
        if reached:
            entry["last_success_at"] = now_iso
        health.append(entry)
    return health


def _merge_usage(total: dict[str, Any], usage: dict[str, Any]) -> None:
    for key, value in (usage or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total[key] = int(total.get(key, 0)) + int(value)


def _scrub(text: str) -> str:
    return " ".join(str(text).split())[:400]


def _degraded_analysis(cluster: dict[str, Any], config: AppConfig) -> dict[str, Any]:
    degraded = build_rule_analysis(cluster, config)
    degraded["analysis_mode"] = "rule_failed"
    degraded["is_degraded"] = True
    return degraded


def run_pipeline(config: AppConfig | None = None, mode: str = "auto",
                 trigger: str = "manual", push_policy: str = "auto",
                 use_ai: bool = True, now: datetime | None = None,
                 logger: logging.Logger | None = None) -> dict[str, Any]:
    """Run one full briefing cycle. Never deletes the last good dashboard."""
    config = config or load_config()
    log = logger or LOGGER
    started_at = now or now_beijing()
    started_iso = to_iso(started_at)
    if mode not in ("auto", "full"):
        mode = "auto"
    if trigger not in ("schedule", "manual"):
        trigger = "manual"
    if push_policy not in ("auto", "always", "never"):
        push_policy = "auto"
    db = Database(config.paths.db_path)
    run_id = db.start_run(trigger, mode, started_iso)
    started_monotonic = time.monotonic()
    stats: dict[str, Any] = {
        "fetched_articles": 0,
        "filtered_fetched": 0,
        "filtered_clusters": 0,
        "legacy_reset": 0,
        "source_results": {},
        "source_success": 0,
        "source_failed": 0,
        "source_empty": 0,
        "clusters": 0,
        "rule_created": 0,
        "rule_refreshed": 0,
        "stale_events_removed": 0,
        "metadata_refreshed": 0,
        "ai_cached": 0,
        "ai_batches": 0,
        "ai_processed": 0,
        "ai_degraded": 0,
        "ai_usage": {},
        "push": {},
    }
    final_status = "ok"
    last_run_status = "ok"
    message = ""
    payload: dict[str, Any] = {}
    previous_meta = db.get_meta()

    try:
        previous_ai_count = sum(
            1 for item in db.get_public_analyses(limit=3000)
            if item.get("analysis_mode") == "ai"
        )
        stats["ai_cached"] = previous_ai_count

        # 1) Fetch. Every source is isolated inside fetch_all; the extra guard
        # keeps a programming/config error from destroying the previous site.
        try:
            items, source_results = fetch_all(config, started_at, log)
        except Exception as exc:  # noqa: BLE001
            log.exception("抓取阶段异常，继续使用历史数据")
            items, source_results = [], []
            stats["fetch_error"] = _scrub(f"{type(exc).__name__}: {exc}")

        for result in source_results:
            d = result.as_dict()
            stats["source_results"][d["id"]] = {
                "status": d["status"], "fetched": d["fetched"], "kept": d["kept"],
                "error": d.get("error") or "",
            }
        stats["source_success"] = sum(1 for r in source_results if r.status == "ok")
        reached_empty = sum(1 for r in source_results if r.status == "empty" and r.fetched > 0)
        stats["source_failed"] = sum(1 for r in source_results if r.status == "failed")
        stats["source_empty"] = sum(1 for r in source_results if r.status == "empty")
        stats["fetched_articles"] = len(items)

        # 2) Filter pure single-stock housekeeping before storage/AI. Config
        # changes are logged with the exact matched rule so the user can tune
        # false positives and false negatives from Actions logs.
        fetched_articles = [item.as_article() for item in items]
        kept_articles, removed_articles = filter_public_items(fetched_articles, config)
        stats["filtered_fetched"] = len(removed_articles)
        if kept_articles:
            db.upsert_articles(kept_articles)
        for entry in removed_articles[:50]:
            log.info("过滤个股琐事（采集阶段） %s：%s", entry["title"], entry["reason"])

        # 3) Re-cluster the retained 30-day corpus so cross-run, cross-source
        # duplicates get one stable event and an AI cache hit next time.
        now_ts = int(started_at.timestamp())
        retention_days = int(config.settings.get("retention_days", 30))
        db.prune(retention_days, now_ts)
        recent = db.get_recent_articles(days=retention_days, now_ts=now_ts, limit=3000)
        clusters = cluster_articles(recent, config, to_iso(started_at))
        all_cluster_count = len(clusters)
        clusters, removed_clusters = filter_clusters(clusters, config)
        stats["filtered_clusters"] = len(removed_clusters)
        stats["clusters_before_filter"] = all_cluster_count
        stats["filtered_examples"] = (removed_articles[:8] + removed_clusters[:8])[:16]
        for entry in removed_clusters[:50]:
            log.info("过滤个股琐事（聚类阶段） %s：%s", entry["title"], entry["reason"])
        db.upsert_events(clusters, started_iso)
        # Always reconcile: if every event in the window is filtered, the
        # events/analyses tables must become empty instead of showing stale rows.
        removed = db.remove_stale_events(
            [str(cluster["event_cluster_id"]) for cluster in clusters],
            allow_empty=True,
        )
        stats["stale_events_removed"] = removed["events"]
        stats["clusters"] = len(clusters)
        cluster_by_id = {str(cluster["event_cluster_id"]): cluster for cluster in clusters}

        # 4) Every event gets an immediate rule-based analysis. This keeps the
        # board complete when AI budget is exhausted or the API is down.
        analyses_by_id = {item["id"]: item for item in db.get_public_analyses(limit=3000)}
        for cluster_id, cluster in cluster_by_id.items():
            existing = analyses_by_id.get(cluster_id)
            if existing is None:
                db.save_analysis(cluster_id, build_rule_analysis(cluster, config), started_iso)
                stats["rule_created"] += 1
            elif int(existing.get("analysis_version") or 1) < 2:
                # Phase-2 contract (long informative core_fact + gradient
                # fields) is intentionally not mixed with v1 cached results.
                # Rebuild instantly from rules, then let the AI budget upgrade
                # the highest-ranked items; no old AI output is displayed with
                # missing fields.
                rebuilt = (
                    _degraded_analysis(cluster, config)
                    if existing.get("analysis_mode") == "rule_failed"
                    else build_rule_analysis(cluster, config)
                )
                db.save_analysis(cluster_id, rebuilt, started_iso)
                stats["legacy_reset"] += 1
            elif existing.get("analysis_mode") == "ai":
                updated = _refreshed(existing, cluster)
                if any(updated.get(key) != existing.get(key)
                       for key in ("title", "source", "url", "published_at")):
                    db.save_analysis(cluster_id, updated, existing.get("analyzed_at") or started_iso)
                    stats["metadata_refreshed"] += 1
            else:
                # Rule-based results are cheap local summaries, so refresh them
                # whenever the fallback logic/config changes. Keep rule_failed
                # marked so an expensive AI retry is not triggered every run.
                if existing.get("analysis_mode") == "rule_failed":
                    rebuilt = _degraded_analysis(cluster, config)
                else:
                    rebuilt = build_rule_analysis(cluster, config)
                content_fields = (
                    "title", "source", "url", "published_at", "core_fact", "importance",
                    "importance_level", "impact_level", "direction", "industries",
                    "sectors", "stocks", "logic", "strength", "sector_impact",
                    "stock_impact", "relevance", "driver_event", "confidence",
                    "risks", "analysis_mode", "is_degraded", "analysis_version",
                )
                if any(rebuilt.get(key) != existing.get(key) for key in content_fields):
                    db.save_analysis(cluster_id, rebuilt, started_iso)
                    stats["rule_refreshed"] += 1

        # 5) AI analysis for the highest-ranked rule-only events, budgeted.
        ai_settings = config.settings.get("ai", {})
        batch_size = max(1, int(ai_settings.get("batch_size", 4)))
        max_items = max(0, int(ai_settings.get("max_items_per_run", 40)))
        max_batches = max(0, int(ai_settings.get("max_batches_per_run", 10)))
        budget = min(max_items, batch_size * max_batches)
        candidates = [
            item for item in db.get_public_analyses(limit=3000)
            if item.get("analysis_mode") == "rule" and item.get("id") in cluster_by_id
        ]
        candidates = rank_analyses(candidates, config)
        # The front page's "today" section is ranked within the current Beijing
        # day. Give those events the AI budget first so the most visible cards
        # do not sit on rule-only summaries while older backlog items consume
        # the batch. Older candidates follow in their normal importance order.
        today_start = started_at.astimezone(BEIJING_TZ).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        today_ts = int(today_start.timestamp())
        today_candidates: list[dict[str, Any]] = []
        older_candidates: list[dict[str, Any]] = []
        for item in candidates:
            target = today_candidates if to_unix(item.get("published_at")) >= today_ts else older_candidates
            target.append(item)
        candidates = today_candidates + older_candidates
        stats["rule_pending_before_ai"] = len(candidates)
        stats["ai_budget"] = budget

        client = DeepSeekClient(config, log)
        ai_active = bool(use_ai and client.available())
        stats["ai_active"] = ai_active
        stats["ai_skipped_reason"] = (
            "" if ai_active else ("disabled" if not use_ai else "missing_api_key")
        )
        try:
            if ai_active:
                selected = candidates[:budget]
                for index in range(0, len(selected), batch_size):
                    batch = selected[index:index + batch_size]
                    batch_clusters = [cluster_by_id[item["id"]] for item in batch]
                    try:
                        outcome = client.analyze_batch(batch_clusters)
                    except AIError as exc:
                        stats["ai_degraded"] += len(batch)
                        message_text = _scrub(str(exc))
                        log.warning("AI 批次失败，%d 条降级为规则摘要：%s", len(batch), message_text)
                        for cluster in batch_clusters:
                            db.save_analysis(
                                cluster["event_cluster_id"],
                                _degraded_analysis(cluster, config),
                                to_iso(now_beijing()),
                            )
                        continue
                    stats["ai_batches"] += 1
                    _merge_usage(stats["ai_usage"], outcome.usage)
                    for cluster in batch_clusters:
                        cluster_id = str(cluster["event_cluster_id"])
                        analysis = outcome.analyses.get(cluster_id)
                        if analysis is not None:
                            db.save_analysis(cluster_id, analysis, to_iso(now_beijing()))
                            stats["ai_processed"] += 1
                        else:
                            reason = _scrub(outcome.item_errors.get(cluster_id, "AI 未返回该条"))
                            log.warning("AI 条目校验失败 %s，降级为规则摘要：%s", cluster_id, reason)
                            db.save_analysis(
                                cluster_id, _degraded_analysis(cluster, config),
                                to_iso(now_beijing()),
                            )
                            stats["ai_degraded"] += 1
        finally:
            client.close()

        final_analyses = db.get_public_analyses(limit=3000)
        stats["pending_rule_after_ai"] = sum(
            1 for item in final_analyses if item.get("analysis_mode") != "ai"
        )

        # 6) Meta and static site. Retry/push happen after the first build so a
        # push outage never blocks refreshing the public dashboard.
        now_iso = to_iso(now_beijing())
        health = _source_health(previous_meta, [r.as_dict() for r in source_results], now_iso)
        fetch_reached = stats["source_success"] + reached_empty
        meta_update: dict[str, Any] = {
            "last_fetch_at": started_iso,
            "last_attempt_at": started_iso,
            "sources_json": health,
            "ai_enabled": "true" if ai_active else "false",
            "total_articles": db.count_articles(),
            "total_events": db.count_events(),
        }
        if fetch_reached > 0:
            meta_update["last_success_at"] = now_iso
        db.set_meta(meta_update)
        previous_meta = {**previous_meta, **{k: (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in meta_update.items()}}

        if not source_results:
            last_run_status = "stale" if final_analyses else "failed"
            final_status = "partial" if final_analyses else "failed"
            message = "抓取阶段异常，已保留历史数据" if final_analyses else "抓取阶段异常，暂无历史数据"
        elif fetch_reached == 0:
            last_run_status = "stale" if final_analyses else "failed"
            final_status = "partial" if final_analyses else "failed"
            message = "全部信源抓取失败，已保留历史数据" if final_analyses else "全部信源抓取失败，暂无历史数据"
        elif stats["source_failed"] or stats["source_empty"] or stats["ai_degraded"]:
            final_status = "partial"
            last_run_status = "partial"
            message = (
                f"信源成功{stats['source_success']}、空{stats['source_empty']}、"
                f"失败{stats['source_failed']}；AI成功{stats['ai_processed']}、"
                f"降级{stats['ai_degraded']}"
            )
        else:
            final_status = "ok"
            last_run_status = "ok"
            message = f"抓取{stats['fetched_articles']}条，事件{stats['clusters']}个，AI{stats['ai_processed']}条"

        db.set_meta({"last_run_status": last_run_status})
        finished_now = now_beijing() if now is None else now
        payload = generate_site(config, db, now=finished_now, mode=mode)

        # 7) WeCom push according to policy. Auto = the daily summary at
        # 21:00 Beijing only; manual workflow runs can still opt into push.
        push_enabled = config.settings.get("push", {}).get("enabled", True)
        schedule_summary_due = trigger == "schedule" and auto_push_due(finished_now, config)
        should_push = push_enabled and (
            push_policy == "always" or (push_policy == "auto" and schedule_summary_due)
        )
        if should_push:
            digest = select_push_digest(payload["digests"], finished_now, trigger)
            push_result = push_digest(digest, config, logger=log)
            stats["push"] = push_result
            push_log = {"last_push_status": push_result.get("status", "")}
            if push_result.get("status") != "skipped":
                push_log["last_push_at"] = to_iso(now_beijing())
            db.set_meta(push_log)
            payload = generate_site(config, db, now=finished_now, mode=mode)
        else:
            if not push_enabled:
                reason = "配置已关闭企业微信推送"
            elif push_policy == "auto" and trigger == "schedule" and not schedule_summary_due:
                reason = "非每日总结推送时段（北京时间 21:00）"
            else:
                reason = "推送策略为不推送"
            stats["push"] = {"status": "skipped", "reason": reason}
            if not should_push and (push_policy != "never"):
                log.info("推送跳过（trigger=%s policy=%s）", trigger, push_policy)

    except Exception as exc:  # noqa: BLE001 - last line of defence
        log.exception("流水线执行失败")
        final_status = "failed"
        last_run_status = "failed"
        message = _scrub(f"{type(exc).__name__}: {exc}")
        stats["error"] = message
        try:
            db.set_meta({"last_run_status": "failed"})
            generate_site(config, db, now=now_beijing() if now is None else now, mode=mode)
        except Exception as exc2:  # noqa: BLE001
            log.exception("保留旧看板时重建失败")
            stats["site_error"] = _scrub(f"{type(exc2).__name__}: {exc2}")

    stats["last_run_status"] = last_run_status
    stats["duration_ms"] = int((time.monotonic() - started_monotonic) * 1000)
    try:
        db.finish_run(run_id, final_status, message, stats, to_iso(now_beijing()))
    except Exception:  # noqa: BLE001
        log.exception("写入运行记录失败")

    log.info("流水线结束 status=%s last_run_status=%s message=%s 耗时=%.1fs 统计=%s",
             final_status, last_run_status, message, stats["duration_ms"] / 1000,
             json.dumps({k: v for k, v in stats.items() if k != "source_results"},
                        ensure_ascii=False, default=str))
    result: dict[str, Any] = {
        "run_id": run_id,
        "status": final_status,
        "last_run_status": last_run_status,
        "message": message,
        "stats": stats,
        "generated_at": payload.get("meta", {}).get("generated_at", "") if payload else "",
    }
    return result
