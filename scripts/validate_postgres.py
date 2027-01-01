"""Run a separate integration suite in an owned, socket-only PostgreSQL cluster.

Run as an unprivileged Linux user with initdb and pg_ctl on PATH. There is no
argument or setting for connecting to an existing database.
"""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


@contextmanager
def private_cluster():
    if os.name != "posix" or os.geteuid() == 0:
        raise SystemExit("Requires an unprivileged Linux runner with local PostgreSQL tools.")
    initdb, ctl = shutil.which("initdb"), shutil.which("pg_ctl")
    if not initdb or not ctl:
        raise SystemExit("PostgreSQL server tools are missing from PATH.")

    with tempfile.TemporaryDirectory(prefix="ll-pg-", dir="/tmp") as directory:
        root = Path(directory).resolve()
        data = root / "data"
        # No inherited libpq variables, connection URLs, provider settings or home config.
        clean = {"PATH": os.environ.get("PATH", ""), "HOME": str(root), "LANG": "C",
                 "ENVIRONMENT": "test", "LOCALLENS_LIVE_TESTS": "0"}
        with patch.dict(os.environ, clean, clear=True):
            def run(*args):
                subprocess.run(args, check=True, stdout=subprocess.DEVNULL, timeout=90)

            run(initdb, "-D", data, "-U", "postgres", "--no-locale", "-E", "UTF8",
                "--auth-host=reject", "--auth-local=trust")
            options = shlex.join(["-h", "", "-k", str(root), "-c", "unix_socket_permissions=0700"])
            run(ctl, "-D", data, "-l", root / "server.log", "-o", options, "-w", "start")
            try:
                yield root, data
            finally:
                run(ctl, "-D", data, "-m", "fast", "-w", "stop")


def main():
    if len(sys.argv) != 1 or "backend.app.config" in sys.modules or "tests" in sys.modules:
        raise SystemExit("Use a fresh Python process with no arguments.")
    with private_cluster() as (socket, data):
        from psycopg2 import connect
        from tests import settings, TEST_DATA_DIR
        from backend.app.db import local_db, repository

        if settings.DATABASE_URL or settings.ENVIRONMENT != "test" or not TEST_DATA_DIR:
            raise RuntimeError("Integration test isolation failed.")

        def open_private():
            conn = connect(host=str(socket), port=5432, user="postgres", dbname="postgres",
                           connect_timeout=5, sslmode="disable")
            with conn.cursor() as cur:
                cur.execute("SELECT current_setting('data_directory'), inet_server_addr() IS NULL")
                directory, local = cur.fetchone()
            if not local or Path(directory).resolve() != data:
                conn.close()
                raise RuntimeError("Refusing to use any existing PostgreSQL instance.")
            conn.rollback()
            return local_db.PostgresConnectionWrapper(conn)

        with closing(open_private()) as conn:
            conn.cursor().executescript(Path(local_db.MIGRATION_SQL_PATH).read_text(encoding="utf-8"))
            for _ in range(2):
                conn.cursor().executescript(Path(local_db.GOOGLE_MIGRATION_PATH).read_text(encoding="utf-8"))
                conn.cursor().executescript(Path(local_db.SHORTLIST_MIGRATION_PATH).read_text(encoding="utf-8"))
            conn.commit()
        with patch.object(local_db, "get_connection", open_private), patch.object(repository, "get_connection", open_private):
            local_db.check_postgres_schema()
            names = [
                "tests.test_google_signin.GoogleSignIn",
                "tests.test_decision_flows.Shortlist",
                "tests.test_release_integrity.ArchiveAndPayments",
                "tests.test_release_integrity.IntelligenceIntegrity.test_quota_is_atomic",
                "tests.test_phase1_safety.ReportSafetyTests.test_private_pdf_and_public_verification",
                "tests.test_phase1_safety.ReportSafetyTests.test_authorization_precedes_snapshot_regeneration",
                "tests.test_phase1_safety.ReportSafetyTests.test_concurrent_generation_never_spends_the_last_credit_twice",
            ]
            suite = unittest.defaultTestLoader.loadTestsFromNames(names)
            result = unittest.TextTestRunner().run(suite)
            if not result.wasSuccessful() or result.skipped or result.testsRun < len(names):
                raise SystemExit(1)


if __name__ == "__main__":
    main()
