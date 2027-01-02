from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from .config import AppConfig
from .utils import (
    dedupe_preserve_order,
    keyword_hits,
    keyword_occurrences,
    normalize_whitespace,
    truncate_text,
)

DISCLAIMER = "本内容由公开信息聚合生成，部分解读由AI辅助完成，仅供信息参考，不构成投资建议。"
DIRECTIONS = ("利好", "利空", "中性", "混合")
IMPORTANCE_LEVELS = ("P0", "P1", "P2", "P3")
IMPACT_LEVELS = ("P0", "P1", "P2", "P3", "P4", "P5")
IMPACT_LABELS = {
    "P0": "极强", "P1": "很强", "P2": "强", "P3": "中等", "P4": "一般", "P5": "观察",
}
# 板块/个股影响程度使用四档；旧的 strength 字段继续保留并与之同步。
STRENGTHS = ("极强", "强", "中", "弱")
RELEVANCES = ("极高", "高", "中", "低")
CONFIDENCES = ("高", "中", "低")
NO_STOCK_TEXT = "未明确对应个股"
ANALYSIS_VERSION = 2

_IMPACT_TABLE = {
    "P0": {"极强": "P0", "强": "P0", "中": "P1", "弱": "P2"},
    "P1": {"极强": "P1", "强": "P2", "中": "P2", "弱": "P3"},
    "P2": {"极强": "P3", "强": "P3", "中": "P4", "弱": "P4"},
    "P3": {"极强": "P4", "强": "P4", "中": "P5", "弱": "P5"},
}


def derive_importance_level(importance: Any) -> str:
    try:
        value = int(importance)
    except (TypeError, ValueError):
        value = 3
    if value >= 5:
        return "P0"
    if value == 4:
        return "P1"
    if value == 3:
        return "P2"
    return "P3"


def importance_number(level: Any) -> int:
    return {"P0": 5, "P1": 4, "P2": 3, "P3": 2}.get(str(level or "").upper(), 3)


def derive_sector_impact(importance_level: str, strength: Any) -> str:
    old = str(strength or "中")
    if old == "极强":
        return "极强" if importance_level in ("P0", "P1") else "强"
    if old == "强":
        return "极强" if importance_level == "P0" else "强"
    if old == "中":
        return "中"
    if old == "弱":
        return "弱" if importance_level == "P3" else "中"
    return "中"


def derive_relevance(importance_level: str, sector_impact: str, has_stocks: bool) -> str:
    if has_stocks:
        if importance_level in ("P0", "P1") and sector_impact in ("极强", "强"):
            return "极高"
        if sector_impact in ("极强", "强"):
            return "高"
        return "中"
    if importance_level == "P0" and sector_impact in ("极强", "强"):
        return "高"
    if sector_impact in ("极强", "强") or importance_level == "P1":
        return "中"
    return "低"


def derive_stock_impact(has_stocks: bool, sector_impact: str, confidence: str) -> str:
    if not has_stocks:
        return "弱"
    if confidence == "高":
        return "极强" if sector_impact in ("极强", "强") else "强"
    if confidence == "中":
        return sector_impact if sector_impact in ("强", "中") else "中"
    return "弱"


def derive_impact_level(importance_level: str, sector_impact: str) -> str:
    level = importance_level if importance_level in IMPORTANCE_LEVELS else "P2"
    impact = sector_impact if sector_impact in STRENGTHS else "中"
    return _IMPACT_TABLE[level][impact]

# These are listed companies whose names are also commonly used as media or
# platform names. The rule fallback stays conservative and lets the AI decide
# whether they are genuinely the subject of an item.
AMBIGUOUS_STOCK_NAMES = {
    "东方财富", "同花顺", "人民网", "新华网", "大智慧",
    # 这些名称也是高频普通词，规则兜底无法区分“公司”与“行业/名词”，
    # 宁可留给 AI 判断，也不在全文匹配中误标为关联个股。
    "机器人", "新希望", "中国软件", "中国高科", "中国电影",
}
STOCK_NAME_PATTERNS = {
    # “中国银行业”“中国银行间”“中国银行保险”不是上市公司中国银行。
    "中国银行": re.compile(r"中国银行(?!间|保险|业|证券)"),
}
LEGAL_NAME_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司", "股份公司", "集团公司", "集团")
CODE_MENTION_PATTERNS = (
    re.compile(r"(?<![0-9A-Za-z])(\d{6})\.(?:SH|SZ|BJ)(?![A-Za-z])", re.I),
    re.compile(r"(?<![A-Za-z])(?:SH|SZ|BJ)[.:]?(\d{6})(?!\d)", re.I),
    re.compile(r"[（(]\s*(\d{6})(?:\.(?:SH|SZ|BJ))?\s*[）)]", re.I),
    re.compile(r"(?:股票代码|证券代码|代码)\s*[:：]?\s*(\d{6})(?!\d)"),
)
_STOCK_MATCHER_CACHE: dict[tuple[int, int], tuple[Any, dict[str, dict[str, str]], dict[str, dict[str, str]]]] = {}

