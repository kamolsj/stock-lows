# Most active box, all-day scan loop, price-time display — Design

Date: 2026-12-10 · Size: small change · Approved by owner in chat.

## Why
- Owner wants to see which at-low stocks are being traded most (thinly traded names are fine).
- GitHub's `*/15` cron fires only 2–4 times a day (measured: ~86 runs in 3 weeks), so the page is
  often hours old. Owner wants ~15-minute updates during market hours, with no new accounts and
  everything inside GitHub.
- Owner wants to always see exactly how old the prices are, even when updates are late.

## Decisions (owner)
1. **Day loop instead of a 15-minute cron.** One job starts at 9:30 AM ET and stays running through
   the trading day: scan → publish → wait for the next 15-minute mark → repeat until both NYSE and
   TSX are closed (plus one final post-close scan). Nightly and Saturday jobs stay as they are.
2. **Price time, not scan time.** The page shows the time the prices are from, e.g.
   "Prices as of 2:30 PM ET · 12 min ago", ticking every minute.
3. **Most active box**: top 10 by average daily volume among the stocks on the selected time
   frame's lists (new low + near low), following the 1Y/5Y/10Y/20Y selector.

## Approaches considered (update timing)
- Outside timer (cron-job.org / Cloudflare): reliable but needs a new account — rejected by owner.
- More GitHub cron lines: still dropped at busy times — doesn't fix it.
- **Long-running day job inside GitHub Actions (chosen)**: a started job is reliable for up to 6 h.

## Design (my calls, owner may override)
- **Start**: cron at 13:30 and 14:30 UTC (= 9:30 ET in EDT and EST) Mon–Fri, plus backup starts at
  15:30 and 17:30 UTC in case GitHub drops the first. A job that starts before the open waits until
  9:30 ET. Concurrency group `day` with cancel-in-progress false; a backup start that finds the
  loop already ran today and finished (status shows a post-close scan) exits immediately.
- **6-hour limit**: the loop stops itself at 5 h 30 m and re-dispatches the workflow
  (`workflow_dispatch` via GITHUB_TOKEN is allowed to start a new run); the new run continues.
- **Nightly/weekly** move to their own workflow file unchanged in behaviour, concurrency group
  `scan`. They run after the close, so they don't overlap the loop.
- **Price time**: each scan fetches 1-minute bars for SPY (US) and XIU.TO (TSX) and records the
  last bar's timestamp per exchange as `prices_as_of` in `status.json` and the list files. Page shows
  the older of the two open exchanges' times. If unavailable, falls back to scan time, labelled
  "Updated".
- **Staleness on the page**: neutral when < 30 min old, orange 30–60 min, red banner over 60 min
  during market hours ("Prices are 2 h 15 min old…"). Outside market hours: "Markets closed ·
  prices from Fri 4:00 PM ET".
- **Volume data**: nightly adds `avg_volume` (mean shares/day over the last 30 trading days) per
  stock to stats; intraday adds today's `volume` from the 5-day bars. Rows carry both.
- **Most active box**: shown above "Hit a new low", 10 rows, sorted by `avg_volume` desc, ties by
  symbol. Row: symbol, exchange, which list ("New low" / "+2.1% above low"), avg/day, today.
  Respects the exchange filter only. Tap opens the existing detail sheet.

## Non-goals
- Paid real-time data; changing the nightly/weekly schedule; a whole-market most-active list.
