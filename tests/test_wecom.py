from __future__ import annotations

import logging

from app import wecom
from app.wecom import build_push_messages, push_digest, send_markdown


def make_digest(count=15):
    long_fact = (
        "多部门联合发布支持产业高质量发展的政策措施并明确后续落实安排，"
        "重点覆盖技术攻关与场景应用，对相关产业链形成中期利好预期。"
    )
    return {
        "label": "12:00 时段摘要",
        "window_start": "2026-12-31T21:00:00+08:00",
        "window_end": "2027-01-01T09:00:00+08:00",
        "items": [
            {
                "id": f"evt-{i}",
                "title": f"资讯标题{i}",
                "core_fact": long_fact,
                "direction": "利好" if i % 2 else "混合",
                "industries": ["半导体", "新能源"],
                "sectors": ["CPO", "AI算力"],
                "importance_level": "P0" if i == 1 else "P2",
                "impact_level": "P0" if i == 1 else "P3",
                "sector_impact": "极强" if i == 1 else "中",
                "relevance": "极高" if i == 1 else "中",
                "importance": 5 if i == 1 else 3,
            }
            for i in range(1, count + 1)
        ],
    }


def test_markdown_messages_include_required_sections_and_fit_wecom_limit(config):
    messages = build_push_messages(make_digest(), config, "https://example.github.io/briefing/")
    assert 1 <= len(messages) <= 2
    for message in messages:
        assert len(message.encode("utf-8")) <= 3800
        assert "A股财经情报看板" in message or config.app_name() in message
        assert "12:00 时段摘要" in message
        assert "方向：" in message and "**利好**" in message
        assert "资讯标题" in message
        assert "板块影响" in message and "相关性" in message
        assert "https://example.github.io/briefing/" in message
        assert "不构成投资建议" in message
        assert "第 " in message and " 页" in message
    combined = "\n".join(messages)
    assert "多部门联合发布支持产业高质量发展的政策措施" in combined
    assert "CPO" in combined and "AI算力" in combined
    assert "P0" in combined and "P2" in combined
    assert "极其重要" in combined and "重要" in combined


def test_truncation_never_splits_utf8_or_exceeds_limit(config):
    config.settings["push"]["max_bytes"] = 1600
    config.settings["push"]["max_pages"] = 1
    messages = build_push_messages(make_digest(count=40), config, "https://example.github.io/briefing/")
    assert len(messages) == 1
    content = messages[0]
    assert len(content.encode("utf-8")) <= 1600
    assert "不构成投资建议" in content


def test_long_utf8_truncation_respects_byte_budget():
    text = "中文财经资讯" * 100
    result = wecom._truncate_utf8(text, 40)
    assert len(result.encode("utf-8")) <= 40
    assert result.endswith("…")


def test_push_digest_success_and_failure_logging(config, monkeypatch, caplog):
    monkeypatch.setenv("WECOM_WEBHOOK_URL", "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-secret")
    monkeypatch.setenv("DASHBOARD_URL", "https://example.github.io/briefing/")
    sent_messages = []

    def fake_ok(url, content, timeout):
        sent_messages.append((url, content, timeout))
        return True, "ok"

    monkeypatch.setattr(wecom, "send_markdown", fake_ok)
    result = push_digest(make_digest(count=3), config, logger=logging.getLogger("test.wecom"))
    assert result["status"] == "sent"
    assert result["sent"] == result["pages"] >= 1
    assert result["errors"] == []
    assert "https://example.github.io/briefing/" in sent_messages[0][1]

    calls = []

    def fake_flaky(url, content, timeout):
        calls.append(content)
        if len(calls) == 1:
            return False, "企业微信 HTTP 500"
        return True, "ok"

    monkeypatch.setattr(wecom, "send_markdown", fake_flaky)
    caplog.set_level(logging.WARNING, logger="briefing.wecom")
    config.settings["push"]["max_bytes"] = 1600
    flaky = push_digest(make_digest(count=40), config, logger=logging.getLogger("briefing.wecom"))
    assert flaky["pages"] == 2
    assert flaky["status"] == "partial"
    assert "企业微信 HTTP 500" in flaky["errors"][0]
    assert "企业微信推送失败" in caplog.text
    assert "test-secret" not in caplog.text


def test_push_skips_without_webhook_and_logs(config, monkeypatch, caplog):
    monkeypatch.delenv("WECOM_WEBHOOK_URL", raising=False)
    caplog.set_level(logging.INFO, logger="briefing.wecom")
    result = push_digest(make_digest(count=2), config, logger=logging.getLogger("briefing.wecom"))
    assert result["status"] == "skipped"
    assert result["sent"] == 0
    assert "未配置 WECOM_WEBHOOK_URL" in caplog.text


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.last_json = None

    def post(self, url, json=None, timeout=None):
        self.last_json = json
        return self.response


def test_send_markdown_maps_wecom_errcode_and_never_leaks_webhook():
    session = FakeSession(FakeResponse(200, {"errcode": 0, "errmsg": "ok"}))
    ok, text = send_markdown(
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=secret-key",
        "### 标题", session=session,
    )
    assert ok is True and text == "ok"
    assert session.last_json["msgtype"] == "markdown"
    assert session.last_json["markdown"]["content"] == "### 标题"

    bad = FakeSession(FakeResponse(200, {"errcode": 93000, "errmsg": "invalid webhook url"}))
    ok, text = send_markdown("https://example.invalid/secret-key", "x", session=bad)
    assert ok is False
    assert "errcode=93000" in text

    http_error = FakeSession(FakeResponse(502, {}))
    ok, text = send_markdown("https://example.invalid/secret-key", "x", session=http_error)
    assert ok is False
    assert text == "企业微信 HTTP 502"
    assert "secret-key" not in text
