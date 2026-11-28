"""A search built step by step, for /v1/search.

    db.query().eq("momentum_rsi_zone", "oversold").gt("market_cap_usd", 1e10) \\
        .select("ticker", "sector", "momentum_rsi_value").sort("market_cap_usd").limit(25).execute()
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence, TypeVar

from ._transport import DateLike, Result, Row

Q = TypeVar("Q", bound="BaseSearchQuery")


class BaseSearchQuery:
    """Collects filters, fields, sorting and dates; ``execute()`` runs the search."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self._filters: List[Dict[str, Any]] = []
        self._params: Dict[str, Any] = {}

    def where(self: Q, field: str, op: str, value: Any) -> Q:
        """Add a condition. ``op`` is eq, neq, in, gt, gte, lt or lte."""
        self._filters.append({"field": field, "op": op, "value": value})
        return self

    def eq(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "eq", value)

    def neq(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "neq", value)

    def in_(self: Q, field: str, values: Sequence[Any]) -> Q:
        return self.where(field, "in", list(values))

    def gt(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "gt", value)

    def gte(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "gte", value)

    def lt(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "lt", value)

    def lte(self: Q, field: str, value: Any) -> Q:
        return self.where(field, "lte", value)

    def _set(self: Q, **params: Any) -> Q:
        self._params.update(params)
        return self

    def select(self: Q, *fields: str) -> Q:
        """The fields to return."""
        return self._set(fields=list(fields))

    def sort(self: Q, field: str, direction: str = "desc") -> Q:
        return self._set(sort_by=field, sort_direction=direction)

    def limit(self: Q, n: int) -> Q:
        return self._set(limit=n)

    def offset(self: Q, n: int) -> Q:
        return self._set(offset=n)

    def timeframe(self: Q, timeframe: str) -> Q:
        return self._set(timeframe=timeframe)

    def date(self: Q, date: DateLike) -> Q:
        """Search as of a past date."""
        return self._set(date=date)

    def between(self: Q, start: DateLike, end: DateLike) -> Q:
        """Search a range of dates (needs a market_ or macro_ filter)."""
        return self._set(start=start, end=end)

    def member_of(self: Q, index: str) -> Q:
        """Only members of an index, e.g. ``sp500``."""
        return self._set(member_of=index)

    def held_by(self: Q, fund: str) -> Q:
        """Only assets a fund holds, e.g. ``IVV``."""
        return self._set(held_by=fund)

    def _kwargs(self, paging: bool = True) -> Dict[str, Any]:
        params = dict(self._params)
        if not paging:
            params.pop("offset", None)
        if self._filters:
            params["filters"] = list(self._filters)
        return params


class SearchQuery(BaseSearchQuery):
    def execute(self) -> Result:
        """Run the search: one page."""
        return self._client.search(**self._kwargs())

    def iter(self, max_rows: Optional[int] = None) -> Iterator[Row]:
        """Every matching row, across pages."""
        return self._client.iter_search(**self._kwargs(paging=False), max_rows=max_rows)


class AsyncSearchQuery(BaseSearchQuery):
    async def execute(self) -> Result:
        """Run the search: one page."""
        return await self._client.search(**self._kwargs())

    def iter(self, max_rows: Optional[int] = None) -> AsyncIterator[Row]:
        """Every matching row, across pages."""
        return self._client.iter_search(**self._kwargs(paging=False), max_rows=max_rows)
