"""Build config/stock_map.json from Sina Finance's public A-share list.

Usage:
    python scripts/build_stock_map.py

The map is only used to validate company names / stock codes that already appear
in news text. It is not a recommendation list.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "config" / "stock_map.json"
BASE = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php"
ENDPOINT = BASE + "/Market_Center.getHQNodeData"
COUNT_ENDPOINT = BASE + "/Market_Center.getHQNodeStockCount"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://finance.sina.com.cn/",
}


def clean_name(raw: str) -> str:
    name = re.sub(r"\s+", "", str(raw or ""))
    name = re.sub(r"^[NC](?=[\u4e00-\u9fffA-Za-z])", "", name)
    name = re.sub(r"-(?:UWD|UW|WD|U|W)$", "", name)
    return name.strip()


def market_for(code: str) -> str:
    if code.startswith(("6", "9")):
        return "SH"
    if code.startswith(("0", "3")):
        return "SZ"
    return "BJ"


def fetch_page(session: requests.Session, page: int, page_size: int = 100) -> dict:
    params = {
        "page": page, "num": min(page_size, 80), "sort": "symbol", "asc": 1,
        "node": "hs_a", "symbol": "", "_s_r_a": "page",
    }
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            response = session.get(ENDPOINT, params=params, headers=HEADERS, timeout=25)
            response.raise_for_status()
            response.encoding = "utf-8"
            payload = response.json()
            if not isinstance(payload, list):
                raise ValueError("unexpected Sina payload")
            return payload
        except Exception as exc:  # noqa: BLE001 - retry network errors
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"page {page} failed: {last_error}")


def main() -> int:
    session = requests.Session()
    response = session.get(COUNT_ENDPOINT, params={"node": "hs_a"}, headers=HEADERS, timeout=25)
    response.raise_for_status()
    total = int(response.text.strip().strip('"'))
    page_size = 80
    pages = (total + page_size - 1) // page_size
    print(f"total={total}, pages={pages}", flush=True)
    items: list[dict] = []
    for page in range(1, pages + 1):
        batch = fetch_page(session, page, page_size)
        if not batch:
            print(f"page {page} empty, stop", flush=True)
            break
        items.extend(batch)
        if page % 10 == 0:
            print(f"fetched {len(items)}", flush=True)
        time.sleep(0.08)
    stocks: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in items:
        code = str(entry.get("code") or "").strip()
        raw_name = str(entry.get("name") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or not raw_name:
            continue
        if code in seen:
            continue
        seen.add(code)
        stocks.append({"code": code, "name": clean_name(raw_name), "market": market_for(code)})
    stocks.sort(key=lambda item: item["code"])
    duplicates: dict[str, list[str]] = {}
    for item in stocks:
        duplicates.setdefault(item["name"], []).append(item["code"])
    duplicate_map = {name: codes for name, codes in duplicates.items() if len(codes) > 1}
    doc = {
        "generated_from": "新浪财经公开 A 股列表接口",
        "source_url": ENDPOINT,
        "total": len(stocks),
        "duplicate_names": duplicate_map,
        "stocks": stocks,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved {len(stocks)} stocks to {OUT}; duplicate names: {len(duplicate_map)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
