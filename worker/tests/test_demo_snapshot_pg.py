"""T-1116 on real Postgres: the snapshot the public site's hero reads is what the engine answers today on the demo pack
against the latest released ruleset (D-33, founder decision 2 on issue #370). When a release changes the answer, this
fails until the snapshot is regenerated with `uv run nutrivo demo-snapshot`: the site never shows a stale or invented
state. Read only."""
import json

import psycopg
from pgtest import DSN, skip_no_database
from psycopg.rows import dict_row

from nutrivo_worker import demo_snapshot as ds


def test_P01_must_1_the_committed_demo_snapshot_is_the_engine_answer_on_the_released_ruleset():
    try:
        conn = psycopg.connect(DSN, row_factory=dict_row, connect_timeout=10)
    except psycopg.OperationalError:
        skip_no_database()
    try:
        live = ds.snapshot(conn)
    finally:
        conn.rollback()
        conn.close()
    committed = json.loads(ds.OUT.read_text(encoding="utf-8"))
    assert committed == live, "regenerate: (cd worker && uv run nutrivo demo-snapshot)"
    for p in live["panels"]:
        if p["label_state"] == "clear":   # verdict_guard's rule, read back: clear needs every domain complete
            assert not any(f["state"] == "not_assessed" for f in p["findings"])
