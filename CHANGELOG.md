# Changelog

## [1.0.0] - 2026-11-28

A rewrite for the current TickerDB API. It breaks 0.2 code: see "Upgrading from 0.2" in the README.

### Added

- Every endpoint of the API as a method: summary, OHLCV, search, universe, history, market, diff,
  statements, insiders, funds, indexes, models, watchlist, schema, status and account.
- The methods and the field tables are generated from the API's own OpenAPI document
  (`openapi.json`, `scripts/generate.py`), so the library follows the API by regenerating.
- `iter_...` methods that return every row across pages (cursor, offset and History's page tokens).
- `Result`: the response as a dict, with `.rows`, `.usage` and `.to_frame()` (pandas).
- `tickerdb.fields`: every field with its type, band values and description; `fields.find()`.
- `tickerdb.login()`: device login in the browser; the key is saved for `TickerDB()` to find.
  The key is also read from `TICKERDB_API_KEY`.
- Retries for network errors and 429, 502, 503 and 504.
- Lists, dates and booleans as Python values; long History requests are sent as a POST.

### Changed

- Methods return the response itself instead of `{"data", "rate_limits"}`.
- `base_url` is the host (`https://api.tickerdb.com`), without `/v1`.
- Exceptions follow the API's error types: `InvalidRequestError`, `AuthenticationError`,
  `InsufficientCreditsError` (402), `PlanRestrictedError`, `NotFoundError`, `RateLimitError`,
  `ServiceUnavailableError`.
- Python 3.10 or newer (3.9 has reached its end of life).

## [0.2.2] - 2026-07-14

The last release for the previous API.
