"""Exceptions raised for API errors.

Every error response is ``{"error": {"type", "message", ...}}``. ``error_type`` is the stable
code to branch on; the classes group the codes by what you would do about them.
"""

from typing import Any, Dict, Optional, Type

__all__ = [
    "TickerDBError",
    "InvalidRequestError",
    "AuthenticationError",
    "InsufficientCreditsError",
    "PlanRestrictedError",
    "NotFoundError",
    "RateLimitError",
    "ServiceUnavailableError",
]


class TickerDBError(Exception):
    """An error response from the API.

    Attributes:
        status_code: The HTTP status.
        error_type: The API's code, e.g. ``"invalid_parameter"`` or ``"tier_restricted"``.
        message: What is wrong and what to do, in words.
        details: The other keys of the error, e.g. ``max_limit`` or ``upgrade_url``.
        retry_after: Seconds the API asked to wait (429 and 503), when it said.
    """

    def __init__(
        self,
        status_code: int,
        error_type: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
        retry_after: Optional[float] = None,
    ) -> None:
        self.status_code = status_code
        self.error_type = error_type
        self.message = message
        self.details = details or {}
        self.retry_after = retry_after
        super().__init__(f"[{status_code}] {error_type}: {message}")

    @property
    def upgrade_url(self) -> Optional[str]:
        return self.details.get("upgrade_url")


class InvalidRequestError(TickerDBError):
    """400: a parameter is wrong. The message names it."""


class AuthenticationError(TickerDBError):
    """401: no API key, or one that is not valid."""


class InsufficientCreditsError(TickerDBError):
    """402: the monthly credits are used up and there is no credit balance."""


class PlanRestrictedError(TickerDBError):
    """403: the date is before the plan's history, or the data is on a higher plan."""


class NotFoundError(TickerDBError):
    """404: unknown ticker or route, or no data in reach of the date."""


class RateLimitError(TickerDBError):
    """429: too many requests at once. The client retries these by itself first."""


class ServiceUnavailableError(TickerDBError):
    """503: the API could not answer right now. The client retries these by itself first."""


#: By error type first, then by status.
ERROR_CLASSES: Dict[str, Type[TickerDBError]] = {
    "insufficient_credit_balance": InsufficientCreditsError,
    "400": InvalidRequestError,
    "401": AuthenticationError,
    "402": InsufficientCreditsError,
    "403": PlanRestrictedError,
    "404": NotFoundError,
    "405": InvalidRequestError,
    "415": InvalidRequestError,
    "429": RateLimitError,
    "503": ServiceUnavailableError,
}
