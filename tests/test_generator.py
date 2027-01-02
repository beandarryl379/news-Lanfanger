from __future__ import annotations

import json

from app.config import to_iso, now_beijing
from app.fallback import build_rule_analysis
from app.generator import build_public_data, generate_site
from app.storage import Database


def seed_event_and_analysis(config, now):
    iso = to_iso(now)
    ts = int(now.timestamp())
    cluster = {
        "event_cluster_id": "evt-public1", "title": "央行开展公开市场操作",
        "summary": "央行开展公开市场操作，维护银行体系流动性合理充裕。",
        "source": "中国人民银行", "source_names": ["中国人民银行"], "sources": [],
        "source_count": 1, "url": "https://example.com/pbc/1", "published_at": iso,
        "published_ts": ts, "latest_ts": ts, "authority": 5, "source_category": "official",
        "article_ids": ["art-1"],
    }
    db = Database(config.paths.db_path)
    db.upsert_events([cluster], iso)
    analysis = build_rule_analysis(cluster, config)
    db.save_analysis(cluster["event_cluster_id"], analysis, iso)
    return cluster, analysis, db


def test_public_payload_sanitizes_source_errors_and_hides_secrets(config, monkeypatch):
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    now = now_beijing()
    cluster, analysis, db = seed_event_and_analysis(config, now)
    secret = "SECRET_TOKEN_SHOULD_NOT_APPEAR_abcdefghijklmnopqrstuvwxyz"
    meta = {
        "sources_json": json.dumps([{
            "id": "src", "name": "测试源", "category": "domestic", "status": "failed",
            "fetched": 0, "kept": 0, "error": f"HTTP 403 https://user:pass@example.com/a?token={secret} token={secret}",
            "secret": "internal-only", "last_attempt_at": to_iso(now),
        }], ensure_ascii=False),
        "last_success_at": to_iso(now),
        "last_fetch_at": to_iso(now),
        "last_run_status": "partial",
    }
    payload = build_public_data(config, [analysis], meta, now, mode="auto")
    serialized = json.dumps(payload, ensure_ascii=False)
    assert secret not in serialized
    assert "user:pass" not in serialized
    assert "internal-only" not in serialized
    assert payload["sources"][0]["id"] == "src"
    assert payload["sources"][0]["status"] == "failed"
    assert payload["meta"]["data_updated_at"] == to_iso(now)
    assert payload["meta"]["last_checked_at"] == to_iso(now)
    assert payload["analyses"][0]["id"] == cluster["event_cluster_id"]
    assert payload["analyses"][0]["disclaimer"] == "本内容由公开信息聚合生成，部分解读由AI辅助完成，仅供信息参考，不构成投资建议。"
    assert payload["disclaimer"]
    assert payload["industries"]
    assert payload["meta"]["ai_count"] == 0
    assert payload["meta"]["rule_count"] == 1
    # No push or AI secret fields may enter the public payload.
    assert "api_key" not in serialized.lower()
    assert "webhook" not in serialized.lower()
    assert len(payload["calendar"]) == int(config.settings.get("display", {}).get("calendar_days", 15))
    today = next(day for day in payload["calendar"] if day["is_today"])
    assert today["count"] >= 1 and today["has_data"] is True
    assert all("events" in day for day in payload["calendar"])
    assert "sector_tags" in payload and "table_rows" in payload
    assert payload["push_preview"]["digest_type"] == "daily"
    assert payload["push_preview"]["label"] == "每日总结"
    assert payload["push_preview"]["messages"]
    assert "不构成投资建议" in "\n".join(payload["push_preview"]["messages"])


def test_generate_site_writes_static_files_and_json(config):
    now = now_beijing()
    _cluster, _analysis, db = seed_event_and_analysis(config, now)
    payload = generate_site(config, db, now=now, mode="full")
    assert (config.paths.site_dir / "index.html").exists()
    assert (config.paths.site_dir / "app.js").exists()
    assert (config.paths.site_dir / "styles.css").exists()
    assert (config.paths.site_dir / ".nojekyll").exists()
    on_disk = json.loads((config.paths.site_dir / "data.json").read_text(encoding="utf-8"))
    assert on_disk["meta"]["app_name"] == config.app_name()
    assert len(on_disk["analyses"]) == 1
    assert payload["digests"]["latest"]["type"] == "full"
    assert payload["today_top"]
    assert payload["schema_version"] == 2
    # 只有“利好”条目进入当日利好表格；中性条目不应被强行放进表格。
    assert payload["table_rows"] == []


def test_public_payload_builds_calendar_events_and_bullish_table(config, monkeypatch):
    monkeypatch.delenv("DASHBOARD_URL", raising=False)
    now = now_beijing()
    cluster, analysis, db = seed_event_and_analysis(config, now)
    bullish = {
        **analysis,
        "direction": "利好",
        "core_fact": "测试用利好核心事实：政策落地将降低产业链成本并带动需求，实际节奏仍待观察。",
        "importance_level": "P1",
        "impact_level": "P1",
        "sector_impact": "强",
        "stock_impact": "弱",
        "relevance": "高",
        "driver_event": "测试驱动事件",
        "sectors": ["CPO", "AI算力"],
        "stocks": [],
    }
    db.save_analysis(cluster["event_cluster_id"], bullish, to_iso(now))
    config.events[:] = [{
        "id": "evt-fed-test", "date": now.date().isoformat(), "time": "03:00",
        "title": "美联储议息结果公布", "importance": "extreme",
        "impact": "影响全球风险偏好。", "source": "",
    }]
    meta = {"last_success_at": to_iso(now), "last_fetch_at": to_iso(now)}
    payload = build_public_data(config, [bullish], meta, now, mode="auto")
    today = next(day for day in payload["calendar"] if day["is_today"])
    assert today["count"] == 1 and today["has_data"] is True
    assert today["event_count"] == 1
    assert today["events"][0]["title"] == "美联储议息结果公布"
    assert any(day["date"] < now.date().isoformat() and not day["has_data"]
               for day in payload["calendar"])
    assert payload["table_rows"]
    row = payload["table_rows"][0]
    for key in (
        "target", "sectors", "impact_level", "impact_label", "sector_impact",
        "driver_event", "relevance", "stocks", "direction", "source", "url", "published_at",
    ):
        assert key in row
    assert row["direction"] == "利好"
    assert row["target"] == "CPO、AI算力"
    assert row["impact_level"] == "P1"
    assert row["sector_impact"] == "强"
    assert row["stocks"] == []
