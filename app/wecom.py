from __future__ import annotations

import logging
import os
from typing import Any

import requests

from .config import AppConfig, from_iso
from .fallback import derive_importance_level, importance_number
from .utils import format_bj

LOGGER = logging.getLogger("briefing.wecom")


def _truncate_utf8(text: str, max_bytes: int, suffix: str = "…") -> str:
    if max_bytes <= 0:
        return ""
    if len(text.encode("utf-8")) <= max_bytes:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if len((text[:mid] + suffix).encode("utf-8")) <= max_bytes:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + suffix


def _item_line(index: int, item: dict[str, Any]) -> str:
    direction = item.get("direction") or "中性"
    title = str(item.get("title") or "").strip()
    core_fact = str(item.get("core_fact") or "").strip()
    if not core_fact:
        core_fact = title
    sectors = item.get("sectors") or []
    if not sectors:
        sectors = item.get("industries") or []
    sector_text = "、".join(str(value) for value in sectors[:3]) or "未明确"
    sector_impact = item.get("sector_impact") or item.get("strength") or "中"
    try:
        level = str(item.get("importance_level") or "").upper()
        if level not in ("P0", "P1", "P2", "P3"):
            level = derive_importance_level(importance_number(item.get("importance")))
    except (TypeError, ValueError):
        level = "P2"
    level_names = {"P0": "极其重要", "P1": "很重要", "P2": "重要", "P3": "一般"}
    level_text = f"{level} {level_names.get(level, '')}".strip()
    if level in ("P0", "P1"):
        level_text = f"**{level_text}**"
    relevance = item.get("relevance") or ""
    meta = f"> 方向：**{direction}**｜重要度：{level_text}｜板块影响：{sector_impact}"
    if relevance:
        meta += f"｜相关性：{relevance}"
    meta += f"｜板块：{sector_text}"
    if title:
        return f"{index}. **{title}**\n> {core_fact}\n{meta}"
    return (
        f"{index}. {core_fact}\n"
        f"{meta}"
    )


def build_push_messages(digest: dict[str, Any], config: AppConfig,
                        dashboard_url: str = "") -> list[str]:
    push = config.settings.get("push", {})
    max_bytes = min(int(push.get("max_bytes", 3800)), 4096)
    max_pages = max(1, int(push.get("max_pages", 2)))
    header_reserved = 850
    body_budget = max(1200, max_bytes - header_reserved)
    top_n = max(1, int(config.settings.get("push", {}).get("top_n", 8)))
    items = list(digest.get("items") or [])[:top_n]
    end = from_iso(digest.get("window_end"))
    date_text = format_bj(end, "%Y-%m-%d") if end else ""
    label = digest.get("label") or "财经摘要"
    window_text = ""
    if digest.get("window_start") and digest.get("window_end"):
        window_text = (
            f"{format_bj(digest['window_start'], '%m-%d %H:%M')} ~ "
            f"{format_bj(digest['window_end'], '%m-%d %H:%M')}（北京时间）"
        )
    header = f"### {config.app_name()}｜{label}（{date_text}）"
    if window_text:
        header += f"\n> 覆盖时段：{window_text}"
    footer_lines = []
    if dashboard_url:
        footer_lines.append(f"[查看完整看板]({dashboard_url})")
    else:
        footer_lines.append("完整看板链接尚未配置，请联系看板维护者。")
    footer_lines.append("免责声明：本内容由AI/规则基于公开信息生成，仅供信息参考，不构成投资建议。")
    footer = "\n".join(footer_lines)

    if not items:
        content = f"{header}\n\n本时段暂无新增重要资讯，感谢关注。\n\n{footer}"
        return [_truncate_utf8(content, max_bytes)]

    pages: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    current_bytes = 0
    for index, item in enumerate(items, start=1):
        line = _item_line(index, item)
        line_bytes = len(line.encode("utf-8")) + 2
        if current and current_bytes + line_bytes > body_budget:
            pages.append(current)
            current = []
            current_bytes = 0
        current.append((index, line))
        current_bytes += line_bytes
    if current:
        pages.append(current)

    total_pages_available = len(pages)
    pages = pages[:max_pages]
    omitted = sum(len(page) for page in pages[max_pages:])
    total_pages = len(pages)
    messages: list[str] = []
    for page_index, page in enumerate(pages, start=1):
        body = "\n\n".join(line for _index, line in page)
        note = f"> 第 {page_index}/{total_pages} 页"
        if page_index == total_pages and omitted:
            note += f"；另有 {omitted} 条未展示，请查看看板"
        parts = [header, body, note, footer]
        content = "\n\n".join(parts)
        if len(content.encode("utf-8")) > max_bytes:
            footer_bytes = len((note + "\n\n" + footer).encode("utf-8"))
            body_limit = max_bytes - footer_bytes - len(header.encode("utf-8")) - 6
            body = _truncate_utf8(body, max(200, body_limit))
            content = "\n\n".join([header, body, note, footer])
            content = _truncate_utf8(content, max_bytes)
        messages.append(content)
    return messages


def send_markdown(webhook_url: str, content: str, timeout: float = 15.0,
                  session: requests.Session | None = None) -> tuple[bool, str]:
    own_session = session is None
    session = session or requests.Session()
    try:
        response = session.post(
            webhook_url,
            json={"msgtype": "markdown", "markdown": {"content": content}},
            timeout=timeout,
        )
        if response.status_code >= 400:
            return False, f"企业微信 HTTP {response.status_code}"
        try:
            payload = response.json()
        except ValueError:
            return False, "企业微信返回非 JSON 响应"
        errcode = payload.get("errcode", -1)
        if errcode == 0:
            return True, "ok"
        errmsg = str(payload.get("errmsg") or "")[:160]
        return False, f"企业微信 errcode={errcode} errmsg={errmsg}"
    except requests.RequestException as exc:
        # Never include the request URL: the webhook key is part of it.
        return False, f"企业微信网络错误：{type(exc).__name__}"
    finally:
        if own_session:
            session.close()


def push_digest(digest: dict[str, Any], config: AppConfig,
                webhook_url: str | None = None, dashboard_url: str | None = None,
                logger: logging.Logger | None = None) -> dict[str, Any]:
    log = logger or LOGGER
    webhook_url = (webhook_url or os.getenv("WECOM_WEBHOOK_URL") or "").strip()
    dashboard_url = (
        dashboard_url or os.getenv("DASHBOARD_URL") or os.getenv("PUBLIC_DASHBOARD_URL") or ""
    ).strip()
    if not webhook_url:
        log.info("企业微信推送跳过：未配置 WECOM_WEBHOOK_URL")
        return {"status": "skipped", "reason": "未配置企业微信 Webhook", "pages": 0, "sent": 0}
    messages = build_push_messages(digest, config, dashboard_url)
    timeout = float(config.settings.get("push", {}).get("timeout_seconds", 15))
    sent = 0
    errors: list[str] = []
    for page_index, message in enumerate(messages, start=1):
        ok, message_text = send_markdown(webhook_url, message, timeout)
        if ok:
            sent += 1
            log.info("企业微信推送成功：%s 第 %d/%d 页", digest.get("label"), page_index, len(messages))
        else:
            errors.append(f"第 {page_index} 页：{message_text}")
            log.warning("企业微信推送失败：%s 第 %d/%d 页：%s",
                        digest.get("label"), page_index, len(messages), message_text)
    return {
        "status": "sent" if sent == len(messages) else ("partial" if sent else "failed"),
        "pages": len(messages),
        "sent": sent,
        "errors": errors,
        "dashboard_url": dashboard_url,
    }