# 只有真正改变政策/流动性/交易制度的动作词，才把媒体标题提升到最高重要度。
# 像“上交所审核通过”“公司公告”这类常规事项不应因为出现机构名而被判为 5 级。
POLICY_ACTIONS = (
    "降准", "降息", "加息", "LPR", "MLF", "公开市场操作", "印花税", "注册制",
    "强制退市", "暂停上市", "终止上市", "并购重组", "特别国债", "出口管制",
    "tariff", "rate cut", "rate hike", "sanctions", "stimulus",
)


def detect_direction(text: str, keywords: dict[str, Any]) -> str:
    positive_hits = sum(
        min(keyword_occurrences(text, term), 3) * weight
        for terms, weight in (
            (keywords.get("positive", []), 1.0),
            (keywords.get("strong_positive", []), 2.0),
        )
        for term in terms
    )
    negative_hits = sum(
        min(keyword_occurrences(text, term), 3) * weight
        for terms, weight in (
            (keywords.get("negative", []), 1.0),
            (keywords.get("strong_negative", []), 2.0),
        )
        for term in terms
    )
    score = positive_hits - negative_hits
    if positive_hits > 0 and negative_hits > 0:
        if score >= 3:
            return "利好"
        if score <= -3:
            return "利空"
        return "混合"
    if positive_hits > 0:
        return "利好"
    if negative_hits > 0:
        return "利空"
    return "中性"


def detect_strength(text: str, keywords: dict[str, Any], direction: str) -> str:
    if direction == "中性":
        return "弱" if not keyword_hits(text, keywords.get("breaking_keywords", [])) else "中"
    if direction == "利好":
        strong_hits = keyword_hits(text, keywords.get("strong_positive", []))
    elif direction == "利空":
        strong_hits = keyword_hits(text, keywords.get("strong_negative", []))
    else:
        strong_hits = (
            keyword_hits(text, keywords.get("strong_positive", []))
            + keyword_hits(text, keywords.get("strong_negative", []))
        )
    if strong_hits:
        return "强"
    positive = sum(keyword_occurrences(text, term) for term in keywords.get("positive", []))
    negative = sum(keyword_occurrences(text, term) for term in keywords.get("negative", []))
    return "中"


def detect_industries(text: str, config: AppConfig) -> tuple[list[str], list[str], list[str]]:
    scored: list[tuple[float, int, str, list[str]]] = []
    for index, industry in enumerate(config.industries):
        name = str(industry.get("name") or "").strip()
        if not name:
            continue
        score = 0.0
        hits: list[str] = []
        for keyword in industry.get("keywords", []):
            count = keyword_occurrences(text, keyword)
            if count:
                # Longer keywords are more specific and carry more weight.
                score += min(count, 3) * (1.0 + min(len(keyword), 6) / 12.0)
                if keyword not in hits:
                    hits.append(keyword)
        if keyword_occurrences(text, name):
            score += 2.0
            if name not in hits:
                hits.append(name)
        if score > 0:
            scored.append((score, index, name, hits))
    scored.sort(key=lambda item: (-item[0], item[1]))
    selected = [entry for entry in scored[:3]]
    industries = [entry[2] for entry in selected]
    sectors = _detect_sector_tags(text, config, industries)
    if not sectors:
        for _score, _index, name, _hits in selected[:1]:
            industry = config.industry_by_name.get(name) or {}
            sectors = config.canonical_sectors(list(industry.get("sectors", [])))[:3]
    matched_keywords = dedupe_preserve_order(
        keyword for entry in selected for keyword in entry[3]
    )
    return industries, sectors, matched_keywords


