from __future__ import annotations

import hashlib
import html as html_lib
import json
import math
import os
import re
import tempfile
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .config import BEIJING_TZ, now_beijing, to_iso

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "spm", "from", "isappinstalled", "share_token", "share_source", "ivk_sa",
    "fbclid", "gclid", "mc_cid", "mc_eid",
}


def sha1_text(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize_whitespace(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = text.replace("\u3000", " ").replace("\xa0", " ").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def clean_html(raw: str | None) -> str:
    if not raw:
        return ""
    raw = html_lib.unescape(str(raw))
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "form", "button", "svg"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = html_lib.unescape(text)
    return normalize_whitespace(text).replace("\n", " ")


def truncate_text(text: str, max_chars: int, suffix: str = "") -> str:
    text = normalize_whitespace(text).replace("\n", " ")
    if max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text
    limit = max(0, max_chars - len(suffix))
    return text[:limit].rstrip("，,。；;、：: ") + suffix


_TITLE_BOILERPLATE_PATTERNS = [
    re.compile(r"^(?:【[^】]{1,30}】)\s*"),
    re.compile(r"^(?:财联社|证券时报|上海证券报|中国证券报|第一财经|新华社|央视新闻|每日经济新闻|e公司|智通财经)[^，。:：]{0,10}(?:电|讯|消息)?[，,：:]\s*"),
    re.compile(r"^(?:突发|重磅|刚刚|快讯|最新|独家|紧急|官宣|确认|定了|深夜)[!！,，:：|｜\s]+"),
    re.compile(r"^(?:breaking|urgent|update|just in|exclusive|alert)[\s:：\-|]+", re.I),
]


def normalize_title_for_similarity(title: str) -> str:
    text = unicodedata.normalize("NFKC", str(title or "")).casefold()
    for pattern in _TITLE_BOILERPLATE_PATTERNS[:2] + _TITLE_BOILERPLATE_PATTERNS[3:]:
        text = pattern.sub("", text).strip()
    text = re.sub(r"[\W_]+", "", text, flags=re.UNICODE)
    return text


def bigrams(text: str) -> set[str]:
    if not text:
        return set()
    if len(text) == 1:
        return {text}
    return {text[i:i + 2] for i in range(len(text) - 1)}


def title_similarity(title_a: str, title_b: str) -> float:
    a = normalize_title_for_similarity(title_a)
    b = normalize_title_for_similarity(title_b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ga, gb = bigrams(a), bigrams(b)
    union = ga | gb
    jaccard = len(ga & gb) / len(union) if union else 0.0
    ratio = SequenceMatcher(None, a, b).ratio()
    score = 0.6 * jaccard + 0.4 * ratio
    shorter, longer = sorted((a, b), key=len)
    if len(shorter) >= 8 and shorter in longer:
        score = max(score, 0.86)
    return round(score, 4)


def normalize_url(url: str) -> str:
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return str(url or "").strip()
    scheme = (parts.scheme or "https").lower()
    if scheme == "http":
        scheme = "https"
    netloc = parts.netloc.lower()
    if netloc.endswith(":80"):
        netloc = netloc[:-3]
    if netloc.endswith(":443"):
        netloc = netloc[:-4]
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in TRACKING_PARAMS and not key.lower().startswith("utm_")
    ]
    query.sort()
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def article_id_from_url(url: str) -> str:
    return sha1_text(normalize_url(url))[:16]


def cluster_id_from_article(article_id: str) -> str:
    return "evt-" + article_id[:12]


def keyword_occurrences(text: str, term: str) -> int:
    """Count a keyword; ASCII tokens use word-ish boundaries to avoid false positives."""
    if not term or not text:
        return 0
    haystack = unicodedata.normalize("NFKC", text).casefold()
    needle = unicodedata.normalize("NFKC", term).casefold().strip()
    if not needle:
        return 0
    if re.search(r"[a-z0-9]", needle):
        pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
        return len(re.findall(pattern, haystack))
    return haystack.count(needle)


def keyword_hits(text: str, terms: Iterable[str]) -> list[str]:
    return [term for term in terms if keyword_occurrences(text, term) > 0]


def count_keyword_score(text: str, weighted_terms: Iterable[tuple[str, float]]) -> float:
    total = 0.0
    for term, weight in weighted_terms:
        count = keyword_occurrences(text, term)
        if count:
            total += min(count, 3) * weight
    return total


def dedupe_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def atomic_write_text(path: Path | str, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def atomic_write_json(path: Path | str, value: Any) -> None:
    atomic_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def to_unix(value: str | datetime | None) -> int:
    if isinstance(value, datetime):
        dt = value
    elif value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return 0
    else:
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BEIJING_TZ)
    return int(dt.timestamp())


def from_unix_iso(ts: int | float) -> str:
    return to_iso(datetime.fromtimestamp(int(ts), BEIJING_TZ))


def parse_datetime_text(value: str | None, now: datetime | None = None) -> datetime | None:
    """Best-effort parser for Chinese/English page and RSS timestamps."""
    if not value:
        return None
    now = (now or now_beijing()).astimezone(BEIJING_TZ)
    text = normalize_whitespace(str(value))
    if not text:
        return None
    # ISO / RFC 822
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return _ensure_bj(dt)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S",
                "%Y/%m/%d %H:%M", "%Y.%m.%d %H:%M", "%Y年%m月%d日 %H:%M:%S",
                "%Y年%m月%d日 %H:%M", "%Y-%m-%d", "%Y/%m/%d", "%Y年%m月%d日",
                "%m-%d %H:%M", "%m/%d %H:%M"):
        try:
            dt = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if fmt in ("%m-%d %H:%M", "%m/%d %H:%M"):
            dt = dt.replace(year=now.year)
            if dt.replace(tzinfo=BEIJING_TZ) > now + timedelta(days=1):
                dt = dt.replace(year=now.year - 1)
        return _ensure_bj(dt)
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(text)
        if dt is not None:
            return _ensure_bj(dt)
    except (TypeError, ValueError, IndexError, OverflowError):
        pass
    match = re.search(r"(\d+)\s*(分钟|小时|天)前", text)
    if match:
        amount = int(match.group(1))
        unit = match.group(2)
        delta = {"分钟": timedelta(minutes=amount), "小时": timedelta(hours=amount),
                 "天": timedelta(days=amount)}[unit]
        return now - delta
    match = re.search(r"昨天\s*(\d{1,2}):(\d{2})", text)
    if match:
        base = (now - timedelta(days=1)).replace(hour=int(match.group(1)), minute=int(match.group(2)),
                                                  second=0, microsecond=0)
        return base
    match = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", text)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if dt > now + timedelta(minutes=30):
                dt -= timedelta(days=1)
            return dt
    return None


def _ensure_bj(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BEIJING_TZ)
    return dt.astimezone(BEIJING_TZ)


def format_bj(dt: datetime | str | None, fmt: str = "%m-%d %H:%M") -> str:
    if not dt:
        return ""
    if isinstance(dt, str):
        from .config import from_iso
        dt = from_iso(dt)
    if not dt:
        return ""
    return dt.astimezone(BEIJING_TZ).strftime(fmt)


def parse_json_loose(content: str) -> Any:
    """Parse JSON that may be wrapped in Markdown fences or surrounded by prose."""
    if not content:
        raise ValueError("empty content")
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start:end + 1])
    raise ValueError("response is not valid JSON")


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        if math.isnan(result) or math.isinf(result):
            return default
        return result
    except (TypeError, ValueError):
        return default
