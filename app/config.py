from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
BEIJING_TZ = ZoneInfo("Asia/Shanghai")
CONFIG_LOGGER = logging.getLogger("briefing.config")

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover - depends on deployment environment
    yaml = None


def now_beijing() -> datetime:
    return datetime.now(BEIJING_TZ)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BEIJING_TZ)
    return dt.astimezone(BEIJING_TZ).isoformat(timespec="seconds")


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BEIJING_TZ)
    return dt.astimezone(BEIJING_TZ)


def read_json_file(path: Path, default: Any = None) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 配置文件格式错误：{path}（{exc}）") from exc


def load_env_file(path: Path) -> None:
    """Load a simple KEY=VALUE .env file without overriding real environment vars."""
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Paths:
    root: Path
    config_dir: Path
    data_dir: Path
    site_dir: Path
    web_dir: Path
    db_path: Path
    log_dir: Path


def get_paths(root: str | Path | None = None) -> Paths:
    root_path = Path(root or os.getenv("APP_ROOT") or ROOT).resolve()
    config_dir = Path(os.getenv("APP_CONFIG_DIR") or (root_path / "config"))
    data_dir = Path(os.getenv("APP_DATA_DIR") or (root_path / "data"))
    site_dir = Path(os.getenv("APP_SITE_DIR") or (root_path / "site"))
    web_dir = Path(os.getenv("APP_WEB_DIR") or (root_path / "web"))
    db_path = Path(os.getenv("APP_DB_PATH") or (data_dir / "news.db"))
    return Paths(
        root=root_path,
        config_dir=config_dir,
        data_dir=data_dir,
        site_dir=site_dir,
        web_dir=web_dir,
        db_path=db_path,
        log_dir=data_dir / "logs",
    )


@dataclass
class AppConfig:
    paths: Paths
    settings: dict[str, Any]
    sources: list[dict[str, Any]]
    keywords: dict[str, Any]
    industries: list[dict[str, Any]]
    prompt: str
    stocks: list[dict[str, str]] = field(default_factory=list)
    sector_tags: list[dict[str, Any]] = field(default_factory=list)
    filter_rules: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    @property
    def industry_names(self) -> list[str]:
        return [item["name"] for item in self.industries]

    @property
    def industry_by_name(self) -> dict[str, dict[str, Any]]:
        return {item["name"]: item for item in self.industries}

    def enabled_sources(self) -> list[dict[str, Any]]:
        return [source for source in self.sources if source.get("enabled", True)]

    def source_map(self) -> dict[str, dict[str, Any]]:
        return {source["id"]: source for source in self.sources}

    def app_name(self) -> str:
        return str(self.settings.get("app_name", "A股财经情报看板"))

    @property
    def sector_names(self) -> list[str]:
        return [str(item["name"]) for item in self.sector_tags]

    @property
    def sector_alias_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for item in self.sector_tags:
            name = str(item["name"])
            mapping[name] = name
            for alias in item.get("aliases", []):
                mapping[str(alias)] = name
        return mapping

    @property
    def sector_by_name(self) -> dict[str, dict[str, Any]]:
        return {str(item["name"]): item for item in self.sector_tags}

    def canonical_sectors(self, values: list[Any]) -> list[str]:
        """Resolve aliases and keep only configured, de-duplicated sector tags."""
        aliases = self.sector_alias_map
        result: list[str] = []
        for raw in values:
            value = str(raw or "").strip()
            canonical = aliases.get(value, value if value in self.sector_names else "")
            if canonical and canonical not in result:
                result.append(canonical)
        return result


