import pandas as pd
import yfinance

from stocklows import yahoo


def frame(symbols, ok):
    idx = pd.DatetimeIndex([pd.Timestamp("2026-11-13")])
    cols = {}
    for s in symbols:
        for c in ("Open", "High", "Low", "Close", "Volume"):
            cols[(s, c)] = [10.0 if s in ok else float("nan")]
    return pd.DataFrame(cols, index=idx)


def test_missing_symbols_are_retried(monkeypatch):
    calls = []

    def fake(tickers, **kw):
        calls.append(list(tickers))
        ok = {"A"} if len(calls) == 1 else set(tickers)
        return frame(tickers, ok)

    monkeypatch.setattr(yfinance, "download", fake)
    monkeypatch.setattr(yahoo, "RETRY_MISSING_DELAYS", (0,))
    got = yahoo.download_daily(["A", "B", "C"], period="5d")
    assert set(got) == {"A", "B", "C"}
    assert calls[1] == ["B", "C"]


def test_price_times_use_bar_end(monkeypatch):
    import pandas as pd
    from stocklows import yahoo
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-09 15:58", tz="America/New_York"),
                            pd.Timestamp("2026-12-09 15:59", tz="America/New_York")])
    frame = {"SPY": pd.DataFrame({"Close": [1.0, 2.0]}, index=idx),
             "XIU.TO": pd.DataFrame({"Close": [1.0, float("nan")]}, index=idx)}
    monkeypatch.setattr(yahoo, "_minute_bars", lambda syms: frame)
    got = yahoo.fetch_price_times()
    assert got == {"XNYS": "2026-12-09T21:00:00+00:00", "XTSE": "2026-12-09T20:59:00+00:00"}


def test_price_time_never_in_the_future(monkeypatch):
    import pandas as pd
    from stocklows import yahoo
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-10 09:45", tz="America/New_York")])
    frame = {"SPY": pd.DataFrame({"Close": [1.0]}, index=idx), "XIU.TO": pd.DataFrame({"Close": [1.0]}, index=idx)}
    monkeypatch.setattr(yahoo, "_minute_bars", lambda syms: frame)
    got = yahoo.fetch_price_times(now=pd.Timestamp("2026-12-10 14:45:20", tz="UTC"))   # bar still forming
    assert got["XNYS"] == "2026-12-10T14:45:20+00:00"
