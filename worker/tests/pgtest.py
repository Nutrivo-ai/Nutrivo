"""Tests on the local stack (Postgres, Mailpit): where to find it, and one way to skip when it is not running.

Locally they run against the local Supabase stack (`make verify-fast` starts it), or NUTRIVO_TEST_DATABASE_URL and
MAILPIT_URL, and skip where it is not running. CI's `worker` job starts the database and Mailpit and sets
NUTRIVO_REQUIRE_DB=1, and then conftest.py turns these skips into failures, so such a test never passes CI by skipping.
Every skip for a missing local service starts with SKIP_PREFIX ("no local database: ...", "no local Mailpit: ...")."""
import os

import psycopg
import pytest

DSN = os.environ.get("NUTRIVO_TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres")
MAILPIT_URL = os.environ.get("MAILPIT_URL", "http://127.0.0.1:54324")
# conftest.py matches this prefix; it is the wording of skips written before this helper ("no local database",
# "no local Mailpit").
SKIP_PREFIX = "no local "


def skip_no_service(service: str, why: str = "run make db-start"):
    pytest.skip(f"{SKIP_PREFIX}{service}: {why}")


def skip_no_database(why: str = "run make db-start"):
    skip_no_service("database", why)


def connect_or_skip(connect, dsn: str = DSN):
    """connect(dsn), or skip the test when nothing answers at dsn."""
    try:
        return connect(dsn)
    except psycopg.OperationalError:
        skip_no_database()


# nutrivo_worker.db.WORK_APPLICATION_NAME, the name every `nutrivo work` connection carries (not imported: this module
# loads before the worker package in some test runs).
WORK_APPLICATION_NAME = "nutrivo-worker:work"


def purge_queue(conn, kind: str) -> None:
    """Empty a pgmq queue for a test, unless a running worker (`nutrivo work`, e.g. from `make load` or `make e2e`)
    is connected to this database: then fail, naming it, instead of deleting that worker's messages.

    Incident #667: a purge removes messages without a claim and without an archive row, so a job of that run stayed
    queued with attempts 0 and no message, and nothing ever ran it. Never call pgmq.purge_queue directly in a test."""
    row = conn.execute("select count(*) as n from pg_stat_activity where datname = current_database() "
                       "and application_name = %s", (WORK_APPLICATION_NAME,)).fetchone()
    running = row["n"] if isinstance(row, dict) else row[0]
    if running:
        pytest.fail(f"a running worker ({running} `nutrivo work` connection(s), e.g. from make load or make e2e) is "
                    f"using this database: purging the {kind!r} queue would delete its messages and strand its jobs "
                    "(#667). Let that run finish, then make db-reset before make verify-fast.", pytrace=False)
    conn.execute("select pgmq.purge_queue(%s)", (kind,))
