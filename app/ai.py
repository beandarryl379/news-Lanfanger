from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import AppConfig
from .fallback import (
    ANALYSIS_VERSION,
    CONFIDENCES,
    DIRECTIONS,
    DISCLAIMER,
    IMPACT_LEVELS,
    IMPORTANCE_LEVELS,
    NO_STOCK_TEXT,
    RELEVANCES,
    STRENGTHS,
    core_fact_repeats_title,
    derive_impact_level,
    detect_industries,
    detect_stock_mentions,
    importance_number,
)
from .utils import dedupe_preserve_order, normalize_whitespace, parse_json_loose, truncate_text

LOGGER = logging.getLogger("briefing.ai")


class AIError(Exception):
    pass


class ValidationError(Exception):
    pass


@dataclass
class BatchOutcome:
    analyses: dict[str, dict[str, Any]] = field(default_factory=dict)
    item_errors: dict[str, str] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)
    response_chars: int = 0


def _sentence_count(text: str) -> int:
    return len(re.findall(r"[。！？!?]+", text))


def _as_list(value: Any, field_name: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValidationError(f"{field_name} 不是数组")
    return value


def _normalize_text(value: Any) -> str:
    return normalize_whitespace(str(value or ""))


def validate_ai_item(raw: Any, cluster: dict[str, Any], config: AppConfig) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("条目不是 JSON 对象")
    cluster_id = str(cluster["event_cluster_id"])
    if str(raw.get("id") or "") != cluster_id:
        raise ValidationError("id 与请求不一致")
    core_fact = _normalize_text(raw.get("core_fact"))
    if not core_fact:
        raise ValidationError("core_fact 为空")
    if len(core_fact) < 40:
        raise ValidationError("core_fact 过短，需写清事件、结论或影响")
    if len(core_fact) > 140:
        raise ValidationError("core_fact 超过 140 字，请压缩到建议的 50-80 字")
    if core_fact_repeats_title(core_fact, str(cluster.get("title") or "")):
        raise ValidationError("core_fact 只是复述标题，缺少信息增量")
    direction = _normalize_text(raw.get("direction"))
    if direction not in DIRECTIONS:
        raise ValidationError(f"direction 非法：{direction}")
    importance_level = _normalize_text(raw.get("importance_level")).upper()
    if importance_level not in IMPORTANCE_LEVELS:
        raise ValidationError(f"importance_level 非法：{importance_level or '空'}")
    importance = importance_number(importance_level)
    sector_impact = _normalize_text(raw.get("sector_impact"))
    if sector_impact not in STRENGTHS:
        raise ValidationError(f"sector_impact 非法：{sector_impact or '空'}")
    impact_raw = _normalize_text(raw.get("impact_level")).upper()
    if impact_raw:
        if impact_raw not in IMPACT_LEVELS:
            raise ValidationError(f"impact_level 非法：{impact_raw}")
        impact_level = impact_raw
    else:
        impact_level = derive_impact_level(importance_level, sector_impact)
    confidence = _normalize_text(raw.get("confidence"))
    if confidence not in CONFIDENCES:
        raise ValidationError(f"confidence 非法：{confidence}")
    stock_impact = _normalize_text(raw.get("stock_impact"))
    if stock_impact not in STRENGTHS:
        raise ValidationError(f"stock_impact 非法：{stock_impact or '空'}")
    relevance = _normalize_text(raw.get("relevance"))
    if relevance not in RELEVANCES:
        raise ValidationError(f"relevance 非法：{relevance or '空'}")
    driver_event = _normalize_text(raw.get("driver_event"))
    if not driver_event:
        raise ValidationError("driver_event 为空")
    driver_event = truncate_text(driver_event, 120)
    logic = _normalize_text(raw.get("logic"))
    sentence_count = _sentence_count(logic)
    if not logic or sentence_count < 2 or sentence_count > 3:
        raise ValidationError(f"logic 需为 2-3 句，当前 {sentence_count} 句")
    risks = _normalize_text(raw.get("risks"))
    if not risks:
        raise ValidationError("risks 为空")
    risks = truncate_text(risks, 180)

    source_text = f"{cluster.get('title', '')} {cluster.get('summary', '')}"
    industry_names = set(config.industry_names)
    sector_to_industry: dict[str, str] = {}
    for industry in config.industries:
        for sector in industry.get("sectors", []):
            sector_to_industry.setdefault(str(sector), str(industry["name"]))
    for tag in config.sector_tags:
        if tag.get("industry") in industry_names:
            sector_to_industry.setdefault(str(tag["name"]), str(tag["industry"]))
            for alias in tag.get("aliases", []):
                sector_to_industry.setdefault(str(alias), str(tag["industry"]))
    industries: list[str] = []
    for value in _as_list(raw.get("industries"), "industries"):
        name = _normalize_text(value)
        if name not in industry_names:
            canonical = config.sector_alias_map.get(name, name)
            if canonical in sector_to_industry:
                name = sector_to_industry[canonical]
            elif name in sector_to_industry:
                name = sector_to_industry[name]
        if name in industry_names and name not in industries:
            industries.append(name)
        if len(industries) >= 3:
            break
    if not industries:
        industries = detect_industries(source_text, config)[0][:3]
    sectors = config.canonical_sectors(_as_list(raw.get("sectors"), "sectors"))
    if not sectors:
        sectors = detect_industries(source_text, config)[1][:4]
    sectors = sectors[:6]

    stock_by_name = {
        str(stock.get("name") or ""): str(stock.get("code") or "")
        for stock in config.stocks
        if str(stock.get("code") or "").isdigit() and len(str(stock.get("code"))) == 6
    }
    # Only companies explicitly detectable in the source are allowed. The
    # shared detector also filters ambiguous common words and substrings of
    # longer legal names (e.g. “华微电子” inside “晶华微电子股份有限公司”).
    mentioned_codes = {
        record["code"] for record in detect_stock_mentions(source_text, config)
    }
    stocks: list[dict[str, str]] = []
    for stock_raw in _as_list(raw.get("stocks"), "stocks"):
        if not isinstance(stock_raw, dict):
            continue
        name = _normalize_text(stock_raw.get("name"))
        if not name or name not in stock_by_name:
            continue
        code = stock_by_name[name]
        if code not in mentioned_codes:
            # The model may not attach an unmentioned/ambiguous company as a
            # "related stock"; the code is always taken from the local map.
            continue
        reason = _normalize_text(stock_raw.get("reason"))
        if not reason:
            continue
        stock_confidence = _normalize_text(stock_raw.get("confidence"))
        if stock_confidence not in CONFIDENCES:
            stock_confidence = "低"
        if any(item["code"] == code for item in stocks):
            continue
        stocks.append({
            "name": name,
            "code": code,
            "reason": truncate_text(reason, 160),
            "confidence": stock_confidence,
        })
        if len(stocks) >= 12:
            break
    if not stocks:
        stock_impact = "弱"

    return {
        "id": cluster_id,
        "event_cluster_id": cluster_id,
        "title": cluster.get("title") or "",
        "source": cluster.get("source") or "",
        "url": cluster.get("url") or "",
        "published_at": cluster.get("published_at") or "",
        "core_fact": core_fact,
        "importance": importance,
        "importance_level": importance_level,
        "impact_level": impact_level,
        "direction": direction,
        "industries": industries,
        "sectors": sectors,
        "stocks": stocks,
        "logic": logic,
        "strength": sector_impact,
        "sector_impact": sector_impact,
        "stock_impact": stock_impact,
        "relevance": relevance,
        "driver_event": driver_event,
        "confidence": confidence,
        "risks": risks,
        "disclaimer": DISCLAIMER,
        "analysis_mode": "ai",
        "is_degraded": False,
        "analysis_version": ANALYSIS_VERSION,
    }


class DeepSeekClient:
    def __init__(self, config: AppConfig, logger: logging.Logger | None = None,
                 session: requests.Session | None = None):
        self.config = config
        self.log = logger or LOGGER
        settings = config.settings.get("ai", {})
        self.api_key = (os.getenv("DEEPSEEK_API_KEY") or "").strip()
        self.base_url = (
            os.getenv("DEEPSEEK_BASE_URL") or settings.get("base_url") or "https://api.deepseek.com"
        ).rstrip("/")
        self.model = os.getenv("DEEPSEEK_MODEL") or settings.get("model") or "deepseek-flash"
        self.timeout = float(settings.get("timeout_seconds", 90))
        self.max_tokens = int(settings.get("max_tokens", 2400))
        self.temperature = float(settings.get("temperature", 0.2))
        self.max_summary_chars = int(settings.get("max_summary_chars", 700))
        self.session = session or requests.Session()
        self._owns_session = session is None

    def available(self) -> bool:
        return bool(self.api_key)

    def close(self) -> None:
        if self._owns_session:
            self.session.close()

    def _request(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "response_format": {"type": "json_object"},
        }
        attempts = 3
        last_message = ""
        for attempt in range(attempts):
            try:
                response = self.session.post(url, headers=headers, json=payload, timeout=self.timeout)
            except requests.RequestException as exc:
                last_message = f"网络错误 {type(exc).__name__}"
                if attempt < attempts - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise AIError(last_message) from exc
            if response.status_code in (429, 500, 502, 503, 504) and attempt < attempts - 1:
                last_message = f"HTTP {response.status_code}"
                time.sleep(1.5 * (attempt + 1))
                continue
            if response.status_code >= 400:
                # Do not log response bodies: they can be large and may echo prompts.
                raise AIError(f"DeepSeek HTTP {response.status_code}")
            try:
                data = response.json()
            except ValueError as exc:
                raise AIError("DeepSeek 返回非 JSON 响应") from exc
            if not isinstance(data, dict) or not isinstance(data.get("choices"), list) or not data["choices"]:
                raise AIError("DeepSeek 响应缺少 choices")
            return data
        raise AIError(last_message or "DeepSeek 请求失败")

    def analyze_batch(self, clusters: list[dict[str, Any]]) -> BatchOutcome:
        if not self.available():
            raise AIError("未配置 DEEPSEEK_API_KEY")
        if not clusters:
            return BatchOutcome()
        items = []
        for cluster in clusters:
            items.append({
                "id": cluster["event_cluster_id"],
                "title": cluster.get("title", ""),
                "summary": truncate_text(
                    cluster.get("summary", ""), self.max_summary_chars
                ),
                "source": cluster.get("source", ""),
                "source_category": cluster.get("source_category", ""),
                "url": cluster.get("url", ""),
                "published_at": cluster.get("published_at", ""),
            })
        user_content = (
            "以下是本轮待分析的资讯，请严格按 system 提示词逐条输出 JSON 对象 "
            '{"items":[...]}，不要输出 Markdown 或解释文字。'
            "allowed_industries 是允许使用的标准行业名称列表。\n"
            + json.dumps(
                {
                    "allowed_industries": list(self.config.industry_names),
                    "allowed_sectors": list(self.config.sector_names),
                    "items": items,
                },
                ensure_ascii=False,
            )
        )
        messages = [
            {"role": "system", "content": self.config.prompt},
            {"role": "user", "content": user_content},
        ]
        data = self._request(messages)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIError("DeepSeek 响应结构异常") from exc
        if not isinstance(content, str) or not content.strip():
            raise AIError("DeepSeek 返回空内容")
        try:
            parsed = parse_json_loose(content)
        except (ValueError, json.JSONDecodeError) as exc:
            raise AIError("DeepSeek 输出不是有效 JSON") from exc
        if isinstance(parsed, dict):
            raw_items = parsed.get("items")
        elif isinstance(parsed, list):
            raw_items = parsed
        else:
            raw_items = None
        if not isinstance(raw_items, list):
            raise AIError("DeepSeek JSON 缺少 items 数组")
        raw_by_id: dict[str, Any] = {}
        for raw in raw_items:
            if isinstance(raw, dict) and raw.get("id"):
                raw_by_id[str(raw["id"])] = raw
        outcome = BatchOutcome(
            usage=dict(data.get("usage") or {}),
            response_chars=len(content),
        )
        for cluster in clusters:
            cluster_id = str(cluster["event_cluster_id"])
            raw = raw_by_id.get(cluster_id)
            if raw is None:
                outcome.item_errors[cluster_id] = "AI 返回中缺少该条 id"
                continue
            try:
                outcome.analyses[cluster_id] = validate_ai_item(raw, cluster, self.config)
            except ValidationError as exc:
                outcome.item_errors[cluster_id] = str(exc)
        return outcome
