# LocalLens release checklist

This guide describes a local release candidate. Each hosted change requires owner approval. Do not use the existing application dotenv file for deployment tests. Its database may be production.

## Isolated UI preview on Windows

Use two fresh PowerShell windows with the existing project dependencies. Start the API first. Stop if either port is already occupied. Do not reuse a server of unknown origin. These commands leave the repository configuration unchanged.

### 1. Backend

```powershell
Set-Location -LiteralPath 'C:\Users\sreec\Desktop\MY_PROJECTS\LocalLens_v2'
.\.venv\Scripts\python.exe -B -m scripts.preview_local
```

The interactive launcher forces test settings before importing the app. It blocks PostgreSQL for the entire process and checks that both SQLite and the report archive use a new temporary directory. Only the optional Google web client ID is copied from the root configuration. The preview can request live public information. Use the offline test package separately as described in [AGENTS.md](../AGENTS.md).

### 2. Frontend

```powershell
Set-Location -LiteralPath 'C:\Users\sreec\Desktop\MY_PROJECTS\LocalLens_v2'
$env:VITE_API_BASE_URL = '/api'
npm.cmd --prefix frontend run dev -- --host localhost --port 5173 --strictPort
```

Open [LocalLens](http://localhost:5173/login) using the hostname registered for Google sign-in. Requests to `/api` go through Vite to the isolated API on port 8000. Use a separate browser profile to avoid reusing an old login. Press Ctrl+C in each window to stop. Local accounts, credits, generated reports and signing keys are temporary. The QR uses the configured verification site, which has no record of local previews.

### Verify Google sign-in in the preview

1. Open [the local sign-in page](http://localhost:5173/login) in a separate browser profile. Choose **Continue with Google** and select your own account. Use a test Google account where available. If prompted to link an existing password account, confirm its LocalLens password only in the LocalLens form.
2. Confirm the dashboard opens and stays signed in after a reload. Sign out and sign in again. Check that credits are unchanged. A Google authorization email alone does not establish a LocalLens session.
3. The API terminal should show `Google sign-in 200` and `LocalLens session check 200`. If the sign-in line is absent, check the registered localhost origin, the Google popup and the Vite proxy. A 409 with `GOOGLE_LINK` requests account ownership proof. `GOOGLE_PROOF` and `GOOGLE_CONFLICT` indicate an account linking problem. `GOOGLE_TOKEN`, `GOOGLE_CONFIG` and `GOOGLE_KEYS` distinguish credential validation, client configuration and certificate access. `GOOGLE_ACCOUNT`, `GOOGLE_SCHEMA` and `GOOGLE_SESSION` distinguish account storage, schema and session creation. Share only the status and code. Never share credentials, cookies, headers, screenshots of the account picker or response bodies.
4. A new temporary preview has no existing hosted accounts. It cannot reproduce a hosted account conflict or confirm the hosted database schema. Never switch the preview to a hosted connection.

## 1. Prepare a reproducible package

1. Review the complete working tree, including untracked files and pre-existing deletions. Follow [AGENTS.md](../AGENTS.md) and run its six local checks in a clean test process. Exercise phone and desktop layouts before release.
2. Include the eight Noto fonts under `backend/app/assets/fonts`, redistribution notices, migrations 001, 002 and 003, the four Telangana datasets and the read-only `backend/data/india_search.db` index. Include `frontend/public/districts.json` and `telangana.svg`. Confirm approved font and dataset redistribution terms before publication. Do not ship development databases, raw extracts, old PDFs, test fixtures, credentials or backups.
3. Use `requirements.txt` for the server. Only dataset builders need `requirements-data.txt`. Use the frontend lockfile in a clean build. Follow the [search and atlas data guide](SEARCH_INDEX.md) for rebuild instructions and provenance. Check the diff before accepting any regenerated asset.
4. On an unprivileged Linux runner, put PostgreSQL server tools on PATH and run `python -B -m scripts.validate_postgres`. This creates a private cluster in a temporary directory, refuses TCP connections, checks its data directory and applies the schema to that new cluster only. It accepts no connection URL. The integration run exercises the real psycopg2 wrapper, table readiness, simultaneous attempts to spend one credit, access controls, document recovery, payment reconciliation and AI quota locking.
5. Build the backend with `docker build -t locallens-release-check .` from the project root. The image runs the packaged asset check as a non-root user. Record tested dependency versions and the resulting immutable image digest. The [validation workflow](../.github/workflows/local-release.yml) runs these checks without deployment credentials. A workflow definition alone does not prove a successful run.

## 2. Rehearse in staging

1. Use separate staging and production services with distinct Neon targets, database roles, secrets, frontend origins, API origins and gateway accounts. Select an empty, disposable staging database. Verify its identity independently before authorizing schema setup. Never copy historical SQLite application data. Keep a tested recovery plan and a protected backup for the production target.
2. Review the PostgreSQL schema with an operator. Use 001 only for an approved new empty target. Before 002, have the operator check for duplicate nonblank addresses after trimming and lowercasing. If duplicates exist, stop for owner review. Never merge or remove users automatically. On a separately approved target, apply `backend/migrations/002_google_oauth.sql` in one transaction before enabling Google. Verify the subject and normalized-email unique indexes. The decision-first release also requires operator review and separate approval for `backend/migrations/003_shortlist.sql` before rollout. This adds the postal selection, survey radius and private visit checks. Startup fails closed if those columns are missing. Rehearse 003 on the disposable cluster first. Do not clean up existing saved locations. Server startup checks tables and, when Google is enabled, identity columns. It does not migrate PostgreSQL. Preserve the existing private snapshot column for PDF originals.
3. Use the Docker entry point `python -m scripts.start_release`. Set `ENVIRONMENT` to production mode in both tiers. Set `DEPLOYMENT_TIER` to the chosen tier and configure exactly one of `STAGING_DATABASE_URL` or `PRODUCTION_DATABASE_URL`. Require TLS, preserve channel binding on Neon and set `EXPECTED_DATABASE_HOST` independently from the approved endpoint. Do not also set `DATABASE_URL` or supply libpq host overrides. The entry point selects the application connection before import and skips dotenv configuration.
4. Give each service a strong independent `JWT_SECRET` of at least 32 characters. Keep `BOOTSTRAP_ADMIN` and `DEMO_SNAPSHOT_MODE` disabled. Never depend on the compatibility signing alias in a release. Use the HTTPS frontend origin for `PUBLIC_BASE_URL` so the QR code opens the correct site. Limit `CORS_ORIGINS` to additional trusted HTTPS origins. Do not use paths or wildcards.
5. Set a secure `OSRM_BASE_URL`. Review upstream usage limits, commercial rights and data handling for tiles, geocoding, weather, air quality and optional AI. Configure the selected AI provider and `AI_DAILY_LIMIT_PER_USER` or disable AI and check deterministic results. Enforce proxy rate limits and trusted client IP forwarding. Keep access logs free of query strings, tokens and request bodies.
6. Start with purchases disabled unless checkout is ready. Configure `REPORT_PRICE_PAISE` and the tier-specific `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and distinct `RAZORPAY_WEBHOOK_SECRET` before enabling purchases. Use test credentials in staging and live credentials only in the approved production service. Subscribe the API endpoint `/api/payments/webhook` to `payment.captured` and `order.paid`. Preserve the raw body for [signature validation](https://razorpay.com/docs/webhooks/validate-test/) and check [payment event handling](https://razorpay.com/docs/webhooks/payments/). Retain credentials for reconciliation when pausing new purchases.
7. Run the API on the platform-provided port. Restrict `backend/data/reports` to the service account and keep it writable. New PDFs are stored as Base64 with a separate SHA-256 digest in private PostgreSQL snapshots. Budget for snapshot growth and backups. Preserve a private shared volume for original legacy files that need byte identity. An older report may regenerate from evidence with different bytes. Never mount the whole data directory over the packaged geography files.
8. Build the staging frontend with the correct public `VITE_API_BASE_URL` using the staging API origin or its single `/api` prefix. Only public configuration belongs in client variables. Use `frontend` as the project directory, `npm run build` as the build command and `dist` as output. Preserve SPA rewrites, especially for direct verification links. Never cache authenticated responses or serve the report directory statically.

### Sign-in and verification origins

- Use the same Google web client ID in server `GOOGLE_CLIENT_ID` and build-time `VITE_GOOGLE_CLIENT_ID`. Vite reads just that public ID from the repository root as a fallback. Service environment and frontend settings take precedence. Never include a client secret. Disable the integration by omitting both IDs.
- Register each approved JavaScript origin in the [Google web client](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid). For local review, use `http://localhost:5173`. The numeric loopback address is a separate origin. Keep the popup-compatible COOP header on the frontend. Use [Google token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) on the server and allow access to the signing certificates.
- Test new and returning Google accounts in staging. Confirm password proof on first link, rejection of administrator accounts, three initial credits and no top-up on repeat login. Google-only accounts recover through Google. Linked accounts retain their LocalLens password and recovery codes.
- Set production `PUBLIC_BASE_URL` to `https://locallens-teal.vercel.app`. Use the staging frontend origin on staging. Scan a newly issued QR to check the `/verify/<reportId>` route. A local report will not exist in the production registry. Compare the exact file digest separately and preserve historical PDFs.

## 3. Acceptance and promotion

- Require HTTP 200 from `/health` and `/api/health` with PostgreSQL active. Check the degraded response in an isolated outage exercise. `/api/health/providers` lists configuration and file presence. Check live reachability separately.
- On disposable staging accounts, test registration, recovery, login, logout, account isolation, preferences, maps, marker caps, groundwater periods, comparisons, real provider outages and AI fallback. Verify phone navigation, keyboard use, reduced motion and the intended web fonts.
- Generate a staging report. Confirm one debit, owner and administrator access, denial for a guest and another account, direct QR navigation, matching and changed PDF checks, and identical retrieval after losing local storage. Verify legacy recovery independently. Check concurrent spending and rollback.
- Rehearse checkout in Razorpay test mode. Confirm denied signatures, wrong ownership, amount mismatch, authorization before capture, retries, delayed or duplicate webhooks, and a single credit. Check the payment ledger against the gateway before resolving discrepancies.
- Obtain explicit approval for Git publication, hosting and Vercel changes. Promote the tested image and the matching frontend with their production-specific origins. Recheck the database identity and recovery point. Invalidate any historical public PDF cache separately under approval. Use read-only production health checks. Never create production fixtures.
- Monitor error rates, provider failures, checkout reconciliation, quota use, storage growth and report retrieval. If needed, pause new orders while retaining reconciliation. Roll back to a compatible private-download release and preserve all ledger and archive data. Do not revert to public PDF serving or run an automatic database restore.

Fixture review, administrator provisioning, schema modifications, production writes, data deletion and migrations are separate operations. See [Phase 1 safety](PHASE1_SAFETY.md) and [fixture review](PHASE1_FIXTURE_REVIEW.md).
