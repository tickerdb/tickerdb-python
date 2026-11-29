"""Requests, results, paging, errors and retries, against a recording transport."""

import asyncio
import datetime as dt
import json

import httpx
import pytest

import tickerdb
from tickerdb import AsyncTickerDB, TickerDB
from tickerdb._transport import MAX_QUERY_CHARS

# ---- Parameters ----

def test_parameters_are_encoded_as_the_api_reads_them(db, recorder):
    db.search(
        filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}],
        fields=["ticker", "sector"],
        date=dt.date(2024, 6, 28),
        limit=5,
    )
    query = dict(recorder.last.url.params)
    assert json.loads(query["filters"]) == [{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}]
    assert query["fields"] == "ticker,sector"
    assert query["date"] == "2024-06-28"
    assert query["limit"] == "5"
    assert set(query) == {"filters", "fields", "date", "limit"}  # nothing unset is sent


def test_booleans_lists_and_strings(db, recorder):
    db.history(tickers=("AAPL", "MSFT"), fields="trend_direction,momentum_rsi_zone", ohlcv=True, dry_run=False)
    assert dict(recorder.last.url.params) == {"tickers": "AAPL,MSFT", "fields": "trend_direction,momentum_rsi_zone", "ohlcv": "true", "dry_run": "false"}
    db.market(changes=True)
    assert dict(recorder.last.url.params) == {"changes": "true"}
    db.market(changes=["market_regime_zone"], filters='[{"field":"market_regime_zone","op":"eq","value":"risk_off"}]')
    assert recorder.last.url.params["changes"] == "market_regime_zone"
    assert recorder.last.url.params["filters"].startswith("[{")


def test_path_values_are_quoted_and_required_arguments_are_positional(db, recorder):
    db.summary("BRK.B")
    assert recorder.last.url.path == "/v1/summary/BRK.B"
    db.model("a/b")
    assert recorder.last.url.raw_path == b"/v1/models/a%2Fb"
    with pytest.raises(ValueError):
        db.summary(" ")
    db.diff(["AAPL", "MSFT"], start="2026-01-02")
    assert dict(recorder.last.url.params) == {"tickers": "AAPL,MSFT", "start": "2026-01-02"}
    db.insiders(type_="person")
    assert dict(recorder.last.url.params) == {"type": "person"}


def test_watchlist_writes_post_with_the_tickers_in_the_query(db, recorder):
    db.watchlist_add(["AMD", "NVDA"])
    assert recorder.last.method == "POST" and recorder.last.url.path == "/v1/watchlist/add"
    assert dict(recorder.last.url.params) == {"tickers": "AMD,NVDA"}
    assert recorder.last.content == b""


def test_a_long_history_request_goes_as_a_json_post(db, recorder):
    tickers = [f"T{i:04d}" for i in range(2000)]
    assert sum(len(t) + 1 for t in tickers) > MAX_QUERY_CHARS
    db.history(tickers=tickers, fields=["trend_direction"], start=dt.date(2024, 1, 1), ohlcv=True)
    sent = recorder.last
    assert sent.method == "POST" and sent.url.path == "/v1/history" and not sent.url.query
    assert json.loads(sent.content) == {"tickers": tickers, "fields": ["trend_direction"], "start": "2024-01-01", "ohlcv": True}
    db.history(tickers=["AAPL"], fields=["trend_direction"])
    assert recorder.last.method == "GET"
    # Only /v1/history has the POST form.
    db.statement_lines(tickers=tickers, lines=["revenue"])
    assert recorder.last.method == "GET"


def test_base_url_and_key_sources(recorder, monkeypatch, tmp_path):
    with TickerDB("k", base_url="https://staging.example/api/", transport=httpx.MockTransport(recorder)) as db:
        db.status()
    assert str(recorder.last.url) == "https://staging.example/api/v1/status"
    assert recorder.last.headers["User-Agent"].startswith("tickerdb-python/")

    with TickerDB(transport=httpx.MockTransport(recorder)) as db:  # no key anywhere
        assert db.api_key is None
        db.status()
    assert "Authorization" not in recorder.last.headers

    path = tickerdb.save_api_key("tdb_saved")
    assert json.loads(open(path, encoding="utf-8").read()) == {"api_key": "tdb_saved"}
    assert TickerDB().api_key == "tdb_saved"
    monkeypatch.setenv("TICKERDB_API_KEY", "tdb_env")
    assert TickerDB().api_key == "tdb_env"  # the environment wins over the file
    assert TickerDB("tdb_given").api_key == "tdb_given"
    assert "tdb_given" not in repr(TickerDB("tdb_given"))


