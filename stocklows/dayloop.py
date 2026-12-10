"""One long run per trading day: scan + publish every quarter hour from just after the open
until just after the close, handing off to a fresh run before GitHub's 6-hour job limit."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Literal
from zoneinfo import ZoneInfo

import pandas as pd

from .marketcal import _cal

log = logging.getLogger(__name__)

ET = ZoneInfo("America/New_York")   # NYSE and TSX share a time zone
EXCHANGES = ("XNYS", "XTSE")
STEP = timedelta(minutes=15)
# First scan 15 min after the open (today's daily bar exists by then, TSX prices are 15-min
# delayed); last scan 15 min after the close so the closing prices are final.
SETTLE = timedelta(minutes=15)

Result = Literal["closed", "handoff", "no_session"]


def next_quarter(dt: datetime) -> datetime:
    """The next :00/:15/:30/:45 strictly after ``dt``."""
    base = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
    return base + STEP


def _bounds(day) -> list[tuple[datetime, datetime]]:
    out = []
    for ex in EXCHANGES:
        cal = _cal(ex)
        label = pd.Timestamp(day)
        if cal.is_session(label):
            out.append((cal.session_open(label).to_pydatetime(), cal.session_close(label).to_pydatetime()))
    return out


def _done_today(status_path: Path | None, last_close: datetime) -> bool:
    if status_path is None or not Path(status_path).exists():
        return False
    try:
        st = json.loads(Path(status_path).read_text())
        return bool(st.get("last_success")) and datetime.fromisoformat(st["last_success"]) >= last_close
    except (ValueError, KeyError, TypeError):
        return False


def run_day(now_fn: Callable[[], datetime], scan: Callable[[datetime], bool],
            publish: Callable[[], None], sleep: Callable[[float], None],
            max_seconds: float = 19800, status_path: Path | None = None) -> Result:
    start = now_fn()
    day = start.astimezone(ET).date()
    bounds = _bounds(day)
    first = min(o for o, _ in bounds) + SETTLE if bounds else None
    last_close = max(c for _, c in bounds) if bounds else None
    end = last_close + SETTLE if bounds else None

    def once() -> None:
        t = now_fn()
        try:
            ok = scan(t)
            log.info("scan at %s: %s", t.isoformat(), "ok" if ok else "failed (see status.json)")
        except Exception:
            log.exception("scan at %s crashed; trying again next quarter hour", t.isoformat())
        try:
            publish()
        except Exception:
            log.exception("publish failed; trying again next quarter hour")

    if not bounds:
        log.info("no session on %s; publishing a 'markets closed' status once", day)
        once()
        return "no_session"

    if start >= end:
        if _done_today(status_path, last_close):
            log.info("today's scans are already done")
            return "closed"
        once()   # a late start: one scan with the closing prices
        return "closed"

    if start < first:
        log.info("waiting until %s for the first scan", first.isoformat())
        sleep((first - start).total_seconds())

    while True:
        t = now_fn()
        once()
        if t >= end:
            return "closed"
        nxt = min(next_quarter(now_fn()), end)
        if (nxt - start).total_seconds() >= max_seconds:
            log.info("handing off to a fresh run before the job time limit")
            return "handoff"
        sleep(max(0.0, (nxt - now_fn()).total_seconds()))
