# Working on LocalLens V2

Read the current request, Git status, local diff and the relevant documentation before editing. Preserve existing changes and untracked assets. Do not reset, stash, stage, commit, push, deploy or change hosted settings unless the owner requests that action.

## Architecture

- Keep React, TypeScript, Vite, Tailwind and MapLibre. Keep the lazy map boundary, keyboard navigation, accessible form labels and reduced motion. Use the Cartographic Editorial tokens in `frontend/tailwind.config.js` and `frontend/src/index.css`.
- Keep FastAPI, Uvicorn, Pydantic, Neon PostgreSQL and psycopg2. The packaged Telangana SQLite R*Tree is a read-only geography source. Local development storage and test storage are separate.
- Keep Argon2id, JWT sessions and single-use recovery codes. Keep PDF generation in ReportLab with segno QR codes and bundled Noto fonts. Keep Razorpay and the report-credit ledger.
- Do not introduce Supabase, Prisma, Drizzle, WeasyPrint, browser-based PDF rendering or a replacement database stack.

## Evidence and privacy

Use real source records. Preserve source, date, resolution, survey radius, cap, attribution and limitations. A successful empty lookup can establish zero mapped records. A failed or incomplete lookup cannot. Distinguish groundwater assessment year from district baseline. Never infer a safe category, potability, a composite score or neighbourhood safety from absence. Keep deterministic fallback and reject unsupported AI statements. Keep optional live-only provider content out of permanent reports.

Authorize private reports before reading or regenerating a PDF. Never expose the PDF archive in a JSON API. Distinguish the report reference from the exact PDF digest. Preserve transactional credit deduction and idempotent payment reconciliation. Never credit an unconfirmed payment on a deployed service.

## Data boundaries

- Treat local application configuration as potentially pointing to production. Do not print environment values, connection strings, credentials, recovery codes, signatures or provider payloads. Do not publish generated reports, private snapshots, local databases, backups or environment files.
- Never use production Neon for automated tests. Do not migrate historical SQLite data, clean up suspected fixtures or change production records. Treat `docs/PHASE1_FIXTURE_REVIEW.md` as review material only.
- Use a fresh process and the test package. Keep its temporary directory, network block, isolated signing settings and PostgreSQL connection guard intact. Do not point a smoke script at a running development server without verifying its storage boundary. The separate PostgreSQL runner must own a disposable, socket-only cluster.
- Follow [release checks](docs/RELEASE.md) before handoff. Report actual results, skipped checks and unverified dependencies. Keep live rollout and cleanup separate from local release preparation.

## Local checks

Run from the repository root with the existing dependencies.

```powershell
.\.venv\Scripts\python.exe -B scripts\lint_no_mock.py
.\.venv\Scripts\python.exe -B -m scripts.check_release_assets
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
.\frontend\node_modules\.bin\tsc.cmd --noEmit -p frontend\tsconfig.json
npm.cmd --prefix frontend run build
git diff --check
```

Ensure live-provider testing is disabled before discovery. Inspect untracked files separately. Check mobile and desktop interaction after interface changes.
