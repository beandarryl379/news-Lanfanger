from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import AppConfig, load_config, now_beijing, to_iso
from .generator import _public_error
from .storage import Database


def _json_list(value: str | None) -> list[dict[str, Any]]:
    try:
        data = json.loads(value or "[]")
    except json.JSONDecodeError:
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def _public_sources(value: str | None) -> list[dict[str, Any]]:
    allowed = {"id", "name", "category", "status", "fetched", "kept", "skipped_old",
               "skipped_global", "error", "duration_ms", "last_success_at", "last_attempt_at"}
    result: list[dict[str, Any]] = []
    for entry in _json_list(value):
        item = {key: entry.get(key) for key in allowed if key in entry}
        if item.get("error"):
            item["error"] = _public_error(item["error"])
        result.append(item)
    return result


def create_app(config: AppConfig | None = None) -> FastAPI:
    config = config or load_config()
    db = Database(config.paths.db_path)
    data_file = config.paths.site_dir / "data.json"
    app = FastAPI(
        title="A股财经情报看板 API",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET", "HEAD"],
        allow_headers=["*"],
    )

    @app.get("/api/health", summary="只读健康检查")
    def health() -> dict[str, Any]:
        meta = db.get_meta()
        runs = db.get_runs(limit=1)
        data_exists = data_file.exists()
        return {
            "status": "ok" if data_exists else "unavailable",
            "checked_at": to_iso(now_beijing()),
            "data_generated": data_exists,
            "last_run_status": meta.get("last_run_status", ""),
            "last_success_at": meta.get("last_success_at", ""),
            "last_fetch_at": meta.get("last_fetch_at", ""),
            "last_push_at": meta.get("last_push_at", ""),
            "last_push_status": meta.get("last_push_status", ""),
            "total_articles": db.count_articles(),
            "total_events": db.count_events(),
            "last_run": runs[0] if runs else None,
            "ai_enabled": meta.get("ai_enabled", "false") == "true",
        }

    @app.get("/api/data", summary="看板静态数据（只读）")
    def data() -> FileResponse | JSONResponse:
        if not data_file.exists():
            return JSONResponse(
                status_code=503,
                content={"detail": "看板数据尚未生成，请先运行一次流水线。"},
            )
        return FileResponse(
            data_file,
            media_type="application/json; charset=utf-8",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @app.get("/api/sources", summary="信源状态（只含公开字段）")
    def sources() -> dict[str, Any]:
        meta = db.get_meta()
        return {"updated_at": meta.get("last_success_at", ""),
                "sources": _public_sources(meta.get("sources_json"))}

    @app.get("/api/runs", summary="最近运行日志摘要")
    def runs(limit: int = Query(10, ge=1, le=50)) -> dict[str, Any]:
        return {"runs": db.get_runs(limit=limit)}

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse | JSONResponse:
        index_file = config.paths.site_dir / "index.html"
        if not index_file.exists():
            return JSONResponse(
                status_code=503,
                content={"detail": "静态看板尚未生成，请先运行 python -m app.cli run --mode full。"},
            )
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    if config.paths.site_dir.exists():
        app.mount("/", StaticFiles(directory=str(config.paths.site_dir), html=True), name="site")

    return app


def __getattr__(name: str):
    if name == "app":
        return create_app()
    raise AttributeError(name)
