"""The sync and async clients.

The API's operations are the methods of SyncAPI and AsyncAPI (``_generated.py``, built from the
API's OpenAPI document). This module adds what turns them into requests: sending, retries,
errors and paging.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, Iterator, List, Mapping, Optional

import httpx

from ._generated import OPERATIONS, AsyncAPI, SyncAPI
from ._transport import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT,
    Operation,
    Result,
    Row,
    build_result,
    default_headers,
    error_from,
    lowered_limit,
    prepare,
    resolve_api_key,
    retry_delay,
)
from .exceptions import TickerDBError
from .query import AsyncSearchQuery, SearchQuery

__all__ = ["TickerDB", "AsyncTickerDB"]


class _Pages:
    """How one paged operation moves from a page to the next. No I/O: both clients drive it."""

    def __init__(self, operation: Operation, params: Mapping[str, Any], max_rows: Optional[int]) -> None:
        self.operation = operation
        self.params: Dict[str, Any] = dict(params)
        self.max_rows = max_rows
        self.sent = 0
        self.tokens: List[str] = []
        self.auto_limit = self.params.get("limit") is None
        if operation.paging in ("offset", "cursor") and self.auto_limit and operation.max_limit:
            # The largest page: the fewest requests. Rows cost the same either way.
            self.params["limit"] = operation.max_limit
        if operation.paging == "offset":
            self.params["offset"] = self.params.get("offset") or 0

    def shrink(self, error: TickerDBError) -> bool:
        """Retry the first page with the plan's largest page, when the API says what that is."""
        if not self.auto_limit or self.sent:
            return False
        smaller = lowered_limit(error, self.params.get("limit"))
        if smaller is None:
            return False
        self.params["limit"] = smaller
        return True

    def take(self, result: Result) -> List[Row]:
        """The rows of a page to pass on, cut at max_rows."""
        rows = result.rows
        if self.max_rows is not None:
            rows = rows[: max(0, self.max_rows - self.sent)]
        self.sent += len(rows)
        return rows

    def advance(self, result: Result) -> bool:
        """Set the parameters of the next page. False when there is none."""
        if self.max_rows is not None and self.sent >= self.max_rows:
            return False
        paging = self.operation.paging
        count = len(result.rows)
        if paging == "cursor":
            if not result.get("has_more") or not result.get("next_cursor"):
                return False
            self.params["cursor"] = result["next_cursor"]
            return True
        if paging == "offset":
            if count == 0 or result.get("has_more") is False:
                return False
            limit = self.params.get("limit")
            if "has_more" not in result and (limit is None or count < limit):
                return False
            self.params["offset"] += count
            return True
        if paging == "tokens":
            # The first page lists a token for each other page; a page that outgrew itself continues
            # with next_page_token.
            if not self.params.get("page_token"):
                self.tokens = list(result.get("page_tokens") or [])
            following = result.get("next_page_token")
            if not following:
                if not self.tokens:
                    return False
                following = self.tokens.pop(0)
            self.params["page_token"] = following
            return True
        return False


class _Base:
    def __init__(self, api_key: Optional[str], base_url: str, max_retries: int) -> None:
        self.api_key = resolve_api_key(api_key)
        self.base_url = base_url.rstrip("/")
        self.max_retries = max(0, max_retries)

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.base_url} key={'set' if self.api_key else 'missing'}>"