def _detect_sector_tags(text: str, config: AppConfig, industries: list[str]) -> list[str]:
    """Score configurable fine-grained sector tags instead of returning all
    sub-sectors of an industry. This is what makes filters like CPO/NPO/MLCC
    meaningful and lets users edit `config/sectors.json` without touching code.
    """
    scored: list[tuple[float, int, str]] = []
    for index, tag in enumerate(config.sector_tags):
        name = str(tag.get("name") or "")
        if not name:
            continue
        score = 0.0
        for keyword in tag.get("keywords", []):
            count = keyword_occurrences(text, keyword)
            if count:
                score += min(count, 3) * (1.0 + min(len(str(keyword)), 8) / 16.0)
        if keyword_occurrences(text, name):
            score += 1.5
        if tag.get("industry") and tag.get("industry") in industries:
            score += 0.25
        if score > 0:
            scored.append((score, index, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [entry[2] for entry in scored[:6]]


def _inside_longer_legal_name(text: str, start: int, end: int) -> bool:
    """Return True when a name match sits inside a longer company legal name.

    Example: “杭州晶华微电子股份有限公司” contains “华微电子”, but that
    substring is part of another company's full name. Rule fallback must not
    turn such a substring into a stock association.
    """
    if start <= 0:
        return False
    if not re.match(r"[\u4e00-\u9fffA-Za-z0-9*]", text[start - 1]):
        return False
    after = text[end:end + 8]
    return any(after.startswith(suffix) for suffix in LEGAL_NAME_SUFFIXES)


def _stock_matcher(config: AppConfig) -> tuple[Any, dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    key = (id(config.stocks), len(config.stocks))
    cached = _STOCK_MATCHER_CACHE.get(key)
    if cached is not None:
        return cached
    name_to_stock: dict[str, dict[str, str]] = {}
    code_to_stock: dict[str, dict[str, str]] = {}
    for stock in config.stocks:
        code = str(stock.get("code") or "").strip()
        name = str(stock.get("name") or "").strip()
        if len(code) == 6 and code.isdigit() and name:
            name_to_stock[name] = stock
            code_to_stock[code] = stock
    names = [
        name for name in name_to_stock
        if len(name) >= 3 and name not in AMBIGUOUS_STOCK_NAMES
    ]
    parts: list[str] = []
    for name in sorted(names, key=len, reverse=True):
        pattern = STOCK_NAME_PATTERNS.get(name)
        parts.append(pattern.pattern if pattern is not None else re.escape(name))
    compiled = re.compile("|".join(parts)) if parts else None
    result = (compiled, name_to_stock, code_to_stock)
    _STOCK_MATCHER_CACHE[key] = result
    return result


def detect_stock_mentions(
    text: str, config: AppConfig, *, include_names: bool = True,
) -> list[dict[str, Any]]:
    compiled, name_to_stock, code_to_stock = _stock_matcher(config)
    found: dict[str, dict[str, Any]] = {}
    # One alternation regex is far faster than scanning the 5,000+ name map
    # once per company. Names are longest-first so longer names win.
    if include_names and compiled is not None:
        for match in compiled.finditer(text):
            name = match.group(0)
            stock = name_to_stock.get(name)
            if not stock:
                continue
            if _inside_longer_legal_name(text, match.start(), match.end()):
                continue
            code = str(stock["code"])
            record = found.get(code)
            if record is None or match.start() < record["position"]:
                found[code] = {
                    "name": name,
                    "code": code,
                    "position": match.start(),
                    "matched_name": True,
                }
    # Numeric codes are accepted only in stock-code contexts (exchange suffix,
    # code label, or brackets), not any random six-digit amount.
    for pattern in CODE_MENTION_PATTERNS:
        for match in pattern.finditer(text):
            code = match.group(1)
            stock = code_to_stock.get(code)
            if stock is None:
                continue
            record = found.get(code)
            if record is None:
                found[code] = {
                    "name": str(stock["name"]),
                    "code": code,
                    "position": match.start(),
                    "matched_name": False,
                }
            else:
                record["position"] = min(record["position"], match.start())
    records = sorted(found.values(), key=lambda item: item["position"])
    return records


def estimate_importance(cluster: dict[str, Any], config: AppConfig) -> int:
    text = f"{cluster.get('title', '')} {cluster.get('summary', '')}"
    keywords = config.keywords
    level = 3
    authority = int(cluster.get("authority") or 0)
    category = str(cluster.get("source_category") or "")
    title = str(cluster.get("title") or "")
    if category == "official" or authority >= 5:
        level = 5
    elif authority >= 4:
        level = 4
    if category == "media" and authority <= 2:
        level = min(level, 3)
    if authority >= 4 and keyword_hits(title, POLICY_ACTIONS):
        level = 5
    if keyword_hits(text, keywords.get("breaking_keywords", [])) and level < 5:
        level += 1
    return max(1, min(5, level))


def clean_summary(cluster: dict[str, Any]) -> str:
    summary = normalize_whitespace(cluster.get("summary") or "")
    summary = re.sub(
        r"^财联社\s*(?:\d{1,2}月\d{1,2}日)?\s*(?:电|讯)[，,]\s*", "", summary
    )
    summary = re.sub(
        r"^(?:证券时报|上海证券报|中国证券报|第一财经|新华社|央视新闻)[^，。:：]{0,12}[，,：:]\s*",
        "", summary,
    )
    return summary.strip()


def _comparable(text: str) -> str:
    return re.sub(r"[\s，。；;、：:！!？?（）()《》【】\"'“”‘’·\-—_]", "", str(text or ""))


def core_fact_repeats_title(core_fact: str, title: str) -> bool:
    """Reject a core_fact that merely copies or trims the headline."""
    fact_norm = _comparable(core_fact)
    title_norm = _comparable(title)
    if not fact_norm or not title_norm:
        return False
    if fact_norm == title_norm:
        return True
    if title_norm in fact_norm:
        remainder = fact_norm.replace(title_norm, "", 1)
        if len(remainder) < 16:
            return True
    return SequenceMatcher(None, fact_norm, title_norm).ratio() >= 0.82


def _strip_title_prefix(text: str, title: str) -> str:
    if not text or not title:
        return text
    text_norm = _comparable(text)
    title_norm = _comparable(title)
    if title_norm and text_norm.startswith(title_norm) and len(text_norm) - len(title_norm) >= 8:
        # Remove through the first punctuation after the headline portion.
        cut = 0
        matched = 0
        for index, char in enumerate(text):
            if _comparable(char):
                matched += 1
            if matched >= len(title_norm):
                cut = index + 1
                break
        if cut:
            rest = text[cut:].lstrip("，,。；;：:、 ")
            if len(_comparable(rest)) >= 8:
                return rest
    return text


def fallback_core_fact(
    cluster: dict[str, Any],
    max_chars: int = 110,
    industries: list[str] | None = None,
    direction: str = "中性",
    sectors: list[str] | None = None,
) -> str:
    """Generate a substantive, non-title-only core fact for rule fallback.

    It includes the most informative sentence available plus an explicit
    impact/uncertainty clause. When the source only says a meeting or notice
    happened, it states that no concrete measure was disclosed instead of
    inventing one.
    """
    title = normalize_whitespace(cluster.get("title") or "")
    summary = clean_summary(cluster)
    fact_source = _strip_title_prefix(summary, title) if summary else ""
    if not fact_source:
        fact_source = title
    fact_source = fact_source.strip(" 。；;")
    # Prefer the first informative sentence; keep a second one only if short.
    sentences = [part.strip() for part in re.split(r"(?<=[。！？!?])", fact_source) if part.strip()]
    fact = ""
    for sentence in sentences:
        candidate = (fact + sentence).strip()
        if fact and len(candidate) > 58:
            break
        fact = candidate
        if len(fact) >= 28:
            break
    fact = fact.rstrip("，,；;：: ")
    if not fact:
        fact = title
    generic = bool(re.search(
        r"(主持召开|召开|举行|发布|印发|公布|通知|意见|办法|会议|部署|审议|学习|调研|会见|讲话|强调|指出)$",
        fact,
    )) or len(_comparable(fact)) < 18 or core_fact_repeats_title(fact, title)
    if generic and len(_comparable(fact)) < 60:
        if not re.search(r"(未披露|待确认|具体措施|具体内容)", fact):
            fact += "，原文未披露具体措施"
    target = "、".join((sectors or [])[:2] or (industries or [])[:2]) or "相关行业"
    if direction == "利好":
        impact = f"对{target}偏利好"
    elif direction == "利空":
        impact = f"对{target}偏利空"
    elif direction == "混合":
        impact = f"对{target}影响分化"
    else:
        impact = f"对{target}影响偏中性"
    tail = f"；{impact}，具体影响幅度待后续验证。"
    if len(fact) + len(tail) < 50:
        fact += "，实际影响仍取决于后续执行与基本面"
    allowed_fact_chars = max(30, max_chars - len(tail) - 1)
    if len(fact) > allowed_fact_chars:
        fact = fact[: allowed_fact_chars - 1].rstrip("，,；;、：: ") + "…"
    core = f"{fact}{tail}"
    if len(core) > max_chars:
        core = core[: max_chars - 1].rstrip("，,；;、：: ") + "…"
    return core


def _fallback_logic(direction: str, industries: list[str], matched_keywords: list[str]) -> str:
    industry_text = "、".join(industries) if industries else "相关"
    keyword_text = "、".join(matched_keywords[:3]) if matched_keywords else "资讯提及的产业变化"
    if direction == "利好":
        return (
            f"资讯释放积极信号，{keyword_text}可能改善{industry_text}相关公司的业务预期或市场情绪。"
            f"若后续政策或订单逐步兑现，{industry_text}产业链相关环节有望受益，但实际影响仍取决于公司基本面。"
        )
    if direction == "利空":
        return (
            f"资讯释放偏负面的信号，可能压制{industry_text}相关公司的盈利预期或市场情绪。"
            f"后续需关注事件是否进一步扩散，以及{industry_text}公司层面的实际业务敞口。"
        )
    if direction == "混合":
        return (
            f"资讯同时包含积极与约束因素，对{industry_text}的影响可能分化。"
            f"后续需关注政策细则、{keyword_text}的落地节奏及公司基本面兑现情况。"
        )
    return (
        f"资讯对{industry_text}的影响方向尚不明确，更多体现为信息更新。"
        f"后续需关注事件进展及是否出现新的政策信号或经营数据验证。"
    )


def _fallback_risks(direction: str) -> str:
    if direction == "利好":
        return "需关注政策落地节奏、市场预期变化及个股基本面不及预期的风险。"
    if direction == "利空":
        return "事件影响可能持续，需关注后续政策对冲、市场情绪修复及公司实际敞口。"
    if direction == "混合":
        return "多空因素并存，需关注事件演变及对相关资产的分化影响。"
    return "事件影响方向尚不明确，需关注后续进展和官方表态。"


def build_rule_analysis(cluster: dict[str, Any], config: AppConfig) -> dict[str, Any]:
    title = cluster.get("title") or ""
    summary = cluster.get("summary") or ""
    text = f"{title} {summary}"
    keywords = config.keywords
    direction = detect_direction(text, keywords)
    strength = detect_strength(text, keywords, direction)
    industries, sectors, matched_keywords = detect_industries(text, config)
    importance = estimate_importance(cluster, config)
    importance_level = derive_importance_level(importance)
    sector_impact = derive_sector_impact(importance_level, strength)
    # Rule fallback is deliberately conservative: company names only count in
    # the title; in the body only explicit stock-code contexts count. The AI
    # path can still analyze a company mentioned only in the body.
    title_records = detect_stock_mentions(title, config)
    seen_codes = {record["code"] for record in title_records}
    stock_records = list(title_records)
    for record in detect_stock_mentions(summary, config, include_names=False):
        if record["code"] not in seen_codes:
            stock_records.append(record)
            seen_codes.add(record["code"])
    stocks = []
    for record in stock_records:
        named_in_title = bool(record["matched_name"]) and record["name"] in title
        stocks.append({
            "name": record["name"],
            "code": record["code"],
            "reason": (
                "资讯标题明确提及该公司，与事件直接相关；"
                "实际影响仍需结合公司业务敞口和基本面判断。"
                if named_in_title else
                "资讯出现该公司的股票代码，与事件直接相关；"
                "实际影响仍需结合公司业务敞口和基本面判断。"
            ),
            "confidence": "中" if record["code"] in {r["code"] for r in title_records} else "低",
        })
    authority = int(cluster.get("authority") or 0)
    if authority >= 5 or cluster.get("source_category") == "official":
        confidence = "高"
    elif authority >= 4:
        confidence = "中"
    else:
        confidence = "低"
    stock_impact = derive_stock_impact(bool(stocks), sector_impact, confidence)
    relevance = derive_relevance(importance_level, sector_impact, bool(stocks))
    driver_source = clean_summary(cluster) or title
    driver_event = driver_source.split("。", 1)[0].strip()
    if len(driver_event) > 72:
        driver_event = driver_event[:71].rstrip("，,；;：: ") + "…"
    core_fact = fallback_core_fact(
        cluster, industries=industries, direction=direction, sectors=sectors,
    )
    return {
        "id": cluster.get("event_cluster_id"),
        "event_cluster_id": cluster.get("event_cluster_id"),
        "title": title,
        "source": cluster.get("source") or "",
        "url": cluster.get("url") or "",
        "published_at": cluster.get("published_at") or "",
        "core_fact": core_fact,
        "importance": importance,
        "importance_level": importance_level,
        "impact_level": derive_impact_level(importance_level, sector_impact),
        "direction": direction,
        "industries": industries,
        "sectors": sectors,
        "stocks": stocks,
        "logic": _fallback_logic(direction, industries, matched_keywords),
        "strength": sector_impact,
        "sector_impact": sector_impact,
        "stock_impact": stock_impact,
        "relevance": relevance,
        "driver_event": driver_event or title,
        "confidence": confidence,
        "risks": _fallback_risks(direction),
        "disclaimer": DISCLAIMER,
        "analysis_mode": "rule",
        "is_degraded": True,
        "analysis_version": ANALYSIS_VERSION,
    }
