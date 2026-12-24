# Changelog

## [1.6.0] - Unreleased

Regenerated from the live API document (band contract 2.29.0).

### Added

- `fundamentals_valuation_basis`: whether the valuation band was built from P/E and P/B
  (`pe_and_pb`) or from P/E alone (`pe_only`).
- `garp_valuation_historic_reason`: why `garp_valuation_historic_score` is null, for example
  `no_positive_pe` or `short_pe_history`.
- `garp_business_reason` and `garp_resilience_reason` have a new value, `annual_statements_only`: a
  foreign company whose newest statement we can read covers a full year.

### Changed

- `volume_ratio` and `volume_ratio_zone` say what they compare with: the previous 50 sessions on
  daily rows, the previous 10 weeks on weekly rows. The values are the same as before.
- `history()` says how many rows a page holds: 20,000 on Free and Plus, 90,000 on Pro and
  Commercial, fewer with many fields.
- `sector()` on a date range takes at most 5,000 rows divided by the number of stock fields you roll
  up. A larger `limit` is an error that names the most you can ask for.
- `insider_trades(open_market_only=True)` leaves out the few filings we read and found to be no trade.

### Fixed

- `fields.SECTOR` gives the type of `sector`, `slug` and `date` as `string`. It was `s`.

## [1.5.1] - 2026-12-16

### Fixed

- `fields.SECTOR` lists every sector field with its type, band values and description, and
  `fields.find()` finds them. Sector fields already worked in `sectors()` and `sector()`, but the
  list left them out.

## [1.5.0] - 2026-12-16

Regenerated from the live API document.

### Added

- Market breadth fields in `fields` (`market_*`): the percent of stocks below their 8, 20, 50, 100
  and 200-day average and the same five averages in weeks (`market_stocks_below_ma8_pct`,
  `market_stocks_below_ma8w_pct`), each with its band (`market_breadth_ma8_zone`), its percentile
  over the last three years (`market_stocks_below_ma8_percentile`) and that percentile's band
  (`market_breadth_ma8_history_zone`).
- Sector breadth fields (`sector_*`): the percent of a sector's stocks above their 8, 20 and
  100-period average beside 50 and 200, and a percentile and history band for all five.

### Changed

- `market()` on a date range returns fewer rows when you ask for very many fields (`fields=["*"]`).
  `limit_note` in the response says how many.

## [1.4.0] - 2026-12-13

Regenerated from the live API document.

### Added

- Candle pattern fields in `fields` (`pattern_*_state`): hammer, hanging man, inverted hammer,
  shooting star, bullish and bearish engulfing, doji (with `pattern_doji_type`), inside bar,
  outside bar, morning star and evening star. Each says whether the pattern was detected, then
  confirmed or failed.
- Price gap fields in `fields` (`gap_*`): the gap at today's open (`gap_today_state`,
  `gap_today_pct`, `gap_today_atr_zone`) and the nearest gap still open (`gap_open_state`,
  `gap_open_age_days_count`, `gap_open_age_zone`, `gap_open_distance_pct`,
  `gap_open_distance_zone`).

## [1.3.0] - 2026-12-08

Regenerated from the live API document.

### Added

- `sectors()`: every US stock sector on one date, with its own fields (`sector_*`: trend, breadth,
  valuation, growth, returns against all stocks, rotation, ranks). Name up to 25 stock fields in
  `fields` to see how each sector's stocks spread across them. `filters`, `changes`, `timeframe`,
  `date`.
- `sector(sector)`: one sector on a date or over a date range (`start`, `end`, `order`, `limit`).
  `sector("all", fields=[...])` is every stock together.
- `kpis()`: the operating KPIs each company states in its earnings press release, per fiscal
  quarter, as known on any date (`as_of`). `kpis`, `scope` (`all`, `company`, `segment`). Pro and
  Commercial plans.
- The KPI fields in `fields` (`fundamentals_kpi_*`): same-store sales, ARR, RPO, backlog,
  book-to-bill, net revenue retention, store count and organic revenue growth. Pro and Commercial
  plans.

### Fixed

These came with the regenerated API document (engine issues 381-383):

- `statement_lines()`: `limit` no longer claims one maximum of 1000. With `tickers` it is periods
  per ticker (at most 40); with `since` it is rows per page (at most 1,000 with `lines`, 250
  without).
- `history()`: the first page's `page_tokens` reach every row, also when one asset has more rows
  than `limit` (the API cuts it into several pages).
- `openapi.json`: an object inside a response may be `null`, as the API serves it (for example
  `status` `timeframes.daily.market`, `watchlist_diff` `earnings.next`).

## [1.2.0] - 2026-12-06

Regenerated from the live API document.

### Added

- `earnings()`: what each company's earnings press release said per fiscal quarter, GAAP and
  adjusted figures side by side, as known on any date (`as_of`). `metrics`, `reconciliation`,
  `share_basis`. Pro and Commercial plans.
- `guidance()`: every guide a company gave for each guided year or quarter, how it moved and
  whether the company delivered. `period` (`all`, `annual`, `quarter`), `metrics`, `as_of`,
  `share_basis`. Pro and Commercial plans.
- The company-reported fields in `fields`: adjusted EPS, EBITDA and free cash flow
  (`fundamentals_*_adjusted_*`, `fundamentals_fcf_company_reported_*`) and the company's guidance
  (`guidance_*`). Pro and Commercial plans.

## [1.1.1] - 2026-12-05

Regenerated from the live API document.

### Changed

- `garp_core_exclusion_reason` gains `insufficient_business_inputs`: the stock is scored but not
  ranked because fewer than 3 of the business inputs that apply are present (all 3 for financials
  and real estate).
- Descriptions of `garp_core_eligible`, `garp_core_exclusion_reason` and `garp_business_score`
  follow the API.

## [1.1.0] - 2026-11-29

Regenerated from the API after its 2026-11-28 audit fixes.

### Added

- `adjustment` (`split`, the default, or `raw`) on `history` without OHLCV, `search` and `universe`:
  price fields such as `trend_ma50_price` are now split-adjusted on every route, as the docs said.
- New response keys: `clipped_to_tenure` on summary, OHLCV and diff ranges (a range is served only
  while the symbol was that company's); `has_more` / `pages_remaining` on history, `has_more` /
  `next_offset` on search, `has_more` on market ranges and model history.
- `tickers` on diff, statements and watchlist diff also accepts a JSON array.

### Changed

- `search` requires `filters`, as the API always did (a search without them was a 400).
- The `sector` field description gives the SEC SIC rule.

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
