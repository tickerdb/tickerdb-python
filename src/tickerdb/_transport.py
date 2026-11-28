"""What the sync and async clients share: types, parameter encoding, results, errors and retries."""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Sequence, Union
from urllib.parse import quote

import httpx

from ._version import __version__
from .exceptions import ERROR_CLASSES, TickerDBError

if TYPE_CHECKING:  # pandas is optional
    import pandas

DEFAULT_BASE_URL = "https://api.tickerdb.com"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_RETRIES = 2
USER_AGENT = f"tickerdb-python/{__version__}"
ENV_KEY = "TICKERDB_API_KEY"
# A GET whose query string is longer than this goes as a JSON POST where the API has one (/v1/history).
MAX_QUERY_CHARS = 6000

#: A date as text (``"2026-01-30"``) or as a date or datetime.
DateLike = Union[str, _dt.date, _dt.datetime]
#: One name, a comma-separated string, or a list of names.
Names = Union[str, Sequence[str]]
#: Filters as a list of ``{"field", "op", "value"}`` dicts, or already as JSON text.
Filters = Union[str, Sequence[Mapping[str, Any]]]
#: One row of a response.
Row = Dict[str, Any]


@dataclass(frozen=True)
class Operation:
    """What the client knows about one API operation (from openapi.json)."""

    name: str
    method: str
    #: The key of the response's rows, when it has rows.
    rows: Optional[str]
    #: How it pages: "offset", "cursor", "tokens" or None.
    paging: Optional[str]
    #: The largest page it serves, when it says.
    max_limit: Optional[int]
    #: Whether it needs an API key.
    auth: bool
    #: Whether the same path also takes a JSON POST.
    post_twin: bool


class Result(Dict[str, Any]):
    """A response: the JSON body as a dict, plus the rows, the usage headers and a DataFrame.

    ``result["bars"]`` works as on any dict. ``result.rows`` is the response's list of rows
    whatever its key is called, ``result.usage`` the credits used and left, and
    ``result.to_frame()`` the rows as a pandas DataFrame.
    """

    operation: Optional[Operation] = None
    usage: Dict[str, Any] = {}
    status_code: int = 200
    etag: Optional[str] = None

    @property
    def rows(self) -> List[Row]:
        key = self.operation.rows if self.operation else None
        if key and isinstance(self.get(key), list):
            return self[key]
        for name in ("rows", "events", "results"):
            if isinstance(self.get(name), list):
                return self[name]
        return []

    def to_frame(self) -> "pandas.DataFrame":
        """The rows as a pandas DataFrame (``pip install tickerdb[pandas]``)."""
        return frame(self.rows)


def frame(rows: Any) -> "pandas.DataFrame":
    """Rows (a list, or any ``iter_*`` iterator) as a pandas DataFrame, dates parsed."""
    try:
        import pandas as pd
    except ImportError as error:  # pragma: no cover - depends on the environment
        raise ImportError("to_frame() needs pandas: pip install tickerdb[pandas]") from error
    data = pd.DataFrame(list(rows))
    for column in ("date", "period_end", "trade_date", "entry_date", "exit_date"):
        if column in data.columns:
            data[column] = pd.to_datetime(data[column], errors="coerce")
    return data


def config_path() -> Path:
    """Where the API key is kept: the same file the TickerDB setup guide and MCP server use."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "tickerdb" / "config.json"


def resolve_api_key(api_key: Optional[str]) -> Optional[str]:
    """The key to use: the one given, else TICKERDB_API_KEY, else the config file."""
    if api_key:
        return api_key
    if os.environ.get(ENV_KEY):
        return os.environ[ENV_KEY]
    try:
        stored = json.loads(config_path().read_text(encoding="utf-8")).get("api_key")
    except (OSError, ValueError, AttributeError):
        return None
    return stored if isinstance(stored, str) and stored else None


def default_headers(api_key: Optional[str]) -> Dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _segment(value: Any) -> str:
    """A path segment: a ticker or slug, safely quoted."""
    text = str(value).strip()
    if not text:
        raise ValueError("A ticker or slug in the path cannot be empty.")
    return quote(text, safe="")


def _plain(value: Any) -> Any:
    """A parameter as JSON would carry it (dates as text), for a POST body."""
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(item) for item in value]
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    return value


def encode_param(value: Any) -> str:
    """A parameter as the query string carries it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return json.dumps(_plain(value), separators=(",", ":"))
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        if any(isinstance(item, Mapping) for item in items):  # filters
            return json.dumps(_plain(items), separators=(",", ":"))
        return ",".join(str(item).strip() for item in items)
    return str(value)


