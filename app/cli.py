from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Sequence

from .config import load_config
from .generator import generate_site
from .logging_setup import setup_logging
from .pipeline import run_pipeline
from .storage import Database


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
