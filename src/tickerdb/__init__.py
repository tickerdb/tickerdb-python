"""TickerDB: point-in-time market data for US stocks, ETFs and crypto.

    import tickerdb

    db = tickerdb.TickerDB()            # key from TICKERDB_API_KEY, or run tickerdb.login() once
    db.summary("AAPL")["trend"]["direction"]
    db.search(filters=[{"field": "momentum_rsi_zone", "op": "eq", "value": "oversold"}]).to_frame()

Docs: https://tickerdb.com/docs
"""

from . import fields
from ._generated import OPERATIONS, SPEC_VERSION
from ._transport import DateLike, Filters, Names, Operation, Result, Row, frame
from ._version import __version__
from .auth import login, save_api_key
from .client import AsyncTickerDB, TickerDB
from .exceptions import (
    AuthenticationError,
    InsufficientCreditsError,
    InvalidRequestError,
    NotFoundError,
    PlanRestrictedError,
    RateLimitError,
    ServiceUnavailableError,
    TickerDBError,
)
from .query import AsyncSearchQuery, SearchQuery

__all__ = [
    "TickerDB",
    "AsyncTickerDB",
    "Result",
    "Row",
    "Operation",
    "OPERATIONS",
    "SPEC_VERSION",
    "DateLike",
    "Filters",
    "Names",
    "SearchQuery",
    "AsyncSearchQuery",
    "fields",
    "frame",
    "login",
    "save_api_key",
    "TickerDBError",
    "InvalidRequestError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "PlanRestrictedError",
    "NotFoundError",
    "RateLimitError",
    "ServiceUnavailableError",
    "__version__",
]
