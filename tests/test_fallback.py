from __future__ import annotations

import pytest

from app.fallback import build_rule_analysis


def make_cluster(title: str, summary: str) -> dict:
    return {
        "event_cluster_id": "evt-fallback01",
        "title": title,
        "summary": summary,
        "source": "测试来源",
        "source_category": "media",
        "authority": 3,
        "url": "https://example.com/news/1",
        "published_at": "2027-01-01T10:00:00+08:00",
    }


def test_rule_stock_matching_ignores_longer_legal_name_substring(config):
    cluster = make_cluster(
        "中国证监会严肃查处晶华微财务造假案件",
        "中国证监会对杭州晶华微电子股份有限公司（简称晶华微）财务造假案件作出处罚。",
    )
    analysis = build_rule_analysis(cluster, config)
    assert analysis["stocks"] == []


@pytest.mark.parametrize(
    ("title", "summary"),
    [
        (
            "国家外汇管理局公布2026年9月末中国银行业对外金融资产负债数据",
            "国家外汇管理局公布中国银行业对外金融资产负债数据。",
        ),
        (
            "超341亿元 三个关键词看2026年中国电影市场",
            "2026年中国电影市场票房达到341亿元。",
        ),
    ],
)
def test_rule_stock_matching_ignores_ambiguous_common_phrases(config, title, summary):
    analysis = build_rule_analysis(make_cluster(title, summary), config)
    assert analysis["stocks"] == []


def test_rule_stock_matching_ignores_body_only_company_names(config):
    cluster = make_cluster(
        "财联社12月31日晚间新闻精选",
        "卓创资讯作为数据提供方发布了生产资料价格变动情况。",
    )
    analysis = build_rule_analysis(cluster, config)
    assert analysis["stocks"] == []


def test_rule_stock_matching_accepts_title_name(config):
    cluster = make_cluster(
        "天普股份:收到上交所终止上市事先告知书",
        "天普股份公告称公司收到上交所终止上市事先告知书。",
    )
    analysis = build_rule_analysis(cluster, config)
    assert analysis["stocks"] == [{
        "name": "天普股份",
        "code": "605255",
        "reason": (
            "资讯标题明确提及该公司，与事件直接相关；"
            "实际影响仍需结合公司业务敞口和基本面判断。"
        ),
        "confidence": "中",
    }]


def test_rule_stock_matching_accepts_explicit_code_but_not_random_amount(config):
    cluster = make_cluster(
        "某公司发布公告",
        "山鹰国际(600567.SH)公告称，项目金额300750元。",
    )
    analysis = build_rule_analysis(cluster, config)
    assert len(analysis["stocks"]) == 1
    assert analysis["stocks"][0]["name"] == "山鹰国际"
    assert analysis["stocks"][0]["code"] == "600567"
    assert analysis["stocks"][0]["confidence"] == "低"
    assert "股票代码" in analysis["stocks"][0]["reason"]

    unrelated = make_cluster("某公司发布公告", "项目金额300750元，未提及任何证券。")
    assert build_rule_analysis(unrelated, config)["stocks"] == []
