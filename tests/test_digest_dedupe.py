from __future__ import annotations

from datetime import datetime

from app.config import BEIJING_TZ, to_iso
from app.dedupe import cluster_articles
from app.digest import build_digest, digest_window, rank_analyses


def make_article(title, url, source_name, source_id, authority, published, summary="摘要"):
    return {
        "id": f"art-{source_id}-{abs(hash(url)) % 100000}",
        "source_id": source_id,
        "source_name": source_name,
        "source_category": "domestic",
        "authority": authority,
        "title": title,
        "summary": summary,
        "url": url,
        "published_at": to_iso(published),
        "published_ts": int(published.timestamp()),
        "fetched_at": to_iso(published),
        "external_id": "",
    }


def test_cluster_merges_similar_titles_and_keeps_all_sources(config):
    now = datetime(2027, 1, 1, 10, 0, tzinfo=BEIJING_TZ)
    articles = [
        make_article("国务院常务会议研究部署扩大内需有关举措", "https://a.example/news/1", "财联社", "a", 4, now),
        make_article("国务院常务会议研究部署扩大内需举措", "https://b.example/news/2", "证券时报", "b", 5, now),
        make_article("央行开展公开市场操作维护流动性合理充裕", "https://c.example/news/3", "上证报", "c", 4, now),
    ]
    clusters = cluster_articles(articles, config, to_iso(now))
    assert len(clusters) == 2
    merged = next(cluster for cluster in clusters if cluster["source_count"] == 2)
    assert merged["source"] == "证券时报"  # higher authority becomes primary
    assert {source["source_name"] for source in merged["sources"]} == {"财联社", "证券时报"}
    assert len(merged["article_ids"]) == 2
    assert merged["event_cluster_id"].startswith("evt-")


def test_cluster_deduplicates_same_canonical_url(config):
    now = datetime(2027, 1, 1, 10, 0, tzinfo=BEIJING_TZ)
    articles = [
        make_article("同一篇文章的标题用于测试去重逻辑", "https://example.com/a", "A", "a", 4, now),
        make_article("同一篇文章的标题用于测试去重逻辑", "https://example.com/a", "B", "b", 5, now),
    ]
    clusters = cluster_articles(articles, config, to_iso(now))
    assert len(clusters) == 1
    assert clusters[0]["source_count"] == 1
    assert clusters[0]["source"] == "B"


def test_digest_windows_follow_beijing_boundaries():
    morning_start, morning_end, label, complete = digest_window(
        "morning", datetime(2027, 1, 1, 9, 0, tzinfo=BEIJING_TZ)
    )
    assert label == "早报" and complete is True
    assert to_iso(morning_start) == "2026-12-31T21:00:00+08:00"
    assert to_iso(morning_end) == "2027-01-01T09:00:00+08:00"

    evening_start, evening_end, label, complete = digest_window(
        "evening", datetime(2027, 1, 1, 21, 0, tzinfo=BEIJING_TZ)
    )
    assert label == "晚报" and complete is True
    assert to_iso(evening_start) == "2027-01-01T09:00:00+08:00"
    assert to_iso(evening_end) == "2027-01-01T21:00:00+08:00"


def make_analysis(title, published, item_id="evt-1", importance=4, authority=4,
                  category="domestic", industries=None):
    return {
        "id": item_id, "title": title, "core_fact": title, "published_at": to_iso(published),
        "importance": importance, "authority": authority, "source_category": category,
        "strength": "强", "direction": "利好", "industries": industries or [config_name()],
        "sectors": [], "stocks": [], "logic": "第一句。第二句。", "risks": "风险。",
        "source_count": 1, "disclaimer": "不构成投资建议。",
    }


def config_name():
    return "新能源"


def test_digest_boundary_items_belong_to_exactly_one_edition(config):
    boundary = datetime(2027, 1, 1, 9, 0, tzinfo=BEIJING_TZ)
    before = datetime(2027, 1, 1, 8, 59, tzinfo=BEIJING_TZ)
    start = datetime(2026, 12, 31, 21, 0, tzinfo=BEIJING_TZ)
    analyses = [
        make_analysis("窗口起点资讯", start, "evt-start"),
        make_analysis("早报窗口内资讯", before, "evt-before"),
        make_analysis("恰好九点的资讯", boundary, "evt-boundary"),
    ]
    morning = build_digest(analyses, "morning", boundary, config)
    evening = build_digest(analyses, "evening", boundary, config)
    morning_ids = {item["id"] for item in morning["items"]}
    evening_ids = {item["id"] for item in evening["items"]}
    assert morning_ids == {"evt-start", "evt-before"}
    assert evening_ids == set()  # exactly at 09:00 is excluded from evening [start, end)
    assert morning["window_count"] == 2
    at_noon = boundary.replace(hour=12, minute=0)
    evening_noon = build_digest(analyses, "evening", at_noon, config)
    assert "evt-boundary" in {item["id"] for item in evening_noon["items"]}


def test_policy_and_official_sources_rank_first(config):
    now = datetime(2027, 1, 1, 10, 0, tzinfo=BEIJING_TZ)
    policy_term = config.keywords["policy_keywords"][0]
    official = make_analysis(
        f"{policy_term}政策发布", now, "evt-official", importance=4, authority=5, category="official",
    )
    media = make_analysis("普通公司产品发布", now, "evt-media", importance=4, authority=2, category="domestic")
    ranked = rank_analyses([media, official], config)
    assert ranked[0]["id"] == "evt-official"
    assert ranked[0]["score"] > ranked[1]["score"]