# ---- Results ----

def test_result_is_the_body_with_rows_usage_and_a_frame(db, recorder):
    recorder.add(
        {"ticker": "AAPL", "has_more": False, "bars": [{"date": "2026-01-02", "close": 252.7}, {"date": "2026-01-05", "close": 254.2}]},
        headers={"X-Request-Limit": "200000", "X-Requests-Used": "42", "X-Requests-Remaining": "199958", "X-Request-Reset": "2026-12-01T00:00:00.000Z", "ETag": 'W/"5f"'},
    )
    result = db.ohlcv("AAPL")
    assert result["ticker"] == "AAPL" and isinstance(result, dict)
    assert result.rows == result["bars"]
    assert result.usage == {"limit": 200000, "used": 42, "remaining": 199958, "reset": "2026-12-01T00:00:00.000Z", "credit_balance": None}
    assert result.etag == 'W/"5f"'
    frame = result.to_frame()
    assert list(frame.columns) == ["date", "close"] and len(frame) == 2
    assert str(frame["date"].dtype).startswith("datetime64")
    assert json.loads(json.dumps(result)) == dict(result)  # still plain JSON


def test_rows_of_a_response_without_a_fixed_key(db, recorder):
    recorder.add({"ticker": "AAPL", "rows": [{"date": "2026-01-02"}]})
    assert db.summary("AAPL", start="2026-01-01", end="2026-01-31").rows == [{"date": "2026-01-02"}]
    recorder.add({"ticker": "AAPL", "events": [{"date": "2025-04-07"}]})
    assert db.summary("AAPL", field="momentum_rsi_zone").rows == [{"date": "2025-04-07"}]
    recorder.add({"ticker": "AAPL", "trend": {}})
    assert db.summary("AAPL").rows == []


# ---- Paging ----

def test_cursor_paging(db, recorder):
    recorder.add({"bars": [{"date": "1"}, {"date": "2"}], "has_more": True, "next_cursor": "c1"})
    recorder.add({"bars": [{"date": "3"}], "has_more": False, "next_cursor": None})
    rows = list(db.iter_ohlcv("AAPL", start="2019-01-01"))
    assert [r["date"] for r in rows] == ["1", "2", "3"]
    first, second = recorder.queries()
    assert first == {"start": "2019-01-01", "limit": "1000"}  # the largest page by default
    assert second == {"start": "2019-01-01", "limit": "1000", "cursor": "c1"}


def test_offset_paging_with_and_without_has_more(db, recorder):
    recorder.add({"trades": [{"n": 1}, {"n": 2}], "has_more": True})
    recorder.add({"trades": [{"n": 3}], "has_more": False})
    assert [r["n"] for r in db.iter_insider_trades("tim-cook", limit=2)] == [1, 2, 3]
    assert [q.get("offset") for q in recorder.queries()] == ["0", "2"]

    recorder.requests.clear()
    recorder.add({"results": [{"n": i} for i in range(3)]})  # search has no has_more: a full page means more
    recorder.add({"results": [{"n": 3}]})
    assert len(list(db.iter_search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}], limit=3))) == 4
    assert [q["offset"] for q in recorder.queries()] == ["0", "3"]

    recorder.requests.clear()
    recorder.add({"results": []})
    assert list(db.iter_search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}])) == []
    assert len(recorder.requests) == 1


def test_max_rows_stops_early(db, recorder):
    recorder.add({"bars": [{"n": 1}, {"n": 2}, {"n": 3}], "has_more": True, "next_cursor": "c"})
    assert [r["n"] for r in db.iter_ohlcv("AAPL", max_rows=2)] == [1, 2]
    assert len(recorder.requests) == 1


def test_history_pages_by_token_and_continues_a_page_that_outgrew_itself(db, recorder):
    recorder.add({"rows": [{"n": 1}], "pages": 3, "page_tokens": ["p2", "p3"], "has_more": False, "next_page_token": None})
    recorder.add({"rows": [{"n": 2}], "has_more": True, "next_page_token": "p2b"})
    recorder.add({"rows": [{"n": 3}], "has_more": False, "next_page_token": None})
    recorder.add({"rows": [{"n": 4}], "has_more": False, "next_page_token": None})
    rows = list(db.iter_history(tickers=["AAPL"], fields=["trend_direction"]))
    assert [r["n"] for r in rows] == [1, 2, 3, 4]
    assert [q.get("page_token") for q in recorder.queries()] == [None, "p2", "p2b", "p3"]


