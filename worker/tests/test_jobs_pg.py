"""The job loop on real Postgres and pgmq: jobs created by private.enqueue, as the RPCs create them.

Runs against the local Supabase database or NUTRIVO_TEST_DATABASE_URL (tests/pgtest.py); CI's `worker` job starts it
and fails these tests rather than skip them. They use the diff_fanout queue, which they purge, and delete only the app.jobs rows they created."""
import uuid

import psycopg
import pytest
from pgtest import DSN, connect_or_skip, purge_queue, skip_no_database

from nutrivo_worker.config import Settings
from nutrivo_worker.db import WORK_APPLICATION_NAME, PgStore, connect
from nutrivo_worker.jobs import Registry, Worker, process_message, reap, sweep_lost

KIND = "diff_fanout"
S = Settings(max_attempts=5, stale_after_s=900, poll_interval_s=0.05, heartbeat_every_s=3600, reap_every_s=3600)


@pytest.fixture
def store():
    conn = connect_or_skip(connect)
    if conn.execute("select to_regnamespace('pgmq') is not null as ok").fetchone()["ok"] is False:
        skip_no_database("pgmq is not installed in this database")
    purge_queue(conn, KIND)
    yield PgStore(conn)
    conn.execute("delete from app.jobs where idempotency_key like 'test:t008:%'")
    purge_queue(conn, KIND)
    conn.close()


def enqueue(store, payload=None):
    key = f"test:t008:{uuid.uuid4()}"
    row = store.conn.execute("select private.enqueue(%s, null, %s, %s::jsonb) as id",
                             (KIND, key, psycopg.types.json.Jsonb(payload or {}))).fetchone()
    return str(row["id"])


def job(store, job_id):
    return store.conn.execute("select status, attempts, last_error, progress from app.jobs where id = %s",
                              (job_id,)).fetchone()


def queued(store, table="q"):
    return store.conn.execute(f"select message->>'job_id' as job_id from pgmq.{table}_{KIND}").fetchall()


def read_one(store):
    [msg] = store.read(KIND, 30, 1)
    return msg


def test_enqueue_is_idempotent_and_the_message_holds_only_the_job_id(store):
    key = f"test:t008:{uuid.uuid4()}"
    ids = {store.conn.execute("select private.enqueue(%s, null, %s, '{}'::jsonb) as id", (KIND, key)).fetchone()["id"]
           for _ in range(2)}
    assert len(ids) == 1
    [msg] = store.read(KIND, 30, 5)
    assert msg.body == {"job_id": str(ids.pop())}


def test_success_commits_the_state_then_deletes_the_message(store):
    job_id = enqueue(store, {"request_id": "req-1"})
    reg = Registry()
    reg.register(KIND)(lambda j, ctx: ctx.heartbeat(items=2))
    assert process_message(store, reg, read_one(store), S) == "succeeded"
    assert job(store, job_id) == {"status": "succeeded", "attempts": 1, "last_error": None, "progress": {"items": 2}}
    assert queued(store) == [] and {"job_id": job_id} not in queued(store, "a")


def test_retries_then_fails_and_archives_after_five_attempts(store):
    job_id = enqueue(store)
    reg = Registry()

    @reg.register(KIND)
    def boom(j, ctx):
        raise RuntimeError("Ingredients: chicken")

    for attempt in range(1, 6):
        msg = read_one(store)
        outcome = process_message(store, reg, msg, S)
        assert outcome == ("failed" if attempt == 5 else "retry")
        if attempt < 5:
            assert job(store, job_id)["status"] == "queued"
            store.set_vt(KIND, msg.msg_id, 0)          # skip the backoff wait
    assert job(store, job_id) == {"status": "failed", "attempts": 5, "last_error": "RuntimeError", "progress": {}}
    assert queued(store) == [] and {"job_id": job_id} in queued(store, "a")


def test_a_duplicate_message_for_a_finished_job_is_dropped(store):
    job_id = enqueue(store)
    store.conn.execute("select pgmq.send(%s, %s::jsonb)", (KIND, f'{{"job_id": "{job_id}"}}'))
    runs = []
    reg = Registry()
    reg.register(KIND)(lambda j, ctx: runs.append(j.id))
    first, second = store.read(KIND, 30, 2)
    assert process_message(store, reg, first, S) == "succeeded"
    assert process_message(store, reg, second, S) == "duplicate"
    assert runs == [job_id] and queued(store) == []


def test_a_running_job_is_busy_until_stale_then_reclaimed(store):
    job_id = enqueue(store)
    msg = read_one(store)
    assert store.claim(job_id, 900).state == "claimed"
    assert store.claim(job_id, 900).state == "busy"
    store.conn.execute("update app.jobs set updated_at = now() - interval '16 minutes' where id = %s", (job_id,))
    reclaimed = store.claim(job_id, 900)
    assert reclaimed.state == "claimed" and reclaimed.job.attempts == 2
    assert store.claim("not-a-uuid", 900).state == "missing"
    store.delete(KIND, msg.msg_id)


