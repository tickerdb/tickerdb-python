"""A few real calls. Not run by default: python -m pytest -m live (needs a key; about 10 credits).

TICKERDB_BASE_URL points them at another host, e.g. a staging API.
"""

import os

import pytest

import tickerdb

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def db():
    # The suite's own fixture hides the developer's key from the other tests; these need it.
    key = os.environ.get("TICKERDB_LIVE_KEY") or tickerdb._transport.resolve_api_key(None)
    if not key:
        pytest.skip("no API key: set TICKERDB_LIVE_KEY")
    with tickerdb.TickerDB(key, base_url=os.environ.get("TICKERDB_BASE_URL", tickerdb._transport.DEFAULT_BASE_URL)) as client:
        yield client


def test_free_endpoints(db):
    account = db.account()
    assert account["plan"] and account.usage["limit"]
    assert "timeframes" in db.status()
    found = db.schema(search="rsi zone", level="ticker")
    assert any(f["name"] == "momentum_rsi_zone" for f in found.rows)


def test_summary_and_ohlcv(db):
    summary = db.summary("AAPL", fields=["trend", "momentum"])
    assert summary["ticker"] == "AAPL" and "trend" in summary
    bars = db.ohlcv("AAPL", limit=5, order="desc", adjustment="raw")
    assert len(bars.rows) == 5 and bars["adjustment"] == "raw"
    paged = list(db.iter_ohlcv("AAPL", limit=3, max_rows=7))
    assert len(paged) == 7 and len({bar["date"] for bar in paged}) == 7
    assert len(bars.to_frame()) == 5


def test_search_and_universe_take_lists(db):
    found = db.search(
        filters=[{"field": "asset_class", "op": "eq", "value": "stock"}, {"field": "market_cap_usd", "op": "gt", "value": 5e11}],
        fields=["ticker", "sector", "market_cap_usd"],
        sort_by="market_cap_usd",
        limit=5,
    )
    assert found.rows and set(found.rows[0]) >= {"ticker", "sector", "market_cap_usd"}
    built = db.query().eq("asset_class", "crypto").select("ticker").limit(3).execute()
    assert len(built.rows) == 3
    members = db.index_members("sp100")
    assert len(members.rows) > 50


def test_errors_are_typed(db):
    with pytest.raises(tickerdb.NotFoundError):
        db.summary("NOSUCHTICKERXYZ")
    with pytest.raises(tickerdb.InvalidRequestError) as caught:
        db.ohlcv("AAPL", limit=100000)
    assert caught.value.error_type == "invalid_parameter"
    with tickerdb.TickerDB("tdb_not_a_key", base_url=db.base_url) as stranger:
        with pytest.raises(tickerdb.AuthenticationError):
            stranger.account()
