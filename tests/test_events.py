from pathlib import Path

from app.config import _load_events


def test_events_keep_supported_importance_levels(tmp_path: Path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "events.yaml").write_text(
        """
events:
  - id: e1
    date: "2027-03-05"
    time: "09:00"
    title: "重要会议"
    importance: extreme
    impact: "影响一"
  - id: e2
    date: "2027-03-06"
    time: "10:00"
    title: "普通数据"
    importance: medium
    impact: "影响二"
  - id: e3
    date: "2027-03-07"
    title: "中文等级"
    importance: 重要
    impact: "影响三"
  - id: e4
    date: "2027-03-08"
    title: "非法等级"
    importance: urgent
    impact: "应被跳过"
""",
        encoding="utf-8",
    )
    events = _load_events(config_dir)
    assert [(e["id"], e["importance"]) for e in events] == [
        ("e1", "extreme"), ("e2", "medium"), ("e3", "high"),
    ]
    assert events[0]["time"] == "09:00"
    assert events[1]["time"] == "10:00"


def test_builtin_event_calendar_contains_verified_extreme_events(tmp_path: Path):
    config_dir = Path(__file__).resolve().parent.parent / "config"
    events = _load_events(config_dir)
    assert len(events) >= 6
    assert {"fed-fomc-2027-01", "cn-npc-2027"} <= {e["id"] for e in events}
    assert all(e["importance"] in {"extreme", "high", "medium", "low"} for e in events)
    assert any(e["importance"] == "medium" for e in events)
