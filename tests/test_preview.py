from __future__ import annotations

import json

from app import cli
from app.config import now_beijing, to_iso
from app.fallback import build_rule_analysis
from app.storage import Database


def _seed(config):
    now = now_beijing()
    iso, ts = to_iso(now), int(now.timestamp())
    cluster = {
        "event_cluster_id": "evt-preview1", "title": "国务院常务会议研究部署扩大内需举措",
        "summary": "会议研究部署扩大内需、促进消费和稳定投资的相关举措。",
        "source": "上海证券报", "source_names": ["上海证券报"], "sources": [],
        "source_count": 1, "url": "https://example.com/preview/1", "published_at": iso,
        "published_ts": ts, "latest_ts": ts, "authority": 5, "source_category": "official",
        "article_ids": ["art-preview-1"],
    }
    db = Database(config.paths.db_path)
    db.upsert_events([cluster], iso)
    db.save_analysis(cluster["event_cluster_id"], build_rule_analysis(cluster, config), iso)


def _args(config, *extra):
    return [
        "preview-push", "--root", str(config.paths.root),
        "--data-dir", str(config.paths.data_dir), "--site-dir", str(config.paths.site_dir),
        "--dashboard-url", "https://example.github.io/news-Lanfanger/", *extra,
    ]


def test_preview_push_cli_generates_markdown_without_webhook(config, monkeypatch, tmp_path, capsys):
    _seed(config)
    monkeypatch.delenv("WECOM_WEBHOOK_URL", raising=False)
    output = tmp_path / "preview.md"
    assert cli.main(_args(config, "--mode", "daily", "--output", str(output))) == 0
    text = output.read_text(encoding="utf-8")
    assert "每日总结" in text
    assert "国务院常务会议" in text
    assert "https://example.github.io/news-Lanfanger/" in text
    assert "不构成投资建议" in text
    assert "完整看板链接" not in text
    capsys.readouterr()


def test_preview_push_cli_json_never_requires_or_exposes_webhook(config, monkeypatch, capsys):
    _seed(config)
    monkeypatch.delenv("WECOM_WEBHOOK_URL", raising=False)
    assert cli.main(_args(config, "--mode", "daily", "--format", "json")) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["digest_type"] == "daily"
    assert payload["label"] == "每日总结"
    assert payload["pages"] == len(payload["messages"]) >= 1
    assert payload["webhook_configured"] is False
    assert "http" in payload["messages"][0] and "example.github.io" in payload["messages"][0]
