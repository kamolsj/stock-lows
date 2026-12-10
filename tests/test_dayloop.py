import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from stocklows.dayloop import next_quarter, run_day

ET = ZoneInfo("America/New_York")
WED = datetime(2026, 12, 9, tzinfo=ET)          # normal session 9:30-16:00 ET on both exchanges


class Clock:
    def __init__(self, start):
        self.t = start.astimezone(timezone.utc)
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, secs):
        assert secs >= 0
        self.slept.append(secs)
        self.t += timedelta(seconds=secs)


def harness(start, scan_result=True, **kw):
    c = Clock(start)
    scans, pubs = [], []

    def scan(t):
        scans.append(t.astimezone(ET).strftime("%H:%M"))
        c.t += timedelta(seconds=20)            # a scan takes a little while
        if isinstance(scan_result, Exception):
            raise scan_result
        return scan_result

    res = run_day(c.now, scan, lambda: pubs.append(1), c.sleep, **kw)
    return res, scans, pubs


def test_waits_for_open_then_scans_quarter_hours():
    res, scans, pubs = harness(WED.replace(hour=9, minute=10), max_seconds=10**6)
    assert res == "closed"
    assert scans[0] == "09:45" and scans[1] == "10:00" and scans[-1] == "16:15"
    assert len(scans) == 27 and len(pubs) == len(scans)


def test_weekend_no_session_publishes_closed_once():
    res, scans, pubs = harness(datetime(2026, 12, 12, 9, 30, tzinfo=ET))   # Saturday
    assert res == "no_session" and scans == ["09:30"] and len(pubs) == 1


def test_weekday_holiday_tells_the_page_once():
    res, scans, pubs = harness(datetime(2026, 12, 25, 9, 30, tzinfo=ET))   # Christmas, both closed
    assert res == "no_session" and scans == ["09:30"] and len(pubs) == 1


def test_publish_error_does_not_stop_the_loop():
    c = Clock(WED.replace(hour=15, minute=50))
    scans = []

    def bad_publish():
        raise RuntimeError("push rejected")
    res = run_day(c.now, lambda t: scans.append(t) or True, bad_publish, c.sleep)
    assert res == "closed" and len(scans) == 3          # 15:50, 16:00, 16:15


def test_handoff_after_max_seconds():
    res, scans, _ = harness(WED.replace(hour=10, minute=0), max_seconds=3600)
    assert res == "handoff"
    assert scans == ["10:00", "10:15", "10:30", "10:45"]


def test_failed_scan_continues():
    res, scans, pubs = harness(WED.replace(hour=15, minute=40), scan_result=RuntimeError("yahoo"))
    assert res == "closed" and scans == ["15:40", "15:45", "16:00", "16:15"]


def test_backup_start_after_done_exits_without_scan(tmp_path):
    st = tmp_path / "status.json"
    st.write_text(json.dumps({"ok": True, "last_success": WED.replace(hour=16, minute=15).isoformat()}))
    res, scans, _ = harness(WED.replace(hour=17, minute=0), status_path=st)
    assert res == "closed" and scans == []


def test_late_start_after_close_does_one_final_scan(tmp_path):
    st = tmp_path / "status.json"
    st.write_text(json.dumps({"ok": True, "last_success": WED.replace(hour=13, minute=0).isoformat()}))
    res, scans, pubs = harness(WED.replace(hour=17, minute=0), status_path=st)
    assert res == "closed" and scans == ["17:00"] and len(pubs) == 1


def test_next_quarter():
    assert next_quarter(WED.replace(hour=10, minute=7)) == WED.replace(hour=10, minute=15)
    assert next_quarter(WED.replace(hour=10, minute=15)) == WED.replace(hour=10, minute=30)
    assert next_quarter(WED.replace(hour=10, minute=59, second=30)) == WED.replace(hour=11)


def test_full_day_hands_off_under_the_job_limit():
    res, scans, _ = harness(WED.replace(hour=8, minute=30))   # winter cron start, 8:30 ET
    assert res == "handoff" and scans[0] == "09:45"
    assert scans[-1] <= "14:00"          # last scan inside 5 h 30 m of the 8:30 start


def test_cli_day_prints_result(monkeypatch, capsys, tmp_path):
    from stocklows import cli, dayloop
    seen = {}

    def fake_run_day(now_fn, scan, publish, sleep, max_seconds=0, status_path=None):
        publish()
        seen["status"] = status_path
        return "handoff"
    monkeypatch.setattr(dayloop, "run_day", fake_run_day)
    flag = tmp_path / "published"
    assert cli.main(["--state", str(tmp_path), "--out", str(tmp_path / "o"), "day",
                     "--publish-cmd", f"touch {flag}"]) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == "RESULT=handoff"
    assert flag.exists() and seen["status"] == tmp_path / "o" / "status.json"


def test_cli_day_publish_has_a_timeout(monkeypatch, tmp_path):
    import subprocess
    from stocklows import cli, dayloop
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: calls.append(kw))
    monkeypatch.setattr(dayloop, "run_day", lambda now_fn, scan, publish, sleep, **kw: publish() or "closed")
    cli.cmd_day(tmp_path, tmp_path, "true")
    assert calls and calls[0].get("timeout") and calls[0]["timeout"] <= 600


def test_day_workflow_loop_step_fails_when_python_crashes():
    from pathlib import Path
    wf = (Path(__file__).parent.parent / ".github/workflows/day.yml").read_text()
    step = wf[wf.index("- name: Scan every 15 minutes"):wf.index("- name: Hand off")]
    assert "shell: bash" in step or "pipefail" in step   # `| tee` must not hide a crash