def test_the_default_page_shrinks_to_the_plan_s_largest(db, recorder):
    recorder.add({"error": {"type": "invalid_parameter", "message": "limit must be a whole number from 1 to 50.", "max_limit": 50}}, status=400)
    recorder.add({"results": [{"n": 1}]})
    assert list(db.iter_search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}])) == [{"n": 1}]
    assert [q["limit"] for q in recorder.queries()] == ["250", "50"]
    # A limit the caller chose is theirs: the error is raised.
    recorder.add({"error": {"type": "invalid_parameter", "message": "limit ...", "max_limit": 50}}, status=400)
    with pytest.raises(tickerdb.InvalidRequestError):
        list(db.iter_search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}], limit=200))


def test_frame_takes_an_iterator(db, recorder):
    recorder.add({"bars": [{"date": "2026-01-02", "close": 1.0}], "has_more": False})
    assert len(tickerdb.frame(db.iter_ohlcv("AAPL"))) == 1


# ---- Errors and retries ----

@pytest.mark.parametrize("status, kind, cls", [
    (400, "invalid_parameter", tickerdb.InvalidRequestError),
    (401, "invalid_api_key", tickerdb.AuthenticationError),
    (402, "insufficient_credit_balance", tickerdb.InsufficientCreditsError),
    (403, "tier_restricted", tickerdb.PlanRestrictedError),
    (404, "ticker_not_found", tickerdb.NotFoundError),
    (418, "something_new", tickerdb.TickerDBError),
])
def test_errors_are_typed_and_not_retried(db, recorder, status, kind, cls):
    recorder.add({"error": {"type": kind, "message": "what is wrong", "upgrade_url": "https://tickerdb.com/pricing"}}, status=status)
    with pytest.raises(cls) as caught:
        db.summary("AAPL")
    error = caught.value
    assert isinstance(error, tickerdb.TickerDBError)
    assert (error.status_code, error.error_type, error.message) == (status, kind, "what is wrong")
    assert error.upgrade_url == "https://tickerdb.com/pricing"
    assert len(recorder.requests) == 1


def test_busy_responses_are_retried_then_raised(recorder):
    busy = {"error": {"type": "rate_limit_exceeded", "message": "slow down"}}
    with TickerDB("k", transport=httpx.MockTransport(recorder), max_retries=2) as db:
        recorder.add(busy, status=429, headers={"Retry-After": "0"}).add({"error": {"type": "x", "message": "y"}}, status=503).add({"ok": 1})
        assert db.status() == {"ok": 1}
        assert len(recorder.requests) == 3
        recorder.requests.clear()
        for _ in range(3):
            recorder.add(busy, status=429, headers={"Retry-After": "1"})
        with pytest.raises(tickerdb.RateLimitError) as caught:
            db.status()
        assert caught.value.retry_after == 1.0 and len(recorder.requests) == 3


def test_a_network_error_is_retried(recorder):
    calls = []

    def flaky(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"ok": 1})

    with TickerDB("k", transport=httpx.MockTransport(flaky)) as db:
        assert db.status() == {"ok": 1}
    with TickerDB("k", transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("down"))), max_retries=0) as db:
        with pytest.raises(httpx.ConnectError):
            db.status()


def test_an_error_that_is_not_json(db, recorder):
    def html(request):
        return httpx.Response(500, text="<html>oops</html>")

    with TickerDB("k", transport=httpx.MockTransport(html)) as client:
        with pytest.raises(tickerdb.TickerDBError) as caught:
            client.status()
    assert caught.value.error_type == "unknown_error" and "oops" in caught.value.message


# ---- The search builder ----

