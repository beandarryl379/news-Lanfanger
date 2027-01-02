from __future__ import annotations

import json

import pytest

from app.ai import AIError, BatchOutcome, DeepSeekClient, ValidationError, validate_ai_item
from app.fallback import DISCLAIMER


def make_cluster():
    return {
        "event_cluster_id": "evt-test0001",
        "title": "宁德时代发布新一代动力电池产品",
        "summary": "宁德时代宣布推出新一代动力电池，并计划扩大产能。",
        "source": "财联社重点电报",
        "source_category": "domestic",
        "authority": 5,
        "url": "https://example.com/news/1",
        "published_at": "2027-01-01T10:00:00+08:00",
    }


def make_raw(config, **overrides):
    stock = next(item for item in config.stocks if item["name"] == "宁德时代")
    raw = {
        "id": "evt-test0001",
        "core_fact": (
            "宁德时代发布新一代动力电池并计划扩大产能，技术迭代有望带动动力电池产业链需求，"
            "对公司及产业链形成偏利好预期，实际影响仍取决于扩产进度。"
        ),
        "importance_level": "P1",
        "impact_level": "P1",
        "direction": "利好",
        "industries": ["新能源"],
        "sectors": ["新能源", "锂电"],
        "stocks": [{
            "name": "宁德时代",
            "code": stock["code"],
            "reason": "公司为公告主体，新产品与扩产计划直接相关",
            "confidence": "高",
        }],
        "logic": "宁德时代发布新产品，说明公司技术迭代仍在推进。若扩产落地，动力电池产业链需求有望提升。",
        "sector_impact": "强",
        "stock_impact": "强",
        "relevance": "高",
        "driver_event": "新一代动力电池发布及扩产计划",
        "confidence": "中",
        "risks": "扩产进度和下游需求存在不确定性。",
    }
    raw.update(overrides)
    return raw


def test_validate_outputs_all_required_fields_and_verifies_stock(config):
    cluster = make_cluster()
    raw = make_raw(config)
    raw["stocks"].append({
        "name": "贵州茅台", "code": "000000", "reason": "新闻没有提到该公司", "confidence": "低",
    })
    item = validate_ai_item(raw, cluster, config)
    required = {
        "id", "title", "source", "url", "published_at", "event_cluster_id",
        "core_fact", "importance", "importance_level", "impact_level", "direction",
        "industries", "sectors", "stocks", "logic", "sector_impact", "stock_impact",
        "relevance", "driver_event", "confidence", "risks", "disclaimer",
    }
    assert required.issubset(item.keys())
    assert item["source"] == cluster["source"]
    assert item["url"] == cluster["url"]
    assert item["published_at"] == cluster["published_at"]
    assert item["disclaimer"] == DISCLAIMER
    assert item["analysis_mode"] == "ai"
    assert item["analysis_version"] == 2
    assert item["importance_level"] == "P1"
    assert item["impact_level"] == "P1"
    assert "新能源" in item["sectors"]
    assert all(sector in config.sector_names for sector in item["sectors"])
    # Code comes from the local verified map, not from model output.
    assert len(item["stocks"]) == 1
    assert item["stocks"][0]["name"] == "宁德时代"
    assert item["stocks"][0]["code"] == next(
        stock["code"] for stock in config.stocks if stock["name"] == "宁德时代"
    )


def test_validate_rejects_bad_logic_and_bad_core_fact(config):
    cluster = make_cluster()
    raw = make_raw(config, logic="只有一句话。")
    with pytest.raises(ValidationError, match="2-3"):
        validate_ai_item(raw, cluster, config)
    with pytest.raises(ValidationError, match="core_fact"):
        validate_ai_item(make_raw(config, core_fact="核" * 160), cluster, config)
    with pytest.raises(ValidationError, match="core_fact"):
        validate_ai_item(make_raw(config, core_fact="仅发布公告"), cluster, config)
    with pytest.raises(ValidationError, match="复述标题"):
        repeated = "中国人民银行决定下调金融机构存款准备金率0.5个百分点并释放长期流动性支持实体经济"
        validate_ai_item(
            make_raw(config, core_fact=repeated),
            {**cluster, "title": repeated},
            config,
        )
    with pytest.raises(ValidationError, match="id"):
        validate_ai_item(make_raw(config, id="other"), cluster, config)
    with pytest.raises(ValidationError, match="importance_level"):
        validate_ai_item(make_raw(config, importance_level="P9"), cluster, config)
    with pytest.raises(ValidationError, match="relevance"):
        validate_ai_item(
            make_raw(config, relevance="很高", sectors=["不存在的板块"]),
            cluster,
            config,
        )


