from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
BEIJING_TZ = ZoneInfo("Asia/Shanghai")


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
    stock_doc = read_json_file(paths.config_dir / "stock_map.json", {"stocks": []})
    prompt_path = paths.config_dir / "prompt.txt"
    prompt = prompt_path.read_text(encoding="utf-8").strip() if prompt_path.exists() else ""
    if not settings:
        raise ValueError(f"缺少或无法读取配置文件：{paths.config_dir / 'settings.json'}")
    return AppConfig(
        paths=paths,
        settings=settings,
        sources=list(sources_doc.get("sources", [])),
        keywords=keywords,
        industries=list(industries_doc.get("industries", [])),
        prompt=prompt,
        stocks=list(stock_doc.get("stocks", [])),
    )
