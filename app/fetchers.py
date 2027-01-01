from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from .config import AppConfig, BEIJING_TZ, now_beijing, to_iso
from .utils import (
    article_id_from_url,
    clean_html,
    keyword_hits,
    normalize_url,
    normalize_whitespace,
    parse_datetime_text,
    truncate_text,
)

LOGGER = logging.getLogger("briefing.fetchers")


class FetchError(Exception):
    pass


@dataclass
class RawItem:
    title: str
    summary: str
    url: str
    published: datetime | None = None
    external_id: str = ""


@dataclass
class FetchedItem:
    source_id: str
    source_name: str
    source_category: str
    authority: int
    title: str
    summary: str
    url: str
    published_at: str
    published_ts: int
    fetched_at: str
    external_id: str = ""

    def as_article(self) -> dict[str, Any]:
        return {
            "id": article_id_from_url(self.url),
            "source_id": self.source_id,
            "source_name": self.source_name,
            "source_category": self.source_category,
            "authority": self.authority,
            "title": self.title,
            "summary": self.summary,
            "url": self.url,
            "published_at": self.published_at,
            "published_ts": self.published_ts,
            "fetched_at": self.fetched_at,
            "external_id": self.external_id,
        }

    def for_analysis(self) -> dict[str, Any]:
        return {
            "id": self.as_article()["id"],
            "title": self.title,
            "summary": self.summary,
            "source": self.source_name,
            "url": self.url,
            "published_at": self.published_at,
        }


@dataclass
class SourceResult:
    source_id: str
    name: str
    category: str
    status: str
    fetched: int = 0
    kept: int = 0
    skipped_old: int = 0
    skipped_global: int = 0
    error: str | None = None
    duration_ms: int = 0
    items: list[FetchedItem] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.source_id,
            "name": self.name,
            "category": self.category,
            "status": self.status,
            "fetched": self.fetched,
            "kept": self.kept,
            "skipped_old": self.skipped_old,
            "skipped_global": self.skipped_global,
            "error": self.error,
            "duration_ms": self.duration_ms,
        }


