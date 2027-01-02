from __future__ import annotations

import json
from datetime import datetime, timezone

from app.schedule import BEIJING_TZ, latest_due_edition, main, refresh_needed


def write_site(path, generated_at):
    data = {"meta": {"generated_at": generated_at}}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_latest_due_edition_handles_beijing_boundaries():
    def bj(day, hour, minute):
        return datetime(2027, 1, day, hour, minute, tzinfo=BEIJING_TZ)

    assert latest_due_edition(bj(2, 7, 59)) == bj(1, 21, 0)
    assert latest_due_edition(bj(2, 8, 0)) == bj(2, 8, 0)
    assert latest_due_edition(bj(2, 8, 59)) == bj(2, 8, 0)
    assert latest_due_edition(bj(2, 11, 59)) == bj(2, 8, 0)
    assert latest_due_edition(bj(2, 12, 0)) == bj(2, 12, 0)
    assert latest_due_edition(bj(2, 17, 59)) == bj(2, 12, 0)
    assert latest_due_edition(bj(2, 18, 0)) == bj(2, 18, 0)
    assert latest_due_edition(bj(2, 20, 59)) == bj(2, 18, 0)
    assert latest_due_edition(bj(2, 21, 0)) == bj(2, 21, 0)
    assert latest_due_edition(bj(2, 23, 59)) == bj(2, 21, 0)
    utc_now = datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc)
    assert latest_due_edition(utc_now) == bj(2, 8, 0)


def test_refresh_needed_skips_only_when_latest_edition_is_fresh(tmp_path):
    data = write_site(tmp_path / "data.json", "2027-01-02T08:02:00+08:00")

    needed, due, generated = refresh_needed(data, datetime(2027, 1, 2, 9, 25, tzinfo=BEIJING_TZ))
    assert needed is False
    assert due == datetime(2027, 1, 2, 8, 0, tzinfo=BEIJING_TZ)
    assert generated == datetime(2027, 1, 2, 8, 2, tzinfo=BEIJING_TZ)

    needed, _, _ = refresh_needed(data, datetime(2027, 1, 2, 11, 59, tzinfo=BEIJING_TZ))
    assert needed is False

    needed, _, _ = refresh_needed(data, datetime(2027, 1, 2, 12, 0, tzinfo=BEIJING_TZ))
    assert needed is True


def test_refresh_needed_detects_missed_four_slots(tmp_path):
    previous_evening = write_site(
        tmp_path / "previous.json", "2027-01-01T21:05:00+08:00"
    )
    needed, due, _ = refresh_needed(
        previous_evening, datetime(2027, 1, 2, 8, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is True
    assert due == datetime(2027, 1, 2, 8, 0, tzinfo=BEIJING_TZ)

    morning = write_site(tmp_path / "morning.json", "2027-01-02T08:03:00+08:00")
    needed, _, _ = refresh_needed(
        morning, datetime(2027, 1, 2, 12, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is True
    noon = write_site(tmp_path / "noon.json", "2027-01-02T12:03:00+08:00")
    needed, _, _ = refresh_needed(
        noon, datetime(2027, 1, 2, 18, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is True
    evening = write_site(tmp_path / "evening.json", "2027-01-02T18:03:00+08:00")
    needed, _, _ = refresh_needed(
        evening, datetime(2027, 1, 2, 21, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is True

    # Before 08:00 the latest due edition is still last evening's edition.
    needed, _, _ = refresh_needed(
        previous_evening, datetime(2027, 1, 2, 7, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is False


def test_refresh_needed_understands_utc_timestamps(tmp_path):
    # 00:02 UTC == 08:02 Beijing.
    data = write_site(tmp_path / "data.json", "2027-01-02T00:02:00Z")
    needed, _, generated = refresh_needed(
        data, datetime(2027, 1, 2, 9, 25, tzinfo=BEIJING_TZ)
    )
    assert needed is False
    assert generated == datetime(2027, 1, 2, 8, 2, tzinfo=BEIJING_TZ)


def test_refresh_needed_fails_open_for_missing_or_invalid_data(tmp_path):
    now = datetime(2027, 1, 2, 9, 25, tzinfo=BEIJING_TZ)
    missing = tmp_path / "missing.json"
    needed, _, generated = refresh_needed(missing, now=now)
    assert needed is True
    assert generated is None

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    needed, _, generated = refresh_needed(corrupt, now=now)
    assert needed is True
    assert generated is None

    no_timestamp = tmp_path / "no-timestamp.json"
    no_timestamp.write_text(json.dumps({"meta": {}}), encoding="utf-8")
    needed, _, generated = refresh_needed(no_timestamp, now=now)
    assert needed is True
    assert generated is None


def test_manual_event_always_runs_even_when_data_is_fresh(tmp_path):
    data = write_site(tmp_path / "data.json", "2027-01-02T15:40:00+08:00")
    needed, _, _ = refresh_needed(
        data,
        now=datetime(2027, 1, 2, 16, 0, tzinfo=BEIJING_TZ),
        event="workflow_dispatch",
    )
    assert needed is True


def test_cli_writes_github_output(tmp_path, capsys):
    data = write_site(tmp_path / "data.json", "2027-01-02T15:40:00+08:00")
    output = tmp_path / "github-output.txt"
    rc = main(
        [
            "--data",
            str(data),
            "--now",
            "2027-01-02T16:00:00+08:00",
            "--github-output",
            str(output),
        ]
    )
    assert rc == 0
    assert output.read_text(encoding="utf-8") == "should_run=false\n"
    assert "跳过" in capsys.readouterr().out

    manual_output = tmp_path / "manual-output.txt"
    rc = main(
        [
            "--data",
            str(data),
            "--event",
            "workflow_dispatch",
            "--now",
            "2027-01-02T16:00:00+08:00",
            "--github-output",
            str(manual_output),
        ]
    )
    assert rc == 0
    assert manual_output.read_text(encoding="utf-8") == "should_run=true\n"
