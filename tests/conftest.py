import pytest


@pytest.fixture(autouse=True)
def _no_network_price_times(request, monkeypatch):
    """Pipeline tests never reach Yahoo for the price time unless they pass their own fetcher."""
    if request.module.__name__.endswith("test_yahoo"):
        return
    from stocklows import yahoo
    monkeypatch.setattr(yahoo, "fetch_price_times", lambda: {"XNYS": None, "XTSE": None})
