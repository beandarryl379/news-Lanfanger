from __future__ import annotations

import json
from datetime import timedelta

from app import pipeline as pipeline_module
from app.ai import BatchOutcome
from app.config import BEIJING_TZ, now_beijing, to_iso
from app.fallback import build_rule_analysis
from app.fetchers import FetchedItem, SourceResult
from app.pipeline import run_pipeline
from app.storage import Database


def fixed_now():
    return now_beijing().replace(year=2027, month=1, day=1, hour=10, minute=0, second=0, microsecond=0)


def make_fetched_item(now):
    return FetchedItem(
        source_id="cls_red",
        source_name="财联社重点电报",
        source_category="domestic",
        authority=5,
        title="国务院常务会议研究部署扩大内需有关举措",
        summary="会议研究部署扩大内需、促进消费和稳定投资的相关举措。",
        url="https://example.com/news/1001",
        published_at=to_iso(now),
        published_ts=int(now.timestamp()),
        fetched_at=to_iso(now),
        external_id="1001",
    )


def make_fetch_result(item):
    return SourceResult(
        source_id=item.source_id, name=item.source_name, category=item.source_category,
        status="ok", fetched=1, kept=1, items=[item],
    )


def make_fake_client(outcome_factory):
    state = {"calls": 0, "available": True}

    class FakeClient:
        def __init__(self, config, logger=None):
            self.config = config

        def available(self):
            return state["available"]

        def analyze_batch(self, clusters):
            state["calls"] += 1
            return outcome_factory(clusters)

        def close(self):
            pass

    return FakeClient, state


def test_pipeline_ai_success_is_cached_across_runs(config, monkeypatch, tmp_path):
    now = fixed_now()
    item = make_fetched_item(now)
    monkeypatch.setattr(pipeline_module, "fetch_all", lambda cfg, at, log: ([item], [make_fetch_result(item)]))

    def valid_outcome(clusters):
        analyses = {}
        for cluster in clusters:
            analysis = build_rule_analysis(cluster, config)
            analysis["analysis_mode"] = "ai"
            analysis["is_degraded"] = False
            analyses[cluster["event_cluster_id"]] = analysis
        return BatchOutcome(analyses=analyses, usage={"prompt_tokens": 100, "completion_tokens": 20})

    fake_client, state = make_fake_client(valid_outcome)
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)

    first = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now)
    assert first["status"] == "ok"
    assert first["stats"]["ai_processed"] == 1
    assert state["calls"] == 1

    db = Database(config.paths.db_path)
    stored = db.get_public_analyses(limit=10)
    assert len(stored) == 1
    assert stored[0]["analysis_mode"] == "ai"
    assert stored[0]["is_degraded"] is False
    assert stored[0]["stocks"] == []

    second = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now + timedelta(hours=1))
    assert second["stats"]["ai_processed"] == 0
    assert state["calls"] == 1
    assert second["status"] == "ok"
    payload = json.loads((config.paths.site_dir / "data.json").read_text(encoding="utf-8"))
    assert len(payload["analyses"]) == 1
    assert payload["analyses"][0]["disclaimer"]


def test_invalid_ai_item_degrades_once_and_is_not_billed_again(config, monkeypatch):
    now = fixed_now()
    item = make_fetched_item(now)
    monkeypatch.setattr(pipeline_module, "fetch_all", lambda cfg, at, log: ([item], [make_fetch_result(item)]))

    def bad_outcome(clusters):
        return BatchOutcome(item_errors={
            cluster["event_cluster_id"]: "logic 需为 2-3 句" for cluster in clusters
        })

    fake_client, state = make_fake_client(bad_outcome)
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)

    first = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now)
    assert first["status"] == "partial"
    assert first["stats"]["ai_degraded"] == 1
    assert state["calls"] == 1
    db = Database(config.paths.db_path)
    stored = db.get_public_analyses(limit=10)
    assert stored[0]["analysis_mode"] == "rule_failed"
    assert stored[0]["is_degraded"] is True
    assert stored[0]["core_fact"]
    assert stored[0]["disclaimer"]

    second = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now + timedelta(hours=1))
    assert second["stats"]["ai_processed"] == 0
    assert state["calls"] == 1
    assert Database(config.paths.db_path).get_public_analyses(limit=10)[0]["analysis_mode"] == "rule_failed"


