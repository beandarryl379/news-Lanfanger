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
    assert payload["analyses"][0]["disclaimer"] == "本内容由AI基于公开信息生成，仅供信息参考，不构成投资建议。"
    assert payload["disclaimer"]
    assert payload["industries"]
    assert payload["meta"]["ai_count"] == 0
    assert payload["meta"]["rule_count"] == 1
    # No push or AI secret fields may enter the public payload.
    assert "api_key" not in serialized.lower()
    assert "webhook" not in serialized.lower()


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