def test_query_builder(db, recorder):
    recorder.add({"results": [{"ticker": "NVDA"}]})
    result = (
        db.query().eq("momentum_rsi_zone", "oversold").gt("market_cap_usd", 1e10).in_("sector", ["Technology"])
        .select("ticker", "sector").sort("market_cap_usd").limit(25).date("2024-06-28").member_of("sp500").execute()
    )
    assert result.rows == [{"ticker": "NVDA"}]
    query = dict(recorder.last.url.params)
    assert json.loads(query.pop("filters")) == [
        {"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"},
        {"field": "market_cap_usd", "op": "gt", "value": 1e10},
        {"field": "sector", "op": "in", "value": ["Technology"]},
    ]
    assert query == {"fields": "ticker,sector", "sort_by": "market_cap_usd", "sort_direction": "desc", "limit": "25", "date": "2024-06-28", "member_of": "sp500"}
    recorder.add({"results": [{"ticker": "A"}]})
    assert list(db.query().eq("trend_direction", "uptrend").iter(max_rows=1)) == [{"ticker": "A"}]


# ---- Async ----

def test_async_client_calls_pages_and_raises(adb, recorder):
    async def run():
        async with adb as db:
            recorder.add({"ticker": "AAPL"})
            assert (await db.summary("AAPL", timeframe="weekly"))["ticker"] == "AAPL"
            assert dict(recorder.last.url.params) == {"timeframe": "weekly"}
            recorder.add({"bars": [{"n": 1}], "has_more": True, "next_cursor": "c"}).add({"bars": [{"n": 2}], "has_more": False})
            assert [row["n"] async for row in db.iter_ohlcv("AAPL")] == [1, 2]
            recorder.add({"results": [{"ticker": "A"}]})
            assert (await db.query().eq("trend_direction", "uptrend").execute()).rows == [{"ticker": "A"}]
            recorder.add({"error": {"type": "ticker_not_found", "message": "no"}}, status=404)
            with pytest.raises(tickerdb.NotFoundError):
                await db.summary("NOPE")

    asyncio.run(run())


def test_async_retries(recorder, monkeypatch):
    async def instant(seconds):
        return None

    monkeypatch.setattr("asyncio.sleep", instant)

    async def run():
        async with AsyncTickerDB("k", transport=httpx.MockTransport(recorder)) as db:
            recorder.add({"error": {"type": "rate_limit_exceeded", "message": "m"}}, status=429).add({"ok": 1})
            assert await db.status() == {"ok": 1}

    asyncio.run(run())


# ---- Device login ----

def test_login_polls_until_approved_and_saves_the_key(recorder, monkeypatch):
    monkeypatch.setenv("TICKERDB_API_KEY", "tdb_old")  # an old key is not sent while logging in
    recorder.add({"device_code": "dc", "user_code": "WDJB-MJHT", "verification_uri": "https://tickerdb.com/activate",
                  "verification_uri_complete": "https://tickerdb.com/activate?code=WDJB-MJHT", "expires_in": 900, "interval": 5})
    recorder.add({"error": {"type": "authorization_pending", "message": "wait"}}, status=400)
    recorder.add({"error": {"type": "slow_down", "message": "wait", "interval": 10}}, status=400)
    recorder.add({"api_key": "tdb_new", "key_name": "tickerdb-python", "key_prefix": "tdb_n", "tier": "Free", "email": "d***@example.com"})
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(recorder), **kwargs))
    said = []
    key = tickerdb.login(open_browser=False, show=said.append)
    assert key == "tdb_new"
    assert said[0] == "Open this link to approve: https://tickerdb.com/activate?code=WDJB-MJHT"
    assert not any("tdb_new" in line for line in said)  # the key is never printed
    start, *polls = recorder.requests
    assert start.url.path == "/v1/auth/device" and json.loads(start.content) == {"client_name": "tickerdb-python"}
    assert all(json.loads(p.content) == {"device_code": "dc"} and p.url.path == "/v1/auth/device/token" for p in polls)
    assert all("Authorization" not in r.headers for r in recorder.requests)
    monkeypatch.delenv("TICKERDB_API_KEY")
    assert TickerDB().api_key == "tdb_new"


def test_login_stops_when_denied(recorder, monkeypatch):
    recorder.add({"device_code": "dc", "user_code": "A", "verification_uri": "https://tickerdb.com/activate", "expires_in": 900, "interval": 5})
    recorder.add({"error": {"type": "access_denied", "message": "The user denied this request."}}, status=400)
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(recorder), **kwargs))
    with pytest.raises(tickerdb.TickerDBError) as caught:
        tickerdb.login(open_browser=False, show=lambda line: None)
    assert caught.value.error_type == "access_denied"
    assert TickerDB().api_key is None
