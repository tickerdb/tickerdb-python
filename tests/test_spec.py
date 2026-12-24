"""The library follows the API's OpenAPI document: nothing in it can lag behind openapi.json."""

import inspect
import re
import subprocess
import sys

import pytest

from tickerdb import OPERATIONS, AsyncTickerDB, TickerDB, fields
from tickerdb._transport import Result

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "scripts"))
import generate  # noqa: E402

RENAMED = {"type": "type_"}


def spec_operations(spec):
    return [(path, method, op) for path, item in spec["paths"].items() for method, op in item.items() if op["operationId"] not in generate.SKIP]


def test_generated_files_are_current():
    done = subprocess.run([sys.executable, "scripts/generate.py", "--check"], cwd=generate.ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_every_operation_is_a_method_on_both_clients(spec):
    names = [generate.method_name(op["operationId"]) for _, _, op in spec_operations(spec)]
    assert len(set(names)) == len(names)
    assert sorted(names) == sorted(OPERATIONS)
    for name in names:
        assert callable(getattr(TickerDB, name)), name
        assert inspect.iscoroutinefunction(getattr(AsyncTickerDB, name)), name


def test_each_method_takes_exactly_the_documented_parameters(spec):
    for _, _, op in spec_operations(spec):
        name = generate.method_name(op["operationId"])
        documented = [RENAMED.get(p["name"], p["name"]) for p in op.get("parameters", [])]
        body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {}).get("properties", {})
        documented += [key for key in body if key not in documented]
        for cls in (TickerDB, AsyncTickerDB):
            taken = [p for p in inspect.signature(getattr(cls, name)).parameters if p != "self"]
            assert sorted(taken) == sorted(documented), (cls.__name__, name)


def test_required_parameters_are_positional_and_the_rest_keyword_only(spec):
    for _, _, op in spec_operations(spec):
        signature = inspect.signature(getattr(TickerDB, generate.method_name(op["operationId"])))
        for p in op.get("parameters", []):
            parameter = signature.parameters[RENAMED.get(p["name"], p["name"])]
            if p.get("required"):
                assert parameter.default is inspect.Parameter.empty, p["name"]
            else:
                assert parameter.kind is inspect.Parameter.KEYWORD_ONLY and parameter.default is None, p["name"]


def test_paged_operations_have_an_iterator_and_the_others_do_not(spec):
    for name, operation in OPERATIONS.items():
        assert hasattr(TickerDB, f"iter_{name}") == bool(operation.paging), name
        assert hasattr(AsyncTickerDB, f"iter_{name}") == bool(operation.paging), name
        if operation.paging:
            assert operation.rows, name
            taken = inspect.signature(getattr(TickerDB, f"iter_{name}")).parameters
            assert "max_rows" in taken
            assert not {"offset", "cursor", "page_token", "dry_run"} & set(taken), name
    assert OPERATIONS["ohlcv"].paging == "cursor"
    assert OPERATIONS["search"].paging == "offset"
    assert OPERATIONS["history"].paging == "tokens" and OPERATIONS["history"].post_twin


def test_every_call_goes_to_its_documented_method_and_path(db, recorder, spec):
    for path, method, op in spec_operations(spec):
        name = generate.method_name(op["operationId"])
        signature = inspect.signature(getattr(db, name))
        args = ["AAPL" for p in signature.parameters.values() if p.default is inspect.Parameter.empty]
        result = getattr(db, name)(*args)
        assert isinstance(result, Result)
        sent = recorder.last
        assert sent.method == method.upper(), name
        assert sent.url.path == re.sub(r"\{[a-z]+\}", "AAPL", path), name
        assert sent.headers["Authorization"] == "Bearer tdb_test"


def test_field_tables_match_the_document(spec):
    schemas = spec["components"]["schemas"]
    assert list(fields.TICKER) == list(schemas["TickerFields"]["properties"])
    assert list(fields.MARKET) == list(schemas["MarketFields"]["properties"])
    assert list(fields.MODEL) == list(schemas["ModelFields"]["properties"])
    assert list(fields.SECTOR) == list(schemas["SectorFields"]["properties"])
    # every level the API has is listed: sector fields were missing from 1.3.0 to 1.5.0
    levels = [name for name in schemas if name.endswith("Fields")]
    assert len(levels) == 4, f"a new level needs a table in scripts/generate.py: {levels}"
    rsi = fields.TICKER["momentum_rsi_zone"]
    assert rsi.type == "string" and "oversold" in rsi.values
    assert fields.TICKER["market_cap_usd"].values is None
    assert "momentum_rsi_zone" in fields.find("rsi zone")
    assert fields.find("no_such_field_anywhere") == []
    assert "sector_stocks_above_ma50_pct" in fields.find("sector above ma50")
    assert fields.find("sector_trend").count("sector_trend") == 1       # on stock and sector rows


@pytest.mark.parametrize("operation_id, name", [
    ("getSummary", "summary"), ("search", "search"), ("searchInsiders", "insiders"), ("listModels", "models"),
    ("getFundHoldings", "fund_holdings"), ("getSchemaFields", "schema"), ("addWatchlistTickers", "watchlist_add"),
    ("getSomethingNew", "something_new"),
])
def test_method_names(operation_id, name):
    assert generate.method_name(operation_id) == name


def test_every_field_has_a_json_type():
    for table in (fields.TICKER, fields.SECTOR, fields.MARKET, fields.MODEL):
        for name, field in table.items():
            assert field.type in {"string", "number", "integer", "boolean"}, (name, field.type)
