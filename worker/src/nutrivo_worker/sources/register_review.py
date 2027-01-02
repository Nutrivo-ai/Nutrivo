"""After each EU Register of Feed Additives pull: the accepted additive rules whose register rows changed (T-216, Q4).

Founder decision on #426 (7 Dec 2026): a new register pull does not mark accepted rule versions for review; a person
re-runs extraction for a new rule version. So that person sees what to review, `nutrivo sources import additives`
prints this report after every pull that writes (never on a dry run).

- **Rows.** `ref.feed_additives` is read before and after the import, every column the import writes. A row is
  `added` (new), `changed` (any of those columns differ) or `stale` (the pull no longer supports it; left in place).
- **Rules.** The latest accepted version of each `additive_condition` rule (ref.rules, ref.rule_versions). A rule's
  register rows are the rows whose species strings, before or after the pull, include one of the strings its accepted
  `species_wordings` lists for dog or cat: those are the rows the rule judges as authorised.
- **One register.** Rows and rules are those of the register pulled (T-1136): a GB pull never reports an EU rule.
- **Read only.** The report changes nothing: no rule version, candidate or decision is written. Automatic marking for
  review comes later. Ids and register strings only; no customer data.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from psycopg.rows import dict_row

from ..markup import strip_markup

REPORT = "accepted_additive_rules_register_changed"
Change = Literal["added", "changed", "stale"]


@dataclass(frozen=True)
class RegisterRow:
    """The columns of ref.feed_additives a register import writes (register.PgAdditiveTable.upsert)."""
    name: str | None
    functional_group: str | None
    species: tuple[str, ...]
    authorising_act: str | None
    expiry: str | None
    source_id: str | None


@dataclass(frozen=True)
class AcceptedRule:
    rule_key: str
    version: int
    species: frozenset[str]          # every string the accepted species_wordings lists, dog and cat


@dataclass
class RuleReport:
    rule_key: str
    version: int
    rows: list[dict[str, str]] = field(default_factory=list)   # {"id", "change"}

    def as_dict(self) -> dict[str, Any]:
        return {"report": REPORT, **asdict(self)}


def species_of(params: Any) -> frozenset[str]:
    """The strings an accepted additive rule's `species_wordings` lists for dog and cat (Q2: no other key counts)."""
    wordings = params.get("species_wordings") if isinstance(params, dict) else None
    if not isinstance(wordings, dict):
        return frozenset()
    return frozenset(strip_markup(s) for k in ("dog", "cat") for s in (wordings.get(k) or []) if isinstance(s, str))


def changes(before: Mapping[str, RegisterRow], after: Mapping[str, RegisterRow],
            stale: Iterable[str]) -> dict[str, Change]:
    """Row id → how this pull changed it. A stale row is reported as stale even when it is otherwise unchanged."""
    out: dict[str, Change] = {}
    for rid, row in after.items():
        if rid not in before:
            out[rid] = "added"
        elif before[rid] != row:
            out[rid] = "changed"
    for rid in stale:
        out[rid] = "stale"
    return out


def report(rules: Iterable[AcceptedRule], before: Mapping[str, RegisterRow], after: Mapping[str, RegisterRow],
           stale: Iterable[str]) -> list[RuleReport]:
    """Every accepted additive rule with the changed register rows that carry one of its accepted species strings,
    ordered by rule key; rules with no such row are left out."""
    changed = changes(before, after, stale)
    out = []
    for rule in sorted(rules, key=lambda r: r.rule_key):
        rows = []
        for rid in sorted(changed):
            strings = set(before[rid].species if rid in before else ()) | set(after[rid].species if rid in after
                                                                                else ())
            if {strip_markup(x) for x in strings} & rule.species:   # T-231: raw HTML is not wording
                rows.append({"id": rid, "change": changed[rid]})
        if rows:
            out.append(RuleReport(rule.rule_key, rule.version, rows))
    return out


# ── Postgres (service role; staff tooling only) ───────────────────────────────────────────────────────────
def read_rows(conn, jurisdiction: str) -> dict[str, RegisterRow]:  # type: ignore[no-untyped-def]
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute("""select id, name, functional_group, species, authorising_act, expiry::text as expiry,
                                     source_id::text as source_id
                                from ref.feed_additives where jurisdiction = %s""", (jurisdiction,)).fetchall()
    return {r["id"]: RegisterRow(r["name"], r["functional_group"], tuple(x for x in (r["species"] or []) if x),
                                 r["authorising_act"], r["expiry"], r["source_id"]) for r in rows}


def read_accepted_rules(conn, jurisdiction: str) -> list[AcceptedRule]:  # type: ignore[no-untyped-def]
    """The latest accepted version of each additive_condition rule that reads this jurisdiction's register: a rule held
    on the jurisdiction or on a node under it (T-1136)."""
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute("""select distinct on (v.rule_key) v.rule_key, v.version, v.params
                                from ref.rule_versions v join ref.rules r using (rule_key)
                                join ref.jurisdictions j on j.id = r.node_id
                               where r.shape = 'additive_condition' and v.status = 'accepted'
                                 and %s in (j.id, j.parent_id)
                               order by v.rule_key, v.version desc""", (jurisdiction,)).fetchall()
    return [AcceptedRule(r["rule_key"], r["version"], species_of(r["params"])) for r in rows]
