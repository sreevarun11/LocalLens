-- Apply after 001 in a transaction. No account is linked by the migration.
ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_provider TEXT NOT NULL DEFAULT 'local';
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users (google_sub)
    WHERE google_sub IS NOT NULL;
-- Stop on ambiguous existing addresses. Resolve them separately with the owner.
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_normalized_email ON users (LOWER(TRIM(email)))
    WHERE email IS NOT NULL AND TRIM(email) <> '';
