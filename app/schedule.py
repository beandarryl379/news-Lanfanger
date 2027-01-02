from __future__ import annotations

import argparse
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Sequence


# Keep this module dependency-free: GitHub Actions runs it before `pip install`.
BEIJING_TZ = timezone(timedelta(hours=8))
EDITION_HOURS = (8, 12, 18, 21)


def parse_datetime(value: str | datetime) -> datetime:
    """Parse an ISO timestamp and normalize it to Beijing time."""
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=BEIJING_TZ)
    return parsed.astimezone(BEIJING_TZ)


def latest_due_edition(now: datetime | None = None) -> datetime:
    """Return the newest scheduled slot (08:00/12:00/18:00/21:00 Beijing) already due."""
    current = parse_datetime(now or datetime.now(BEIJING_TZ))
    day = current.date()
    for hour in reversed(EDITION_HOURS):
        candidate = datetime.combine(day, time(hour, 0), tzinfo=BEIJING_TZ)
        if current >= candidate:
            return candidate
    previous_day = day - timedelta(days=1)
    return datetime.combine(previous_day, time(EDITION_HOURS[-1], 0), tzinfo=BEIJING_TZ)


def refresh_needed(
    data_path: str | Path,
    now: datetime | None = None,
    event: str = "schedule",
) -> tuple[bool, datetime, datetime | None]:
    """Decide whether this run should refresh the dashboard.

    Manual triggers always run. Scheduled fallback checks only refresh when the
    latest due edition has not been generated yet, which avoids duplicate AI
    calls, duplicate pushes and duplicate commits when the primary schedule was
    on time.
    """
    current = parse_datetime(now or datetime.now(BEIJING_TZ))
    due = latest_due_edition(current)
    generated_at: datetime | None = None
    try:
        payload = json.loads(Path(data_path).read_text(encoding="utf-8"))
        raw_generated = payload.get("meta", {}).get("generated_at")
        generated_at = parse_datetime(raw_generated)
    except (OSError, ValueError, TypeError, AttributeError):
        # A missing or unreadable data file must never prevent a refresh.
        generated_at = None

    if event != "schedule":
        return True, due, generated_at
    if generated_at is None:
        return True, due, None
    return generated_at < due, due, generated_at


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="判断定时任务是否仍需生成最新四时段看板（已更新则跳过，用于错峰补跑）。"
    )
    parser.add_argument("--data", default="site/data.json", help="看板静态数据文件")
    parser.add_argument("--event", default="schedule", help="GitHub 事件名；非 schedule 一律运行")
    parser.add_argument("--now", default=None, help="用于测试的北京时间 ISO 时间")
    parser.add_argument("--github-output", default=None, help="写入 should_run 的 GitHub 输出文件")
    args = parser.parse_args(argv)

    now = parse_datetime(args.now) if args.now else datetime.now(BEIJING_TZ)
    needed, due, generated_at = refresh_needed(args.data, now=now, event=args.event)
    generated_text = generated_at.isoformat() if generated_at else "无有效数据"
    print(
        f"现在：{now.isoformat()}；最近应更新档期：{due.isoformat()}；"
        f"当前看板数据：{generated_text}；本次运行：{'是' if needed else '否（已是最新，跳过）'}"
    )
    if args.github_output:
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"should_run={'true' if needed else 'false'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
