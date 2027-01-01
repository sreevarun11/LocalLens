# Phase 1 production safety

## Running the tests

From the repository root, run `python -B -m unittest discover -s tests` with the existing backend environment. The tests select test mode before importing the application. They use an ephemeral SQLite database, temporary PDF directory and per-process signing material. They ignore the configured application database, host credentials and dotenv files. A process that already loaded non-test settings must be restarted for tests.

The suite uses the existing Telangana spatial dataset for read queries. HTTPX provider traffic is blocked by default. The seven live provider checks require a deliberate opt-in through `LOCALLENS_LIVE_TESTS`. That opt-in keeps storage isolated. The database migration tests use in-memory fixtures and an offline SQLite preflight. A normal migration dry run can contact the configured server.

The separate HTTP smoke script requires a local, single-process server started in test mode. It checks the test storage marker and SQLite mode before creating fixtures. It can contact public intelligence services. Never run the script against a shared service.

## Before a production release

- Explicitly select production with `ENVIRONMENT`. Configure the PostgreSQL connection through `DATABASE_URL` with TLS, a strong signing secret through `JWT_SECRET`, and a public HTTPS origin through `PUBLIC_BASE_URL`. Add other approved HTTPS origins through `CORS_ORIGINS` if needed. The public origin is automatically allowed.
- Prepare the PostgreSQL schema separately. Startup checks for all 14 required tables and refuses an unavailable or incomplete database. It does not apply DDL or switch production to SQLite. Review `backend/migrations/001_initial_schema.sql` for a new empty target. The SQLite import utility is a separate operation and must never be used to refresh a populated database.
- PostgreSQL admin creation is opt-in through `BOOTSTRAP_ADMIN`. Leave it disabled for normal startup. If separately approved, configure the intended username and a strong password for provisioning, then disable bootstrap. An existing admin keeps its credentials. An ordinary account with the same username blocks provisioning.
- Deploy the authenticated PDF client and API together. Remove previously cached public PDF responses from any shared cache and bypass caching for private report routes. Keep `backend/data/reports` writable, private and outside static hosting. Use persistent shared storage for original PDFs across restarts and replicas. Snapshot regeneration requires stored data, fonts and a writable directory. It cannot guarantee a byte-identical original.
- Keep the existing local spatial database and report fonts available in the release. Exercise startup, concurrent credit use, and authenticated preview and download against an isolated PostgreSQL environment before production rollout. SQLite tests do not prove PostgreSQL behavior.

## Data integrity

The report, evidence snapshot, optional property record and credit debit commit together. A conditional balance update prevents concurrent requests from spending the same credit. The server discards a newly rendered file on a failed save. A process crash can still leave an unreferenced file because the filesystem and database have separate lifecycles.

PDF retrieval and regeneration require the owner or an administrator. Public QR lookup continues to expose the existing verification metadata. It does not independently validate the bytes of a supplied PDF.

See the [fixture review](PHASE1_FIXTURE_REVIEW.md) for the prior inventory and the separate approval boundaries.