class TickerDB(_Base, SyncAPI):
    """The TickerDB API, one method per endpoint.

        from tickerdb import TickerDB

        db = TickerDB()                      # key from TICKERDB_API_KEY or `tickerdb.login()`
        db.summary("AAPL")["trend"]["direction"]
        db.search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}]).to_frame()
        tickerdb.frame(db.iter_ohlcv("AAPL", start="2019-01-01"))

    Every method returns a :class:`Result`: the response as a dict, with ``.rows``, ``.usage`` and
    ``.to_frame()``. Methods named ``iter_...`` return every row across pages.

    Args:
        api_key: Your key. Default: the TICKERDB_API_KEY environment variable, then the key
            ``tickerdb.login()`` saved.
        base_url: The API's address.
        timeout: Seconds to wait for a response.
        max_retries: Extra tries after a network error, 429, 502, 503 or 504.
        **httpx_kwargs: Passed to ``httpx.Client`` (proxy, transport, limits...).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        **httpx_kwargs: Any,
    ) -> None:
        super().__init__(api_key, base_url, max_retries)
        self._http = httpx.Client(headers=default_headers(self.api_key), timeout=timeout, **httpx_kwargs)

    def _call(self, name: str, path: str, params: Mapping[str, Any], body: Optional[Mapping[str, Any]] = None) -> Result:
        operation = OPERATIONS[name]
        request = prepare(operation, path, params, body)
        attempt = 0
        while True:
            response: Optional[httpx.Response] = None
            try:
                response = self._http.request(request.method, f"{self.base_url}{request.path}", params=request.query, json=request.body)
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
            if response is not None and response.status_code < 400:
                return build_result(operation, response)
            wait = retry_delay(response, attempt)
            if response is not None and (wait is None or attempt >= self.max_retries):
                raise error_from(response)
            attempt += 1
            time.sleep(wait or 0)

    def _paginate(self, name: str, path: str, params: Mapping[str, Any], max_rows: Optional[int] = None) -> Iterator[Row]:
        pages = _Pages(OPERATIONS[name], params, max_rows)
        while True:
            try:
                result = self._call(name, path, pages.params)
            except TickerDBError as error:
                if pages.shrink(error):
                    continue
                raise
            yield from pages.take(result)
            if not pages.advance(result):
                return

    def query(self) -> SearchQuery:
        """A search built step by step: ``db.query().eq("momentum_rsi_zone", "oversold").limit(10).execute()``."""
        return SearchQuery(self)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "TickerDB":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


class AsyncTickerDB(_Base, AsyncAPI):
    """The TickerDB API for asyncio: the same methods as :class:`TickerDB`, awaited.

        async with AsyncTickerDB() as db:
            summary = await db.summary("AAPL")
            async for bar in db.iter_ohlcv("AAPL", start="2019-01-01"):
                ...
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        **httpx_kwargs: Any,
    ) -> None:
        super().__init__(api_key, base_url, max_retries)
        self._http = httpx.AsyncClient(headers=default_headers(self.api_key), timeout=timeout, **httpx_kwargs)

    async def _call(self, name: str, path: str, params: Mapping[str, Any], body: Optional[Mapping[str, Any]] = None) -> Result:
        operation = OPERATIONS[name]
        request = prepare(operation, path, params, body)
        attempt = 0
        while True:
            response: Optional[httpx.Response] = None
            try:
                response = await self._http.request(request.method, f"{self.base_url}{request.path}", params=request.query, json=request.body)
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
            if response is not None and response.status_code < 400:
                return build_result(operation, response)
            wait = retry_delay(response, attempt)
            if response is not None and (wait is None or attempt >= self.max_retries):
                raise error_from(response)
            attempt += 1
            await asyncio.sleep(wait or 0)

    async def _paginate(self, name: str, path: str, params: Mapping[str, Any], max_rows: Optional[int] = None) -> AsyncIterator[Row]:
        pages = _Pages(OPERATIONS[name], params, max_rows)
        while True:
            try:
                result = await self._call(name, path, pages.params)
            except TickerDBError as error:
                if pages.shrink(error):
                    continue
                raise
            for row in pages.take(result):
                yield row
            if not pages.advance(result):
                return

    def query(self) -> AsyncSearchQuery:
        """A search built step by step: ``await db.query().eq("momentum_rsi_zone", "oversold").execute()``."""
        return AsyncSearchQuery(self)

    async def close(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "AsyncTickerDB":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()
