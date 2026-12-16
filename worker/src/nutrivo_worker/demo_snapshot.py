"""The public site's demo snapshot (T-1116, D-33, founder decisions of 30 Nov 2026 on issue #370).

The hero of nutrivo.ai shows a demo pack's three language panels "checked with real engine output on demo data only".
This runs the engine itself (engine.core.evaluate_check) on the synthetic pack in fixtures/synth/demo_pack.json, each
panel for the market of its language, against the latest released ruleset as the database holds it, and writes what
the engine answered as JSON for the web app to read at build time. Nothing here decides a state: no rule, no verdict
(non-negotiable 3); with the baseline ruleset every panel is Not assessed with its coverage gaps.

The snapshot holds no timing: the check here is not the product's timed path (upload, extraction, check), so the
site leaves out "Checked in [n] seconds" rather than print a number that is not that (decision 2). No dates either, so
regenerating against the same ruleset gives the same file; tests/test_demo_snapshot_pg.py fails when they differ.

Regenerate after a ruleset release (after G6, T-208):
    uv run nutrivo demo-snapshot   # DATABASE_URL: the database holding the released ruleset
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .engine import core
from .engine.core import Coverage, Node, Panel, Rule, TextLine
from .fixtures_runner import accepted_terms

REPO_ROOT = Path(__file__).resolve().parents[3]
PACK = REPO_ROOT / "fixtures" / "synth" / "demo_pack.json"
OUT = REPO_ROOT / "apps" / "web" / "src" / "content" / "demo-snapshot.json"

# The snapshot's own shape; the web app's reader (apps/web/src/lib/public/demo.ts) checks it.
SCHEMA = 1


def load_pack(path: Path = PACK) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def panels_of(pack: dict[str, Any]) -> tuple[Panel, ...]:
    """The pack's panels as the extraction would give them: printed lines in reading order, one text object each."""
    return tuple(
        Panel(i, p["language"], "extracted",
              lines=tuple(TextLine(t, id=f"demo-{p['code'].lower()}-{n}") for n, t in enumerate(p["lines"])),
              id=f"demo-{p['code'].lower()}")
        for i, p in enumerate(pack["panels"]))


def latest_ruleset(conn: Any) -> str:
    """The release a new check pins, from private.latest_ruleset() itself, so the snapshot and real checks agree."""
    row = conn.execute("select private.latest_ruleset() as id").fetchone()
    if row is None or row["id"] is None:
        raise RuntimeError("no released ruleset")
    return str(row["id"])


def node_inputs(conn: Any, ruleset_version: str, node_id: str) -> tuple[Node, list[Rule], list[Coverage],
                                                                       dict[str, dict[str, Any]]]:
    """The node, its rules, coverage and gaps, read as engine.store.PgCheckStore._node reads them (no product)."""
    j = conn.execute("select id, node_type, parent_id, languages from ref.jurisdictions where id = %s",
                     (node_id,)).fetchone()
    if j is None:
        raise RuntimeError(f"no jurisdiction {node_id}")
    region = j["id"] if j["node_type"] == "region" else j["parent_id"]
    node = Node(j["id"], tuple(j["languages"] or ()), region)
    rules = [Rule(r["rule_key"], r["version"], r["shape"], r["domain"], r["node_id"], r["title"],
                  r["params"] or {}, r["applicability"] or {"all": []}, r["article_ref"])
             for r in conn.execute(
                 """select m.rule_key, m.version, r.shape, r.domain, r.node_id, r.title, rv.params,
                           rv.applicability, rv.article_ref
                      from ref.ruleset_members m
                      join ref.rules r on r.rule_key = m.rule_key
                      join ref.rule_versions rv on rv.rule_key = m.rule_key and rv.version = m.version
                     where m.ruleset_version = %s and r.node_id = any(%s)
                     order by m.rule_key""",
                 (ruleset_version, [x for x in (node.id, region) if x])).fetchall()]
    rows = conn.execute(
        """select c.domain, c.state, c.gap_id, g.reason_code, g.description from ref.coverage_nodes c
             left join ref.coverage_gaps g on g.gap_id = c.gap_id
            where c.ruleset_version = %s and c.node_id = %s order by c.domain""",
        (ruleset_version, node.id)).fetchall()
    coverage = [Coverage(c["domain"], c["state"], c["gap_id"], c["reason_code"]) for c in rows]
    gaps = {c["gap_id"]: {"domain": c["domain"], "description": c["description"]} for c in rows if c["gap_id"]}
    return node, rules, coverage, gaps


def snapshot(conn: Any, pack: dict[str, Any] | None = None, ruleset_version: str | None = None) -> dict[str, Any]:
    from . import engine  # noqa: F401  registers the evaluators
    from .engine import detectors

    pack = pack or load_pack()
    version = ruleset_version or latest_ruleset(conn)
    panels = panels_of(pack)
    terms = {k: tuple(v) for k, v in accepted_terms(conn, version).items()}
    accepted_detectors = detectors.accepted(conn, version)
    out_panels = []
    for spec, panel in zip(pack["panels"], panels, strict=True):
        node, rules, coverage, gaps = node_inputs(conn, version, spec["node_id"])
        # No model in the snapshot: a rule that needs one is withheld, never passed (non-negotiable 6).
        result = core.evaluate_check(node, panel, panels, rules, coverage, terms, dict(pack["facts"]),
                                     detectors=accepted_detectors)
        out_panels.append({
            "code": spec["code"],
            "language": spec["language"],
            "language_name": spec["language_name"],
            "node_id": node.id,
            "heading": spec["lines"][0],
            "label_state": result.label_state,
            "open_actions": result.open_actions,
            "findings": [
                {"state": f["state"], "provenance": f["provenance"], "rule_key": f.get("rule_key"),
                 "gap_id": f.get("gap_id"), "domain": gaps.get(f.get("gap_id") or "", {}).get("domain"),
                 "description": gaps.get(f.get("gap_id") or "", {}).get("description"),
                 "reason_code": f.get("reason_code"), "citation": f.get("citation"), "message": f["message"]}
                for f in result.findings],
        })
    return {"schema": SCHEMA, "source": "nutrivo demo-snapshot (worker/src/nutrivo_worker/demo_snapshot.py)",
            "pack": pack["name"], "ruleset_version": version, "panels": out_panels}


def dumps(snap: dict[str, Any]) -> str:
    return json.dumps(snap, indent=2, ensure_ascii=False) + "\n"
