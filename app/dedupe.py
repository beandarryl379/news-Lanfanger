from __future__ import annotations

from typing import Any

from .config import AppConfig
from .utils import cluster_id_from_article, title_similarity, truncate_text


def _merge_cluster(members: list[dict[str, Any]], now_iso: str) -> dict[str, Any]:
    members = sorted(members, key=lambda item: (item["authority"], item["published_ts"]), reverse=True)
    primary = members[0]
    earliest = min(members, key=lambda item: (item["published_ts"], item["id"]))
    source_names: list[str] = []
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for member in sorted(members, key=lambda item: (item["authority"], item["published_ts"]), reverse=True):
        if member["source_name"] not in source_names:
            source_names.append(member["source_name"])
        if member["url"] not in seen_urls:
            seen_urls.add(member["url"])
            sources.append({
                "source_id": member["source_id"],
                "source_name": member["source_name"],
                "title": member["title"],
                "url": member["url"],
                "published_at": member["published_at"],
            })
    summary = max(members, key=lambda item: len(item.get("summary") or ""))
    return {
        "id": cluster_id_from_article(earliest["id"]),
        "event_cluster_id": cluster_id_from_article(earliest["id"]),
        "title": primary["title"],
        "summary": truncate_text(summary.get("summary") or primary.get("summary") or primary["title"], 1200),
        "source": primary["source_name"],
        "source_names": source_names,
        "sources": sources,
        "source_count": len(source_names),
        "url": primary["url"],
        "published_at": earliest["published_at"],
        "published_ts": earliest["published_ts"],
        "latest_ts": max(member["published_ts"] for member in members),
        "source_category": primary["source_category"],
        "authority": primary["authority"],
        "article_ids": [member["id"] for member in members],
        "clustered_at": now_iso,
    }


def cluster_articles(articles: list[dict[str, Any]], config: AppConfig,
                     now_iso: str | None = None) -> list[dict[str, Any]]:
    """Cluster articles that describe the same event.

    Articles are processed newest first. Two titles within the configured time
    window join the same cluster when their hybrid similarity reaches the
    configured threshold. Membership is compared against every member, and
    similarity is capped to avoid runaway chaining.
    """
    settings = config.settings
    window_seconds = int(float(settings.get("dedupe", {}).get("window_hours", 72)) * 3600)
    threshold = float(settings.get("dedupe", {}).get("title_similarity_threshold", 0.62))
    min_chars = int(settings.get("dedupe", {}).get("min_title_chars", 8))
    max_cluster_size = int(settings.get("dedupe", {}).get("max_cluster_size", 8))
    now_iso = now_iso or max((a.get("fetched_at", "") for a in articles), default="")

    # Deduplicate by canonical URL first, keeping the higher-authority record.
    by_url: dict[str, dict[str, Any]] = {}
    for article in articles:
        existing = by_url.get(article["url"])
        if existing is None or (
            article.get("authority", 0), article.get("published_ts", 0)
        ) > (existing.get("authority", 0), existing.get("published_ts", 0)):
            by_url[article["url"]] = article
    unique_articles = sorted(
        by_url.values(),
        key=lambda item: (item.get("published_ts", 0), item.get("authority", 0)),
        reverse=True,
    )

    clusters: list[dict[str, Any]] = []
    for article in unique_articles:
        title = article.get("title") or ""
        article_ts = int(article.get("published_ts", 0))
        best_cluster: dict[str, Any] | None = None
        best_score = threshold
        if len(title) >= min_chars:
            for cluster in clusters:
                if len(cluster["members"]) >= max_cluster_size:
                    continue
                newest_ts = cluster["newest_ts"]
                if newest_ts - article_ts > window_seconds:
                    continue
                if article_ts - cluster["oldest_ts"] > window_seconds:
                    continue
                score = max(
                    title_similarity(title, member.get("title") or "")
                    for member in cluster["members"]
                )
                if score >= best_score:
                    best_score = score
                    best_cluster = cluster
        if best_cluster is None:
            clusters.append({
                "members": [article],
                "newest_ts": article_ts,
                "oldest_ts": article_ts,
            })
        else:
            best_cluster["members"].append(article)
            best_cluster["newest_ts"] = max(best_cluster["newest_ts"], article_ts)
            best_cluster["oldest_ts"] = min(best_cluster["oldest_ts"], article_ts)

    merged = [_merge_cluster(cluster["members"], now_iso) for cluster in clusters]
    merged.sort(key=lambda item: (item["latest_ts"], item["authority"]), reverse=True)
    return merged