def _merge_sector_tags(
    sectors_doc: dict[str, Any], industries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge editable fine-grained sectors with legacy industry sub-sectors.

    `config/sectors.json` is the primary place for fine tags. Existing
    `industries.json` sectors are automatically available too, except when a
    name is already configured as an alias of a canonical tag (for example
    存储芯片 -> 存储), which prevents duplicate filter chips.
    """
    tags: list[dict[str, Any]] = []
    by_name: dict[str, dict[str, Any]] = {}
    alias_to_name: dict[str, str] = {}
    for raw in sectors_doc.get("sectors", []):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name or name in by_name:
            continue
        aliases = []
        for alias in raw.get("aliases", []):
            value = str(alias or "").strip()
            if value and value not in aliases and value != name:
                aliases.append(value)
        keywords = [str(value).strip() for value in raw.get("keywords", []) if str(value).strip()]
        if name not in keywords:
            keywords.insert(0, name)
        entry = {
            "name": name,
            "aliases": aliases,
            "keywords": keywords,
            "industry": str(raw.get("industry") or ""),
        }
        tags.append(entry)
        by_name[name] = entry
        alias_to_name[name] = name
        for alias in aliases:
            alias_to_name.setdefault(alias, name)
    for industry in industries:
        industry_name = str(industry.get("name") or "")
        for raw_sector in industry.get("sectors", []):
            value = str(raw_sector or "").strip()
            if not value:
                continue
            canonical = alias_to_name.get(value, value)
            if canonical in by_name:
                continue
            entry = {
                "name": canonical,
                "aliases": [] if canonical == value else [value],
                "keywords": [value] if canonical == value else [canonical, value],
                "industry": industry_name,
            }
            tags.append(entry)
            by_name[canonical] = entry
            alias_to_name[canonical] = canonical
            if canonical != value:
                alias_to_name[value] = canonical
    return tags


def _load_events(config_dir: Path) -> list[dict[str, Any]]:
    """Load config/events.yaml defensively.

    A typo in the optional event calendar must not blank the dashboard, so bad
    entries are skipped with a warning. Supported importance values are
    extreme / high / medium / low; only extreme entries get the strongest
    highlight in the calendar.
    """
    path = config_dir / "events.yaml"
    if not path.exists() or yaml is None:
        if not path.exists():
            return []
        CONFIG_LOGGER.warning("未安装 PyYAML，暂时忽略 events.yaml")
        return []
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # noqa: BLE001 - optional config must fail open
        CONFIG_LOGGER.warning("events.yaml 解析失败，本次忽略事件日历：%s", type(exc).__name__)
        return []
    raw_events = document.get("events", []) if isinstance(document, dict) else []
    if not isinstance(raw_events, list):
        CONFIG_LOGGER.warning("events.yaml 的 events 必须是列表，本次忽略事件日历")
        return []
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_events):
        if not isinstance(raw, dict):
            continue
        raw_importance = str(raw.get("importance") or "").strip().lower()
        importance = {
            "极其重要": "extreme", "重要": "high", "中等": "medium", "一般": "low",
        }.get(raw_importance, raw_importance)
        if importance not in ("extreme", "high", "medium", "low"):
            CONFIG_LOGGER.warning("events.yaml 第 %d 条 importance 非法，已跳过", index + 1)
            continue
        date_text = str(raw.get("date") or "").strip()
        time_text = str(raw.get("time") or "").strip()
        title = str(raw.get("title") or "").strip()
        impact = str(raw.get("impact") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text) or not title or not impact:
            CONFIG_LOGGER.warning("events.yaml 第 %d 条缺少 date/title/impact 或日期格式错误，已跳过", index + 1)
            continue
        if time_text and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_text):
            CONFIG_LOGGER.warning("events.yaml 第 %d 条 time 格式错误，已清空时间", index + 1)
            time_text = ""
        event_id = str(raw.get("id") or f"event-{date_text}-{index + 1}").strip()
        if event_id in seen:
            continue
        seen.add(event_id)
        result.append({
            "id": event_id,
            "date": date_text,
            "time": time_text,
            "title": title[:80],
            "impact": impact[:240],
            "importance": importance,
        })
    result.sort(key=lambda item: (item["date"], item["time"] or "99:99", item["title"]))
    return result


def load_config(root: str | Path | None = None, data_dir: str | Path | None = None,
                site_dir: str | Path | None = None) -> AppConfig:
    paths = get_paths(root)
    load_env_file(paths.root / ".env")
    if data_dir is not None:
        paths = Paths(
            root=paths.root,
            config_dir=paths.config_dir,
            data_dir=Path(data_dir),
            site_dir=Path(site_dir) if site_dir is not None else paths.site_dir,
            web_dir=paths.web_dir,
            db_path=Path(data_dir) / "news.db",
            log_dir=Path(data_dir) / "logs",
        )
    elif site_dir is not None:
        paths = Paths(
            root=paths.root,
            config_dir=paths.config_dir,
            data_dir=paths.data_dir,
            site_dir=Path(site_dir),
            web_dir=paths.web_dir,
            db_path=paths.db_path,
            log_dir=paths.log_dir,
        )
    settings = read_json_file(paths.config_dir / "settings.json", {})
    sources_doc = read_json_file(paths.config_dir / "sources.json", {})
    keywords = read_json_file(paths.config_dir / "keywords.json", {})
    industries_doc = read_json_file(paths.config_dir / "industries.json", {})
    sectors_doc = read_json_file(paths.config_dir / "sectors.json", {"sectors": []})
    filter_rules = read_json_file(paths.config_dir / "filter_rules.json", {})
    stock_doc = read_json_file(paths.config_dir / "stock_map.json", {"stocks": []})
    prompt_path = paths.config_dir / "prompt.txt"
    prompt = prompt_path.read_text(encoding="utf-8").strip() if prompt_path.exists() else ""
    if not settings:
        raise ValueError(f"缺少或无法读取配置文件：{paths.config_dir / 'settings.json'}")
    industries = list(industries_doc.get("industries", []))
    return AppConfig(
        paths=paths,
        settings=settings,
        sources=list(sources_doc.get("sources", [])),
        keywords=keywords,
        industries=industries,
        prompt=prompt,
        stocks=list(stock_doc.get("stocks", [])),
        sector_tags=_merge_sector_tags(sectors_doc, industries),
        filter_rules=filter_rules if isinstance(filter_rules, dict) else {},
        events=_load_events(paths.config_dir),
    )
