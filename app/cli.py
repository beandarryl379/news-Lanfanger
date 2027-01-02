from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Sequence

from .config import load_config, now_beijing
from .generator import build_public_data, generate_site
from .logging_setup import setup_logging
from .pipeline import run_pipeline
from .storage import Database
from .wecom import build_push_messages


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="A股财经情报看板：抓取、AI 解读、生成静态看板与微信推送。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=None, help="项目根目录（默认自动定位）")
        p.add_argument("--data-dir", default=None, help="数据目录（默认 data）")
        p.add_argument("--site-dir", default=None, help="静态站点输出目录（默认 site）")
        p.add_argument("--verbose", action="store_true", help="输出调试日志")

    run = sub.add_parser("run", help="运行一次采集→去重→AI→看板→推送流水线")
    add_common(run)
    run.add_argument("--mode", choices=["auto", "full"], default="auto",
                     help="auto 按早晚报窗口；full 手动全量（最新摘要覆盖 30 天）")
    run.add_argument("--trigger", choices=["manual", "schedule"], default="manual",
                     help="schedule=定时任务（默认推送）；manual=手动")
    run.add_argument("--push", dest="push_policy", choices=["auto", "always", "never"],
                     default="auto", help="auto=仅定时任务推送；always=本次推送；never=不推送")
    run.add_argument("--no-ai", action="store_true", help="跳过 DeepSeek，全部使用规则摘要（仍保留已有 AI 缓存）")

    serve = sub.add_parser("serve", help="启动本地只读 API 与看板预览")
    add_common(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    gen = sub.add_parser("generate", help="仅用现有 SQLite 数据重新生成静态看板")
    add_common(gen)
    gen.add_argument("--mode", choices=["auto", "full"], default="full")

    preview = sub.add_parser("preview-push", help="仅生成企业微信推送预览，不发送、不需要 Webhook")
    add_common(preview)
    preview.add_argument("--mode", choices=["daily", "latest", "slot", "full"], default="daily",
                         help="daily=每日总结（默认，21:00 自动推送使用）；latest=最近 24 小时；slot=当前时段；full=全量精选")
    preview.add_argument("--format", choices=["markdown", "json"], default="markdown")
    preview.add_argument("--output", default=None, help="可选：将预览写入文件")
    preview.add_argument("--dashboard-url", default=None, help="可选：覆盖看板链接")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(root=args.root, data_dir=args.data_dir, site_dir=args.site_dir)
    except Exception as exc:  # noqa: BLE001
        print(f"配置加载失败：{exc}", file=sys.stderr)
        return 2
    level = logging.DEBUG if getattr(args, "verbose", False) else logging.INFO
    log = setup_logging(config.paths.log_dir, level)

    if args.command == "run":
        result = run_pipeline(
            config=config, mode=args.mode, trigger=args.trigger,
            push_policy=args.push_policy, use_ai=not args.no_ai, logger=log,
        )
        summary = {key: value for key, value in result.items() if key != "stats"}
        summary["stats"] = {
            key: value for key, value in result.get("stats", {}).items()
            if key != "source_results"
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 1 if result.get("status") == "failed" else 0

    if args.command == "generate":
        db = Database(config.paths.db_path)
        payload = generate_site(config, db, mode=args.mode)
        meta = payload["meta"]
        print(f"已生成：{config.paths.site_dir}（{meta['total_analyses']} 条解读，AI {meta['ai_count']} 条 / 规则 {meta['rule_count']} 条）")
        return 0

    if args.command == "preview-push":
        db = Database(config.paths.db_path)
        analyses = db.get_public_analyses(limit=3000)
        payload = build_public_data(
            config, analyses, db.get_meta(), now_beijing(),
            mode="full" if args.mode == "full" else "auto",
        )
        digest = payload["digests"][args.mode]
        dashboard_url = (
            args.dashboard_url
            or os.getenv("DASHBOARD_URL")
            or os.getenv("PUBLIC_DASHBOARD_URL")
            or (payload.get("meta") or {}).get("dashboard_url")
            or ""
        ).strip()
        messages = build_push_messages(digest, config, dashboard_url)
        preview_payload = {
            "digest_type": args.mode,
            "label": digest.get("label") or "",
            "window_start": digest.get("window_start") or "",
            "window_end": digest.get("window_end") or "",
            "pages": len(messages),
            "messages": messages,
            "webhook_configured": bool(os.getenv("WECOM_WEBHOOK_URL")),
        }
        if args.format == "json":
            text = json.dumps(preview_payload, ensure_ascii=False, indent=2)
        else:
            text = "\n\n---\n\n".join(messages)
        if args.output:
            output_path = Path(args.output)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(text + "\n", encoding="utf-8")
            print(f"已写入推送预览：{output_path}（{len(messages)} 页，模式 {args.mode}）")
        else:
            print(text)
        return 0

    if args.command == "serve":
        import uvicorn
        from .api import create_app

        db = Database(config.paths.db_path)
        if not (config.paths.site_dir / "data.json").exists():
            generate_site(config, db, mode="full")
        app = create_app(config)
        print(f"本地预览：http://{args.host}:{args.port}/  （API 文档：/api/docs）")
        uvicorn.run(app, host=args.host, port=args.port, log_level="debug" if args.verbose else "info")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