def test_validate_does_not_attach_unmentioned_company(config):
    cluster = make_cluster()
    cluster["title"] = "某地方出台消费补贴政策"
    cluster["summary"] = "政策覆盖家电和汽车消费。"
    raw = make_raw(config, stocks=[{
        "name": "美的集团", "code": "000333", "reason": "家电龙头", "confidence": "高",
    }])
    item = validate_ai_item(raw, cluster, config)
    assert item["stocks"] == []
    assert item["stock_impact"] == "弱"


@pytest.mark.parametrize(
    ("title", "summary", "name"),
    [
        (
            "中国证监会严肃查处晶华微财务造假案件",
            "中国证监会对杭州晶华微电子股份有限公司（简称晶华微）作出处罚。",
            "华微电子",
        ),
        (
            "国家外汇管理局公布2026年9月末中国银行业对外金融资产负债数据",
            "国家外汇管理局公布中国银行业对外金融资产负债数据。",
            "中国银行",
        ),
        (
            "超341亿元 三个关键词看2026年中国电影市场",
            "2026年中国电影市场票房达到341亿元。",
            "中国电影",
        ),
    ],
)
def test_validate_rejects_substring_or_ambiguous_stock_mentions(config, title, summary, name):
    cluster = make_cluster()
    cluster["title"] = title
    cluster["summary"] = summary
    raw = make_raw(config, stocks=[{
        "name": name, "code": "", "reason": "模型尝试关联该公司", "confidence": "低",
    }])
    item = validate_ai_item(raw, cluster, config)
    assert item["stocks"] == []


def test_validate_accepts_company_with_explicit_stock_code_in_body(config):
    cluster = make_cluster()
    cluster["title"] = "某公司发布公告"
    cluster["summary"] = "山鹰国际(600567.SH)公告称，公司收到上交所终止上市事先告知书。"
    raw = make_raw(config, stocks=[{
        "name": "山鹰国际", "code": "600567", "reason": "公告主体且事件直接影响公司", "confidence": "高",
    }])
    item = validate_ai_item(raw, cluster, config)
    assert item["stocks"] == [{
        "name": "山鹰国际",
        "code": "600567",
        "reason": "公告主体且事件直接影响公司",
        "confidence": "高",
    }]


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.requests.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        pass


def test_client_batches_parses_json_and_sends_allowed_industries(config, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    raw = make_raw(config)
    payload = {
        "choices": [{"message": {"content": json.dumps({"items": [raw]}, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    }
    session = FakeSession([FakeResponse(200, payload)])
    client = DeepSeekClient(config, session=session)
    assert client.available()
    outcome = client.analyze_batch([make_cluster()])
    assert isinstance(outcome, BatchOutcome)
    assert "evt-test0001" in outcome.analyses
    assert outcome.usage["prompt_tokens"] == 100
    request = session.requests[0]
    assert request["url"] == "https://api.deepseek.com/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer test-key"
    assert request["json"]["response_format"] == {"type": "json_object"}
    user_content = request["json"]["messages"][1]["content"]
    assert "allowed_industries" in user_content
    assert "allowed_sectors" in user_content
    assert config.industry_names[0] in user_content
    assert "CPO" in user_content


def test_client_retries_transient_http_and_never_logs_key(config, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    raw = make_raw(config)
    payload = {"choices": [{"message": {"content": json.dumps({"items": [raw]}, ensure_ascii=False)}}]}
    session = FakeSession([FakeResponse(503), FakeResponse(200, payload)])
    monkeypatch.setattr("app.ai.time.sleep", lambda _seconds: None)
    client = DeepSeekClient(config, session=session)
    outcome = client.analyze_batch([make_cluster()])
    assert "evt-test0001" in outcome.analyses
    assert len(session.requests) == 2
    with pytest.raises(AIError, match="HTTP 401") as error:
        DeepSeekClient(
            config, session=FakeSession([FakeResponse(401, {"error": "bad key test-key"})]),
        ).analyze_batch([make_cluster()])
    assert "test-key" not in str(error.value)