def decode_bytes(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _headers_for(source: dict[str, Any], settings: dict[str, Any]) -> dict[str, str]:
    fetch = settings.get("fetch", {})
    browser = fetch.get("browser_user_agent") or (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
    ua = fetch.get("user_agent", browser) if source.get("use_bot_ua") else browser
    headers = {
        "User-Agent": ua,
        "Accept": "application/json, text/plain, text/html, application/xml;q=0.9, */*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    headers.update(source.get("headers") or {})
    return headers


def _session_for(source: dict[str, Any], settings: dict[str, Any]) -> requests.Session:
    session = requests.Session()
    session.headers.update(_headers_for(source, settings))
    return session


def _http_get(session: requests.Session, url: str, settings: dict[str, Any],
              *, params: dict[str, Any] | None = None,
              headers: dict[str, str] | None = None,
              timeout: float | None = None) -> requests.Response:
    fetch = settings.get("fetch", {})
    attempts = max(1, int(fetch.get("retries", 2)) + 1)
    effective_timeout = timeout or float(fetch.get("timeout_seconds", 15))
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = session.get(url, params=params, headers=headers, timeout=effective_timeout)
            if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
                time.sleep(0.8 * (attempt + 1))
                continue
            if response.status_code >= 400:
                raise FetchError(f"HTTP {response.status_code}")
            return response
        except FetchError:
            raise
        except requests.RequestException as exc:
            last_error = exc
            if attempt < attempts - 1:
                time.sleep(0.8 * (attempt + 1))
                continue
    raise FetchError(f"网络请求失败：{type(last_error).__name__ if last_error else 'unknown'}")


def derive_title(summary: str, max_chars: int = 72) -> str:
    text = normalize_whitespace(summary)
    text = re.sub(
        r"^(?:财联社|证券时报|上海证券报|中国证券报|第一财经|新华社|央视新闻)?"
        r"\s*(?:\d{1,2}月\d{1,2}日|今日|昨日|本周|日前)?\s*(?:电|讯|消息)[，,：:]\s*",
        "", text,
    )
    first = re.split(r"[。！？!?\n；;]", text, maxsplit=1)[0].strip()
    return truncate_text(first or text, max_chars)


def _finalize_raw_items(raw_items: list[RawItem]) -> list[RawItem]:
    result: list[RawItem] = []
    seen: set[str] = set()
    for item in raw_items:
        title = normalize_whitespace(item.title)
        summary = normalize_whitespace(item.summary)
        url = normalize_url(item.url)
        if not url or urlsplit(url).scheme not in ("http", "https"):
            continue
        if not title and summary:
            title = derive_title(summary)
        if not title:
            continue
        if not summary:
            summary = title
        if url in seen:
            continue
        seen.add(url)
        result.append(RawItem(
            title=title,
            summary=truncate_text(summary, 1200),
            url=url,
            published=item.published,
            external_id=item.external_id,
        ))
    return result


def _cls_sign(params: dict[str, str]) -> str:
    query = "&".join(f"{key}={params[key]}" for key in sorted(params))
    sha1_hex = hashlib.sha1(query.encode("utf-8")).hexdigest()
    return hashlib.md5(sha1_hex.encode("utf-8")).hexdigest()


def parse_cls_payload(payload: dict[str, Any]) -> list[RawItem]:
    if int(payload.get("errno", 1)) != 0:
        raise FetchError(f"财联社接口错误 errno={payload.get('errno')}")
    rows = ((payload.get("data") or {}).get("roll_data") or [])
    items: list[RawItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_content = clean_html(row.get("content") or row.get("brief") or "")
        title = normalize_whitespace(row.get("title") or "").strip("【】 ")
        bracket = re.match(r"^【([^】]{2,120})】\s*", raw_content)
        if bracket:
            if not title:
                title = normalize_whitespace(bracket.group(1))
            raw_content = raw_content[bracket.end():].strip()
        if not raw_content:
            raw_content = normalize_whitespace(row.get("brief") or "")
        raw_content = re.sub(
            r"^财联社\s*(?:\d{1,2}月\d{1,2}日)?\s*(?:电|讯)[，,]\s*",
            "", raw_content,
        )
        if not title:
            title = derive_title(raw_content or "")
        if not title:
            continue
        ctime = row.get("ctime")
        published: datetime | None = None
        try:
            if ctime:
                published = datetime.fromtimestamp(int(ctime), BEIJING_TZ)
        except (TypeError, ValueError, OSError, OverflowError):
            published = None
        row_id = str(row.get("id") or "").strip()
        url = f"https://www.cls.cn/detail/{row_id}" if row_id else str(row.get("shareurl") or "")
        if not url:
            continue
        items.append(RawItem(
            title=title,
            summary=raw_content or title,
            url=url,
            published=published,
            external_id=row_id,
        ))
    return _finalize_raw_items(items)


def fetch_cls(source: dict[str, Any], settings: dict[str, Any], session: requests.Session,
              now: datetime) -> list[RawItem]:
    params = {
        "app": "CailianpressWeb",
        "category": str(source.get("category_code", "watch")),
        "last_time": str(int(now.timestamp())),
        "os": "web",
        "refresh_type": "1",
        "rn": str(int(source.get("max_items", 20))),
        "sv": "8.8.7",
    }
    params["sign"] = _cls_sign(params)
    response = _http_get(
        session, "https://www.cls.cn/v1/roll/get_roll_list", settings,
        params=params,
        headers={"Referer": "https://www.cls.cn/telegraph", "Accept": "application/json, text/plain, */*"},
    )
    try:
        payload = json.loads(decode_bytes(response.content))
    except json.JSONDecodeError as exc:
        raise FetchError("财联社接口返回非 JSON") from exc
    return parse_cls_payload(payload)


def parse_yicai_payload(payload: Any, base_url: str) -> list[RawItem]:
    if not isinstance(payload, list):
        raise FetchError("第一财经接口返回格式异常")
    items: list[RawItem] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        title = normalize_whitespace(row.get("NewsTitle") or row.get("NewsNotes") or "")
        summary = normalize_whitespace(row.get("NewsNotes") or row.get("NewsTitle") or "")
        href = str(row.get("url") or row.get("NewsUrl") or "").strip()
        if not href:
            news_id = row.get("NewsID")
            href = f"/news/{news_id}.html" if news_id else ""
        if not title or not href:
            continue
        url = href if href.startswith("http") else urljoin(base_url.rstrip("/") + "/", href.lstrip("/"))
        published = parse_datetime_text(str(row.get("CreateDate") or ""))
        items.append(RawItem(
            title=title,
            summary=summary,
            url=url,
            published=published,
            external_id=str(row.get("NewsID") or ""),
        ))
    return _finalize_raw_items(items)


def fetch_yicai(source: dict[str, Any], settings: dict[str, Any], session: requests.Session,
                now: datetime) -> list[RawItem]:
    response = _http_get(session, source["url"], settings)
    try:
        payload = json.loads(decode_bytes(response.content))
    except json.JSONDecodeError as exc:
        raise FetchError("第一财经接口返回非 JSON") from exc
    return parse_yicai_payload(payload, source.get("base_url", "https://www.yicai.com"))


def parse_csrc_payload(payload: dict[str, Any], now: datetime) -> list[RawItem]:
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = (data or {}).get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise FetchError("证监会接口返回格式异常")
    items: list[RawItem] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = normalize_whitespace(row.get("title") or row.get("subTitle") or "")
        summary = normalize_whitespace(row.get("memo") or row.get("content") or title)
        href = str(row.get("url") or "").strip()
        if not title or not href:
            continue
        url = urljoin("https://www.csrc.gov.cn", href)
        published: datetime | None = None
        # 官方接口的 publishedTime 毫秒值与页面展示时间存在时区偏移，优先使用展示时间字符串。
        if row.get("publishedTimeStr"):
            published = parse_datetime_text(str(row.get("publishedTimeStr")), now)
        if published is None:
            published_ms = row.get("publishedTime")
            try:
                if published_ms:
                    published = datetime.fromtimestamp(int(published_ms) / 1000, BEIJING_TZ)
            except (TypeError, ValueError, OSError, OverflowError):
                published = None
        items.append(RawItem(
            title=title,
            summary=summary,
            url=url,
            published=published,
            external_id=str(row.get("manuscriptId") or ""),
        ))
    return _finalize_raw_items(items)


def fetch_csrc(source: dict[str, Any], settings: dict[str, Any], session: requests.Session,
               now: datetime) -> list[RawItem]:
    response = _http_get(
        session, source["url"], settings,
        headers={
            "Referer": "https://www.csrc.gov.cn/csrc/c100028/common_xq_list.shtml",
            "Accept": "application/json, text/plain, */*",
        },
    )
    try:
        payload = json.loads(decode_bytes(response.content))
    except json.JSONDecodeError as exc:
        raise FetchError("证监会接口返回非 JSON") from exc
    return parse_csrc_payload(payload, now)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _child(elem: ET.Element, names: set[str]) -> ET.Element | None:
    for child in list(elem):
        if _local_name(child.tag) in names:
            return child
    return None


def _element_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    return elem.text or ""


def parse_feed_bytes(content: bytes, now: datetime | None = None) -> list[RawItem]:
    now = now or now_beijing()
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise FetchError(f"RSS/Atom 解析失败：{exc}") from exc
    root_name = _local_name(root.tag)
    if root_name == "rss":
        channel = _child(root, {"channel"})
        nodes = [child for child in list(channel)] if channel is not None else []
        nodes = [node for node in nodes if _local_name(node.tag) == "item"]
    elif root_name == "feed":
        nodes = [node for node in list(root) if _local_name(node.tag) == "entry"]
    elif root_name == "rdf":
        nodes = [node for node in root.iter() if _local_name(node.tag) == "item"]
    else:
        nodes = [node for node in root.iter() if _local_name(node.tag) in ("item", "entry")]
    items: list[RawItem] = []
    for node in nodes:
        title = clean_html(_element_text(_child(node, {"title"})))
        if not title:
            continue
        description = ""
        for name in ("encoded", "description", "summary", "content", "subtitle"):
            description = clean_html(_element_text(_child(node, {name})))
            if description:
                break
        if not description:
            description = title
        link = ""
        link_node = _child(node, {"link"})
        if link_node is not None:
            href = link_node.get("href")
            rel = (link_node.get("rel") or "").lower()
            if href and rel in ("", "alternate"):
                link = href
            elif not link:
                link = _element_text(link_node)
        if not link:
            for candidate in node.iter():
                if _local_name(candidate.tag) == "link":
                    href = candidate.get("href")
                    if href:
                        link = href
                        break
                    text = (candidate.text or "").strip()
                    if text:
                        link = text
                        break
        if not link:
            guid = _element_text(_child(node, {"guid", "id"}))
            if guid.startswith("http"):
                link = guid
        if not link:
            continue
        date_text = ""
        for name in ("pubdate", "published", "updated", "date", "issued", "modified", "created"):
            date_text = _element_text(_child(node, {name}))
            if date_text:
                break
        published = parse_datetime_text(date_text, now) if date_text else None
        guid = _element_text(_child(node, {"guid", "id"}))
        items.append(RawItem(
            title=title,
            summary=description,
            url=link,
            published=published,
            external_id=guid,
        ))
    return _finalize_raw_items(items)


def fetch_rss(source: dict[str, Any], settings: dict[str, Any], session: requests.Session,
              now: datetime) -> list[RawItem]:
    response = _http_get(session, source["url"], settings)
    return parse_feed_bytes(response.content, now)


def robots_allowed(session: requests.Session, url: str, headers: dict[str, str],
                   timeout: float) -> bool:
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        response = session.get(robots_url, headers=headers, timeout=min(timeout, 10))
    except requests.RequestException:
        return True
    if response.status_code in (401, 403):
        return False
    if response.status_code != 200:
        return True
    parser = RobotFileParser()
    parser.parse(decode_bytes(response.content).splitlines())
    return parser.can_fetch(headers.get("User-Agent", "*"), url)


def parse_html_items(html_text: str, source: dict[str, Any], now: datetime) -> list[RawItem]:
    soup = BeautifulSoup(html_text, "html.parser")
    selector = source.get("item_selector")
    if not selector:
        raise FetchError("HTML 源缺少 item_selector")
    try:
        nodes = soup.select(selector)
    except Exception as exc:  # noqa: BLE001 - invalid user selector
        raise FetchError(f"CSS 选择器无效：{type(exc).__name__}") from exc
    items: list[RawItem] = []
    base_url = source["url"]
    for node in nodes:
        link_node: Any = node if node.name == "a" else None
        if link_node is None:
            link_selector = source.get("link_selector") or "a"
            try:
                link_node = node.select_one(link_selector)
            except Exception:
                link_node = None
        if link_node is None:
            continue
        href = str(link_node.get("href") or "").strip()
        if not href or href.startswith(("javascript:", "#", "mailto:")):
            continue
        title_node = None
        title_selector = source.get("title_selector")
        if title_selector:
            try:
                title_node = node.select_one(title_selector)
            except Exception:
                title_node = None
        title_node = title_node or link_node
        title = normalize_whitespace(title_node.get_text(" ", strip=True))
        attr_title = normalize_whitespace(str(link_node.get("title") or link_node.get("aria-label") or ""))
        if attr_title and (
            not title
            or (
                title.endswith(("...", "…"))
                and len(attr_title.rstrip(".… ")) > len(title.rstrip(".… "))
            )
        ):
            title = attr_title
        if not title:
            title = normalize_whitespace(str(title_node.get("title") or link_node.get("title") or ""))
        title = re.sub(r"\s+", " ", title)
        if len(title) < 4 or title in ("更多", "详情", "查看详情"):
            continue
        summary = ""
        summary_selector = source.get("summary_selector")
        if summary_selector:
            summary_node = node.select_one(summary_selector)
            if summary_node is not None:
                summary = normalize_whitespace(summary_node.get_text(" ", strip=True))
        date_text = ""
        date_selector = source.get("date_selector")
        if date_selector:
            date_node = node.select_one(date_selector)
            if date_node is not None:
                date_text = normalize_whitespace(date_node.get_text(" ", strip=True))
        if not date_text and source.get("date_from_parent") and node.parent is not None:
            date_text = normalize_whitespace(node.parent.get_text(" ", strip=True))
        published = parse_datetime_text(date_text, now) if date_text else None
        if published is None and not source.get("date_from_parent") and node.parent is not None:
            parent_text = normalize_whitespace(node.parent.get_text(" ", strip=True))
            published = parse_datetime_text(parent_text, now)
        if published is None:
            published = now
        absolute = urljoin(base_url, href)
        items.append(RawItem(
            title=title,
            summary=summary or title,
            url=absolute,
            published=published,
        ))
    return _finalize_raw_items(items)


def fetch_html(source: dict[str, Any], settings: dict[str, Any], session: requests.Session,
               now: datetime) -> list[RawItem]:
    headers = _headers_for(source, settings)
    timeout = float(settings.get("fetch", {}).get("timeout_seconds", 15))
    if not robots_allowed(session, source["url"], headers, timeout):
        raise FetchError("robots.txt 禁止抓取该页面")
    response = _http_get(session, source["url"], settings)
    html_text = decode_bytes(response.content)
    return parse_html_items(html_text, source, now)


def _raw_fetcher(source_type: str):
    return {
        "cls_api": fetch_cls,
        "yicai_api": fetch_yicai,
        "csrc_api": fetch_csrc,
        "rss": fetch_rss,
        "html": fetch_html,
    }.get(source_type)


def fetch_source(source: dict[str, Any], config: AppConfig, now: datetime) -> SourceResult:
    started = time.monotonic()
    settings = config.settings
    session = _session_for(source, settings)
    try:
        fetcher = _raw_fetcher(str(source.get("type")))
        if fetcher is None:
            raise FetchError(f"不支持的信源类型：{source.get('type')}")
        raw_items = fetcher(source, settings, session, now)
        max_age = int(source.get("max_age_days", settings.get("max_age_days", 30)))
        cutoff_ts = int((now - timedelta(days=max_age)).timestamp())
        future_ts = int((now + timedelta(days=1)).timestamp())
        global_terms = config.keywords.get("global_impact_keywords", [])
        fetched_at = to_iso(now)
        kept: list[FetchedItem] = []
        skipped_old = 0
        skipped_global = 0
        for raw in raw_items:
            published = raw.published or now
            ts = int(published.timestamp())
            if ts < cutoff_ts or ts > future_ts:
                skipped_old += 1
                continue
            if source.get("filter_global") and global_terms:
                if not keyword_hits(f"{raw.title} {raw.summary}", global_terms):
                    skipped_global += 1
                    continue
            kept.append(FetchedItem(
                source_id=str(source["id"]),
                source_name=str(source.get("name", source["id"])),
                source_category=str(source.get("category", "domestic")),
                authority=int(source.get("authority", 3)),
                title=raw.title,
                summary=raw.summary,
                url=raw.url,
                published_at=to_iso(published),
                published_ts=ts,
                fetched_at=fetched_at,
                external_id=raw.external_id,
            ))
        kept.sort(key=lambda item: item.published_ts, reverse=True)
        max_items = int(source.get("max_items", 30))
        if max_items > 0:
            kept = kept[:max_items]
        result = SourceResult(
            source_id=str(source["id"]),
            name=str(source.get("name", source["id"])),
            category=str(source.get("category", "domestic")),
            status="ok" if kept else "empty",
            fetched=len(raw_items),
            kept=len(kept),
            skipped_old=skipped_old,
            skipped_global=skipped_global,
            items=kept,
        )
        if result.status == "empty":
            result.error = "抓取成功但时间窗内没有可用资讯"
        return result
    except Exception as exc:  # noqa: BLE001 - isolate every source
        message = str(exc) or type(exc).__name__
        message = message[:300]
        LOGGER.warning("信源抓取失败 %s: %s", source.get("id"), message)
        return SourceResult(
            source_id=str(source.get("id", "unknown")),
            name=str(source.get("name", source.get("id", "unknown"))),
            category=str(source.get("category", "domestic")),
            status="failed",
            error=message,
        )
    finally:
        session.close()
        _ = started


def fetch_all(config: AppConfig, now: datetime | None = None,
              logger: logging.Logger | None = None) -> tuple[list[FetchedItem], list[SourceResult]]:
    now = now or now_beijing()
    log = logger or LOGGER
    workers = max(1, int(config.settings.get("fetch", {}).get("max_workers", 6)))
    results_by_id: dict[str, SourceResult] = {}
    ordered = list(config.sources)
    enabled = [source for source in ordered if source.get("enabled", True)]
    for source in ordered:
        if not source.get("enabled", True):
            results_by_id[str(source["id"])] = SourceResult(
                source_id=str(source["id"]), name=str(source.get("name", source["id"])),
                category=str(source.get("category", "domestic")), status="disabled",
            )
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(fetch_source, source, config, now): source for source in enabled}
        for future in as_completed(futures):
            source = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001 - defensive
                result = SourceResult(
                    source_id=str(source["id"]), name=str(source.get("name", source["id"])),
                    category=str(source.get("category", "domestic")), status="failed",
                    error=f"{type(exc).__name__}: {exc}"[:300],
                )
            results_by_id[result.source_id] = result
            log.info("信源 %s 状态=%s 原始=%d 保留=%d 过滤旧闻=%d 过滤全球=%d%s",
                     result.source_id, result.status, result.fetched, result.kept,
                     result.skipped_old, result.skipped_global,
                     f" 错误={result.error}" if result.error else "")
    ordered_results = [results_by_id[str(source["id"])] for source in ordered if str(source["id"]) in results_by_id]
    all_items = [item for result in ordered_results if result.status == "ok" for item in result.items]
    return all_items, ordered_results
