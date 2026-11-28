# CLAUDE.md

This library follows the TickerDB API; it never leads it.

- `src/tickerdb/_generated.py` and `src/tickerdb/fields.py` are generated from `openapi.json` by `scripts/generate.py`. Never edit them by hand.
- `openapi.json` is a copy of the API's own document, https://api.tickerdb.com/v1/openapi.json (built in the tickerdb.com repo, `src/lib/api/openapi.ts`). A wrong parameter, limit or field is fixed there, not here.
- After an API change is on production: `python scripts/generate.py --update`, `python -m pytest`, add a CHANGELOG entry, bump `src/tickerdb/_version.py`, release. The Monday CI job fails when the library is behind the live document.
- Hand-written code is only what the document cannot say: sending, retries, errors, paging, `Result`, the search builder and device login (`client.py`, `_transport.py`, `exceptions.py`, `query.py`, `auth.py`).
- Tests run against a recording transport (`python -m pytest`). `python -m pytest -m live` makes a few real calls and needs a key in `TICKERDB_LIVE_KEY`.
- Pushing and publishing to PyPI are the owner's call each time.
- Releasing: `.github/workflows/publish.yml` uploads to PyPI on a push to `main` whose `_version.py` version PyPI does not have yet (trusted publishing, no token). A push without a version bump only builds.
