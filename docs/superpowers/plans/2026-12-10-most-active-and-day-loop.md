# Most Active Box + All-Day Scan Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the 10 most-traded at-low stocks, update prices every ~15 minutes all trading day from one long-running GitHub job, and always show the exact time the prices are from and how old they are.

**Architecture:** Volume data flows from the existing history store (nightly → `avg_volume`) and the intraday 5-day bars (today's `volume`) into each list row; the page builds the top-10 box client-side. A new `day` CLI command runs scan → publish → sleep-to-next-quarter-hour until the close, handing off to a fresh run before GitHub's 6-hour limit. Each scan reads the last 1-minute bar time of SPY and XIU.TO as the price time.

**Tech Stack:** existing (Python 3.12, pandas, yfinance, exchange_calendars, pytest; vanilla JS; Playwright; GitHub Actions/Pages).

**Spec:** `docs/superpowers/specs/2026-12-10-most-active-and-day-loop-design.md`

## Global Constraints

- Day loop starts at 9:30 AM ET; crons `30 13 * * 1-5`, `30 14 * * 1-5` (EDT/EST open), backups `30 15 * * 1-5`, `30 17 * * 1-5`.
- Scan cadence: every 15 minutes on the quarter hour (:00, :15, :30, :45 ET) while NYSE or TSX is open, plus one scan after both close.
- Hand off at 5 h 30 m elapsed (GitHub job limit is 6 h): re-dispatch `day.yml` with GITHUB_TOKEN.
- Nightly (22:30 UTC Mon–Fri) and weekly (10:00 UTC Sat) schedules unchanged; the `*/15` cron is removed.
- Price time = last 1-minute bar timestamp of `SPY` (XNYS) and `XIU.TO` (XTSE); page shows the older of the open exchanges' times; fallback label "Updated <scan time>".
- Page age colours: < 30 min neutral, 30–60 min orange, > 60 min during market hours red banner stating the age in hours/minutes.
- Most active: top 10 by `avg_volume` (mean shares/day, last 30 trading days) among that period's `new_low` + `near_low`; ties by symbol; respects only the exchange filter.

## Review Focus

1. A backup start (or a handed-off run) when the day's loop already finished: expect immediate exit, no duplicate publishing (test in Task 3).
2. A run started on a weekend/holiday or before the open: expect wait-until-open or clean exit, never a scan of stale bars (test in Task 3).
3. A scan that fails mid-day (Yahoo error): expect the loop to keep going to the next quarter hour, not die (test in Task 3).
4. Price-time fetch failing: expect fallback to scan time with the "Updated" label, not a missing header (tests in Tasks 2 and 4).
5. A stock with no volume history (new listing): expect `avg_volume` null and the stock simply not ranked (test in Task 1).

---

### Task 1: Volume data in rows

**Files:** Modify `stocklows/cli.py` (run_nightly, run_intraday), `stocklows/publish.py` (select_today, build_lists, ROW_KEYS); Test `tests/test_publish.py`, `tests/test_cli_e2e.py`

**Interfaces:**
- Produces: `stats.json["avg_volume"]: dict[str, float]`; `Quote["volume"]: float | None`; Row keys `avg_volume`, `volume`; `build_lists(period, universe, stats, quotes, fundamentals, avg_volume: dict[str, float] | None = None)`.

- [ ] Step 1: Tests — `test_row_has_volume_fields` (quote volume 1.5e6, avg 2e6 → row `volume == 1.5e6`, `avg_volume == 2e6`); `test_missing_avg_volume_is_null`; e2e `test_full_pipeline` asserts `stats.json["avg_volume"]["NEWL"] == 1e6`. Run → FAIL.
- [ ] Step 2: Implement: nightly `avg_volume[sym] = mean(Volume of last 30 rows)` rounded to int; select_today adds `volume` from the last bar (None if NaN). Run → PASS. Commit `feat: volume fields for most-active ranking`.

### Task 2: Price time

**Files:** Modify `stocklows/yahoo.py`, `stocklows/cli.py`, `stocklows/publish.py` (write_status); Test `tests/test_cli_e2e.py`

**Interfaces:**
- Produces: `yahoo.fetch_price_times() -> dict[str, str | None]` (`{"XNYS": iso|None, "XTSE": iso|None}` from 1-minute bars of SPY / XIU.TO, period "1d"); `run_intraday(..., price_time_fetcher=yahoo.fetch_price_times)`; `status.json["prices_as_of"]` and each `lows-*.json["prices_as_of"]` = that dict.
- [ ] Step 1: Tests — `test_intraday_records_price_times` (fake fetcher returns 14:30 ET for both → both files carry it); `test_price_time_failure_falls_back` (fetcher raises → `prices_as_of == {"XNYS": None, "XTSE": None}`, scan still ok). Run → FAIL.
- [ ] Step 2: Implement; fetcher exceptions caught and logged. Run → PASS. Commit `feat: record the time prices are from`.

### Task 3: Day loop command

**Files:** Create `stocklows/dayloop.py`; modify `stocklows/cli.py` (command `day`, flag `--publish-cmd`); Test `tests/test_dayloop.py`

**Interfaces:**
- Consumes: `run_intraday`, `marketcal.is_open/session_date`.
- Produces: `run_day(now_fn: Callable[[], datetime], scan: Callable[[datetime], bool], publish: Callable[[], None], sleep: Callable[[float], None], max_seconds: float = 19800, status_path: Path | None = None) -> Literal["closed", "handoff", "no_session"]`; `next_quarter(dt: datetime) -> datetime`. CLI prints `RESULT=<value>` as its last line.
- Rules: no session today on either exchange → `"no_session"`. Before the earliest open → sleep until it. Loop: scan, publish, then if neither exchange is open and the scan happened after both closes → `"closed"`; if elapsed ≥ max_seconds → `"handoff"`; else sleep to `next_quarter`. Started after both closed: if `status_path` shows an ok scan at/after today's last close → `"closed"` without scanning; else one final scan + publish → `"closed"`. A scan returning False or raising does not stop the loop.
- [ ] Step 1: Tests with a fake clock that sleep advances: `test_waits_for_open_then_scans_quarter_hours` (start 9:10 ET Wed → first scan 9:30, then 9:45, …, last scan after 16:00, result "closed", publish count == scan count); `test_weekend_no_session`; `test_handoff_after_max_seconds` (max 3600 → "handoff" after ~4 scans); `test_failed_scan_continues`; `test_backup_start_after_done_exits_without_scan`; `test_late_start_after_close_does_one_final_scan`; `test_next_quarter` (10:07 → 10:15, 10:15:00 → 10:30). Run → FAIL.
- [ ] Step 2: Implement. Run → PASS. Commit `feat: all-day scan loop`.

### Task 4: Page — price time, age, most active box

**Files:** Modify `site/index.html`, `site/app.js`, `site/style.css`, `tools/ui_check.mjs`

- Header: `Prices as of 2:30 PM ET · 12 min ago` (age re-rendered every 60 s); fallback `Updated 2:45 PM ET · …` when no price time. Classes `age-warn` (30–60 min) / red banner > 60 min in market hours: `Prices are 2 h 15 min old — updates may be delayed.` Closed: `Markets closed · prices from Fri 4:00 PM ET`.
- Most active section (above "Hit a new low"): heading `Most active · <1-year> lows`, up to 10 compact rows: symbol + exchange badge, status (`New low` or `+2.1% above low`), `avg/day` and `today` volumes formatted 48.2M / 950K. Hidden when the period has no rows with `avg_volume`. Tap → existing sheet.
- [ ] Step 1: ui_check additions (fixtures gain `avg_volume`, `volume`, `prices_as_of`): most-active box shows ≤ 10 rows sorted by avg desc; header contains "Prices as of" and "min ago"; 45-min-old price time → header has `age-warn`; 2-h-old during market hours → banner contains "2 h"; no overflow at 390px. Run → FAIL.
- [ ] Step 2: Implement. Run `node tools/ui_check.mjs` → ALL PASSED; review screenshots. Commit `feat: most active box and price-time header`.

### Task 5: Workflows + publish script

**Files:** Create `.github/workflows/day.yml`, `tools/publish_pages.sh`; modify `.github/workflows/scan.yml` (drop `*/15` cron and intraday-mode branch; use the script); README schedule section.

- `day.yml`: crons from Global Constraints + `workflow_dispatch`; `concurrency: {group: day, cancel-in-progress: false}`; `timeout-minutes: 350`; permissions `contents: write, actions: write`; steps: checkout, python, install, restore state cache (read-only), clone gh-pages to `pages`, `python -m stocklows --state state --out pages/data day --publish-cmd "bash tools/publish_pages.sh pages"` capturing RESULT; if `handoff` → `gh api -X POST repos/$REPO/actions/workflows/day.yml/dispatches -f ref=main`.
- `tools/publish_pages.sh DIR`: copy site files + `.nojekyll`, amend single commit, force-push to gh-pages (same commands scan.yml uses today; scan.yml switches to the script).
- [ ] Step 1: `actionlint` on both workflows → no errors; `bash -n tools/publish_pages.sh`. Commit `ci: all-day loop workflow`.

### Task 6: Live verification

- [ ] Step 1: Full pytest + ui_check green; push to main.
- [ ] Step 2: Dispatch `day.yml`; confirm in the run log that it waits for / runs at the quarter hours and that `status.json` on gh-pages carries `prices_as_of`; confirm the next quarter-hour publish lands (two consecutive `as_of` values ~15 min apart).
- [ ] Step 3: Final whole-branch review (fresh reviewer), fix Critical/Important, push.