def test_ai_budget_prioritizes_today_before_older_higher_score_items(config, monkeypatch):
    now = fixed_now()
    today = make_fetched_item(now)
    today.title = "海外市场小幅波动"
    today.summary = "海外市场表现平稳。"
    today.url = "https://example.com/news/2002"
    today.external_id = "2002"
    today.source_id = "marketwatch"
    today.source_name = "MarketWatch"
    today.source_category = "global"
    today.authority = 2
    older = make_fetched_item(now - timedelta(days=2))
    older.title = "国务院研究部署扩大内需重点工作"
    older.summary = "国务院研究部署扩大内需、促进消费和稳定投资的政策。"
    older.url = "https://example.com/news/1001"
    older.external_id = "1001"
    monkeypatch.setattr(
        pipeline_module, "fetch_all",
        lambda cfg, at, log: ([today, older], [make_fetch_result(today), make_fetch_result(older)]),
    )
    config.settings["ai"]["max_items_per_run"] = 1
    config.settings["ai"]["batch_size"] = 1
    config.settings["ai"]["max_batches_per_run"] = 1
    seen = []

    def valid_outcome(clusters):
        seen.extend(cluster["title"] for cluster in clusters)
        analyses = {}
        for cluster in clusters:
            analysis = build_rule_analysis(cluster, config)
            analysis["analysis_mode"] = "ai"
            analysis["is_degraded"] = False
            analyses[cluster["event_cluster_id"]] = analysis
        return BatchOutcome(analyses=analyses, usage={"prompt_tokens": 100, "completion_tokens": 20})

    fake_client, _ = make_fake_client(valid_outcome)
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)
    result = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now)
    assert result["stats"]["ai_processed"] == 1
    assert seen == ["海外市场小幅波动"]
    modes = {item["title"]: item["analysis_mode"] for item in Database(config.paths.db_path).get_public_analyses(limit=10)}
    assert modes == {"海外市场小幅波动": "ai", "国务院研究部署扩大内需重点工作": "rule"}


def test_fetch_exception_keeps_last_dashboard(config, monkeypatch):
    now = fixed_now()
    item = make_fetched_item(now)
    monkeypatch.setattr(pipeline_module, "fetch_all", lambda cfg, at, log: ([item], [make_fetch_result(item)]))
    fake_client, state = make_fake_client(lambda clusters: BatchOutcome(item_errors={
        cluster["event_cluster_id"]: "skip" for cluster in clusters
    }))
    state["available"] = False
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)
    seed = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now)
    assert seed["status"] == "ok"
    before = json.loads((config.paths.site_dir / "data.json").read_text(encoding="utf-8"))
    assert len(before["analyses"]) == 1

    def explode(cfg, at, log):
        raise RuntimeError("simulated network outage")

    monkeypatch.setattr(pipeline_module, "fetch_all", explode)
    second = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now + timedelta(hours=1))
    assert second["status"] == "partial"
    assert second["last_run_status"] == "stale"
    assert "保留历史数据" in second["message"]
    after = json.loads((config.paths.site_dir / "data.json").read_text(encoding="utf-8"))
    assert len(after["analyses"]) == 1
    assert (config.paths.site_dir / "index.html").exists()
    assert "fetch_error" in second["stats"]