def encode_query(params: Mapping[str, Any]) -> Dict[str, str]:
    """The query string's parameters: None left out, the rest as text."""
    return {name: encode_param(value) for name, value in params.items() if value is not None}


@dataclass(frozen=True)
class Prepared:
    method: str
    path: str
    query: Optional[Dict[str, str]]
    body: Optional[Dict[str, Any]]


def prepare(operation: Operation, path: str, params: Mapping[str, Any], body: Optional[Mapping[str, Any]]) -> Prepared:
    """The HTTP request for one call."""
    query = encode_query(params)
    json_body = {key: _plain(value) for key, value in (body or {}).items() if value is not None} or None
    if operation.post_twin and sum(len(k) + len(v) + 2 for k, v in query.items()) > MAX_QUERY_CHARS:
        # Too long for a URL (thousands of tickers): the same parameters as a JSON body.
        return Prepared("POST", path, None, {key: _plain(value) for key, value in params.items() if value is not None})
    return Prepared(operation.method, path, query or None, json_body)


def usage_from(headers: httpx.Headers) -> Dict[str, Any]:
    """The usage headers of a response: credits of the plan, used and left, and when they renew."""

    def number(name: str) -> Optional[int]:
        try:
            return int(headers[name])
        except (KeyError, ValueError):
            return None

    return {
        "limit": number("X-Request-Limit"),
        "used": number("X-Requests-Used"),
        "remaining": number("X-Requests-Remaining"),
        "reset": headers.get("X-Request-Reset"),
        "credit_balance": number("X-Credit-Balance"),
    }


def build_result(operation: Operation, response: httpx.Response) -> Result:
    data = response.json()
    result = Result(data if isinstance(data, dict) else {"data": data})
    result.operation = operation
    result.usage = usage_from(response.headers)
    result.status_code = response.status_code
    result.etag = response.headers.get("ETag")
    return result


def error_from(response: httpx.Response) -> TickerDBError:
    """The typed exception for an error response."""
    try:
        body = response.json()
    except ValueError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        error = {"type": "unknown_error", "message": (response.text or "Unknown error")[:500]}
    error_type = str(error.get("type") or "unknown_error")
    cls = ERROR_CLASSES.get(error_type) or ERROR_CLASSES.get(str(response.status_code)) or TickerDBError
    return cls(
        status_code=response.status_code,
        error_type=error_type,
        message=str(error.get("message") or "Unknown error"),
        details={key: value for key, value in error.items() if key not in ("type", "message")},
        retry_after=retry_after(response),
    )


def retry_after(response: httpx.Response) -> Optional[float]:
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return None


def retry_delay(response: Optional[httpx.Response], attempt: int) -> Optional[float]:
    """Seconds to wait before trying again, or None when the response is final.

    Retried: a network error, 429 for too many requests at once (not for used-up credits), 502, 503, 504.
    """
    if response is not None:
        if response.status_code not in (429, 502, 503, 504):
            return None
        if response.status_code == 429:
            try:
                kind = response.json().get("error", {}).get("type")
            except (ValueError, AttributeError):
                kind = None
            if kind == "insufficient_credit_balance":
                return None
        wait = retry_after(response)
        if wait is not None:
            return min(wait, 30.0)
    return min(0.5 * (2**attempt), 8.0)


def lowered_limit(error: TickerDBError, limit: Optional[int]) -> Optional[int]:
    """A smaller page size to retry with, when the API says the plan's largest page (error.max_limit)."""
    largest = error.details.get("max_limit")
    if error.status_code == 400 and isinstance(largest, int) and largest > 0 and (limit is None or largest < limit):
        return largest
    return None
