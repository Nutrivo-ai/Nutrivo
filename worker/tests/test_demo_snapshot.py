"""T-1116: the public site's demo snapshot is the engine's own answer on the synthetic demo pack (D-33).

These tests run the engine on rows shaped as the baseline release holds them (migration 0006: every node × domain
not_encoded, with its gap). tests/test_demo_snapshot_pg.py compares the committed file with the real database."""
from __future__ import annotations

import json
import re
from typing import Any

from nutrivo_worker import demo_snapshot as ds
from nutrivo_worker.engine.core import COVERAGE_DOMAINS

NAMES = {"EU-DE": ("Germany", ("de",)), "EU-SE": ("Sweden", ("sv",)), "EU-FI": ("Finland", ("fi", "sv"))}


class _Rows:
    def __init__(self, rows: list[dict[str, Any]]):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


class BaselineConn:
    """Answers the snapshot's reads as the baseline ruleset '0000.00-empty' would, and nothing else."""

    def __init__(self, coverage_state: str = "not_encoded"):
        self.coverage_state = coverage_state

    def execute(self, sql: str, args: tuple = ()):
        s = " ".join(sql.split())
        if s.startswith("select private.latest_ruleset()"):
            return _Rows([{"id": "0000.00-empty"}])
        if "from ref.jurisdictions" in s:
            node = args[0]
            return _Rows([{"id": node, "node_type": "country", "parent_id": "EU", "languages": list(NAMES[node][1])}])
        if "from ref.ruleset_members" in s or "from ref.term_entries" in s or "from ref.particular_detectors" in s:
            return _Rows([])
        if "from ref.coverage_nodes" in s:
            node = args[1]
            return _Rows([{"domain": d, "state": self.coverage_state,
                           "gap_id": f"GAP-{node}-{d.upper()}" if self.coverage_state != "complete" else None,
                           "reason_code": "not_encoded",
                           "description": f"No rules are encoded for {d.replace('_', ' ')} in {NAMES[node][0]} yet."}
                          for d in sorted(COVERAGE_DOMAINS)])
        raise AssertionError(f"unexpected read: {s[:80]}")


def test_P01_must_1_demo_snapshot_on_the_baseline_is_not_assessed_in_every_panel_with_its_gaps():
    snap = ds.snapshot(BaselineConn())
    assert snap["ruleset_version"] == "0000.00-empty"
    assert [(p["code"], p["language"], p["node_id"]) for p in snap["panels"]] == [
        ("DE", "de", "EU-DE"), ("SV", "sv", "EU-SE"), ("FI", "fi", "EU-FI")]
    for p in snap["panels"]:
        assert p["label_state"] == "not_assessed"          # no rule, no verdict (non-negotiable 3)
        assert p["open_actions"] == 0
        assert sorted(f["gap_id"] for f in p["findings"]) == sorted(
            f"GAP-{p['node_id']}-{d.upper()}" for d in COVERAGE_DOMAINS)
        for f in p["findings"]:
            assert f["state"] == "not_assessed" and f["provenance"] == "not_assessed"
            assert f["rule_key"] is None and f["gap_id"]   # every finding carries a gap_id (non-negotiable 5)


def test_P01_must_1_a_panel_never_reads_clear_without_complete_coverage_and_applied_rules():
    # Complete coverage but no rules: nothing applied, so still not assessed, never clear.
    snap = ds.snapshot(BaselineConn("complete"))
    assert {p["label_state"] for p in snap["panels"]} == {"not_assessed"}


def test_the_snapshot_holds_no_timing_and_no_date_so_regenerating_gives_the_same_file():
    a, b = ds.dumps(ds.snapshot(BaselineConn())), ds.dumps(ds.snapshot(BaselineConn()))
    assert a == b
    text = json.dumps(json.loads(a))
    assert not re.search(r"seconds|duration|elapsed|_at\"|\d{4}-\d{2}-\d{2}T", text)


def test_the_committed_snapshot_is_the_engine_answer_on_the_baseline():
    # While no ruleset is released beyond the baseline, the committed file is exactly this answer; after a release
    # it is regenerated (`nutrivo demo-snapshot`) and tests/test_demo_snapshot_pg.py holds it to the database.
    committed = json.loads(ds.OUT.read_text(encoding="utf-8"))
    if committed["ruleset_version"] == "0000.00-empty":
        assert committed == ds.snapshot(BaselineConn())


def test_the_demo_pack_is_three_panels_one_per_market_of_its_language():
    pack = ds.load_pack()
    assert [p["code"] for p in pack["panels"]] == ["DE", "SV", "FI"]
    for p in pack["panels"]:
        assert p["language"] in NAMES[p["node_id"]][1]
        assert p["lines"], "a panel prints something"