def test_rule_analysis_is_refreshed_when_fallback_logic_changes(config, monkeypatch):
    now = fixed_now()
    item = make_fetched_item(now)
    item.title = "中国证监会严肃查处晶华微财务造假案件"
    item.summary = "中国证监会对杭州晶华微电子股份有限公司（简称晶华微）作出处罚。"
    monkeypatch.setattr(pipeline_module, "fetch_all", lambda cfg, at, log: ([item], [make_fetch_result(item)]))
    fake_client, state = make_fake_client(lambda clusters: BatchOutcome())
    state["available"] = False
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)

    first = run_pipeline(config=config, mode="auto", trigger="manual", push_policy="never", now=now)
    assert first["status"] == "ok"
    db = Database(config.paths.db_path)
    stored = db.get_public_analyses(limit=10)[0]
    assert stored["analysis_mode"] == "rule"
    assert stored["stocks"] == []

    # Simulate an old cached rule result containing the historical false match.
    old = dict(stored)
    old["stocks"] = [{
        "name": "华微电子", "code": "600360",
        "reason": "旧版规则误关联", "confidence": "低",
    }]
    db.save_analysis(stored["id"], old, stored["analyzed_at"])

    second = run_pipeline(
        config=config, mode="auto", trigger="manual", push_policy="never",
        now=now + timedelta(hours=1),
    )
    assert second["status"] == "ok"
    assert second["stats"]["rule_refreshed"] == 1
    refreshed = Database(config.paths.db_path).get_public_analyses(limit=10)[0]
    assert refreshed["stocks"] == []


def test_stale_events_are_removed_after_reclustering(config):
    now = fixed_now()
    iso = to_iso(now)
    ts = int(now.timestamp())
    db = Database(config.paths.db_path)

    def event(event_id, title):
        return {
            "event_cluster_id": event_id, "title": title, "summary": title,
            "source": "测试源", "source_names": ["测试源"], "sources": [],
            "source_count": 1, "url": f"https://example.com/{event_id}",
            "published_at": iso, "published_ts": ts, "latest_ts": ts,
            "authority": 4, "source_category": "domestic", "article_ids": [event_id],
        }

    first = event("evt-keep", "保留的事件")
    second = event("evt-old", "被合并的旧事件")
    db.upsert_events([first, second], iso)
    for entry in (first, second):
        analysis = build_rule_analysis(entry, config)
        db.save_analysis(entry["event_cluster_id"], analysis, iso)
    assert db.count_events() == 2
    removed = db.remove_stale_events(["evt-keep"])
    assert removed == {"events": 1, "analyses": 1}
    assert db.count_events() == 1
    assert [item["id"] for item in db.get_public_analyses(limit=10)] == ["evt-keep"]


def test_scheduled_runs_auto_push_daily_summary_only_at_21(config, monkeypatch):
    now = fixed_now().replace(hour=18, minute=5)
    item = make_fetched_item(now)
    monkeypatch.setattr(pipeline_module, "fetch_all", lambda cfg, at, log: ([item], [make_fetch_result(item)]))
    fake_client, state = make_fake_client(lambda clusters: BatchOutcome())
    state["available"] = False
    monkeypatch.setattr(pipeline_module, "DeepSeekClient", fake_client)
    pushed = []

    def fake_push(digest, cfg, logger=None):
        pushed.append((digest["label"], digest["type"]))
        return {"status": "sent", "pages": 1, "sent": 1, "errors": []}

    monkeypatch.setattr(pipeline_module, "push_digest", fake_push)

    off_slot = run_pipeline(
        config=config, mode="auto", trigger="schedule", push_policy="auto", now=now,
    )
    assert off_slot["stats"]["push"]["status"] == "skipped"
    assert pushed == []

    summary = run_pipeline(
        config=config, mode="auto", trigger="schedule", push_policy="auto",
        now=now.replace(hour=21, minute=5),
    )
    assert summary["stats"]["push"]["status"] == "sent"
    assert pushed[-1] == ("每日总结", "daily")

    manual = run_pipeline(
        config=config, mode="auto", trigger="manual", push_policy="always",
        now=(now + timedelta(days=1)).replace(hour=10, minute=5),
    )
    assert manual["stats"]["push"]["status"] == "sent"
    assert pushed[-1] == ("最新摘要", "latest")