def test_reaper_requeues_stale_jobs_with_a_fresh_message(store):
    stale, exhausted = enqueue(store), enqueue(store)
    purge_queue(store.conn, KIND)
    store.conn.execute("update app.jobs set status = 'running', attempts = 1, updated_at = now() - interval '20 min'"
                       " where id = %s", (stale,))
    store.conn.execute("update app.jobs set status = 'running', attempts = 5, updated_at = now() - interval '20 min'"
                       " where id = %s", (exhausted,))
    reaped = {r.job_id: r.status for r in reap(store, S)}
    assert reaped == {stale: "queued", exhausted: "failed"}
    assert job(store, stale)["last_error"].startswith("Reaped") and queued(store) == [{"job_id": stale}]


def test_model_calls_rows_are_written(store):
    with store.conn.transaction(force_rollback=True):   # app.model_calls is insert-only: never leave test rows
        store.insert_model_call({"workspace_id": None, "purpose": "smoke", "provider": "bedrock",
                                 "model_id": "eu.anthropic.claude-haiku-4-5-20251001-v1:0",
                                 "prompt_version": "smoke.v1", "input_hash": "h" * 64, "output": {"answer": "OK"},
                                 "input_tokens": 230, "output_tokens": 9, "cost_eur": None, "latency_ms": 2944})
        row = store.conn.execute("select output, input_tokens from app.model_calls where input_hash = %s",
                                 ("h" * 64,)).fetchone()
    assert row == {"output": {"answer": "OK"}, "input_tokens": 230}


def test_the_worker_loop_runs_queued_jobs_end_to_end(store):
    ids = [enqueue(store) for _ in range(4)]
    reg = Registry()
    reg.register(KIND, concurrency=2)(lambda j, ctx: None)
    Worker(S, reg, lambda: PgStore.from_dsn(DSN)).run(max_idle_loops=5)
    assert [job(store, i)["status"] for i in ids] == ["succeeded"] * 4 and queued(store) == []


# ─── Incident #667: a job queued with no message ────────────────────────────────────────────────────────────────
def test_667_a_purged_message_strands_the_job_and_the_sweep_runs_it_once(store):
    """The incident's signature, then its recovery: re-sent once by the sweep, run once by the worker."""
    runs = []
    reg = Registry()
    reg.register(KIND)(lambda j, ctx: runs.append(j.id))
    # app.audit_events is insert-only: the sweep's audit rows (and anything it touches elsewhere) are rolled back.
    with store.conn.transaction(force_rollback=True):
        job_id = enqueue(store)
        store.conn.execute("select pgmq.purge_queue(%s)", (KIND,))       # the second remover, inside the rollback
        assert job(store, job_id)["status"] == "queued" and job(store, job_id)["attempts"] == 0
        assert queued(store) == [] and {"job_id": job_id} not in queued(store, "a")
        assert [r for r in sweep_lost(store, S) if r.job_id == job_id] == [], "not before lost_after_s"
        store.conn.execute("update app.jobs set updated_at = now() - interval '10 minutes' where id = %s", (job_id,))
        [resent] = [r for r in sweep_lost(store, S) if r.job_id == job_id]
        assert (resent.status, resent.resends) == ("queued", 1) and queued(store) == [{"job_id": job_id}]
        assert process_message(store, reg, read_one(store), S) == "succeeded"
        assert runs == [job_id] and queued(store) == []
        assert store.conn.execute("select resends from app.jobs where id = %s", (job_id,)).fetchone()["resends"] == 1


def test_667_a_double_send_runs_the_job_once_through_the_real_loop(store):
    """A re-send racing a message that did exist (or two sweeps) is harmless: the claim dedupes by job id."""
    ids = [enqueue(store) for _ in range(3)]
    for job_id in ids:
        store.conn.execute("select pgmq.send(%s, jsonb_build_object('job_id', %s::text))", (KIND, job_id))
    runs = []
    reg = Registry()
    reg.register(KIND, concurrency=2)(lambda j, ctx: runs.append(j.id))
    Worker(S, reg, lambda: PgStore.from_dsn(DSN)).run(max_idle_loops=5)
    assert sorted(runs) == sorted(ids), "each job ran exactly once"
    assert all(job(store, i)["status"] == "succeeded" and job(store, i)["attempts"] == 1 for i in ids)
    assert queued(store) == [] and not [m for m in queued(store, "a") if m["job_id"] in ids]


def test_667_a_test_never_purges_a_queue_while_a_worker_is_running(store):
    """The root cause's fix: a test's purge refuses while `nutrivo work` is connected, instead of stealing."""
    job_id = enqueue(store)
    worker_conn = connect(DSN, WORK_APPLICATION_NAME)
    try:
        with pytest.raises(pytest.fail.Exception, match="running worker"):
            purge_queue(store.conn, KIND)
        assert queued(store) == [{"job_id": job_id}], "the message is still there"
    finally:
        worker_conn.close()
    purge_queue(store.conn, KIND)
    assert queued(store) == []


def test_667_the_work_command_connects_under_the_name_tests_look_for():
    import pgtest

    assert WORK_APPLICATION_NAME == pgtest.WORK_APPLICATION_NAME
