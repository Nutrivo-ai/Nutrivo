"""T-1136: the GB Register of Feed Additives importer, offline against the recorded FSA answer
(tests/recordings/gb_register) and against synthetic entries. Nothing here reaches the network."""
import copy
import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from test_source_imports import FakePullStore, client

from nutrivo_worker import cli
from nutrivo_worker.sources import gb_register as gb
from nutrivo_worker.sources.http import SourceError
from nutrivo_worker.sources.imports import summary
from nutrivo_worker.sources.register import Pull

REC = Path(__file__).parent / "recordings" / "gb_register"
NOW = datetime(2027, 1, 2, 9, 0, tzinfo=UTC)
TODAY = NOW.date()
BASE = "http://data.food.gov.uk/"


class Table:
    """One register's rows in memory."""

    def __init__(self, existing=()):
        self.rows = {k: None for k in existing}

    def upsert(self, row, source_id):
        changed = self.rows.get(row.id) != (row, source_id)
        self.rows[row.id] = (row, source_id)
        return changed

    def ids(self):
        return set(self.rows)

    def closed(self):
        return None

    def withhold(self, ids):
        self.withheld = ids


def run(store=None, table=None, rec=REC):
    return gb.run(client(rec), store, table, now=lambda: NOW)


def item(n=1, *, number="9z1", status="Authorised", species="Test dogs", substance="s1", group="9z", notes=None,
         nations=("GB-ENG", "GB-SCT", "GB-WLS"), start="2020-01-01", name="Test additive", provision=False):
    phase = {"prefLabel": [status]}
    if notes:
        phase["phaseNotes"] = notes
    sub = {"@id": f"{BASE}additive/hash/{substance}"}
    if number:
        sub["idCode"] = [{"@id": f"{BASE}codespace/{number}", "code": number}]
    extra = {"transitionalProvision": [{"transitionNotes": "Test"}]} if provision else {}
    return {**extra, "@id": f"{BASE}authorisation/feedadd-{n}", "phase": phase, "description": [f"{name} [{species}]"],
            "regulatedSubstance": [sub], "speciesDescription": species,
            "regulatedUseCategory": [{"@id": f"{BASE}category/{group}", "notation": group, "prefLabel": ["Test group"]}],
            "jurisdictionDetail": [{"jurisdiction": [{"@id": f"{BASE}countries/{x}", "label": [x]}],
                                    "dateOfRegulation": start, "sourceLegislation": [{"prefLabel": f"Act {n}"}]}
                                   for x in nations]}


def pull(items, limit=gb.LIMIT):
    body = json.dumps({"meta": {"limit": limit}, "items": items}).encode()
    return Pull(gb.REGISTER, gb.NAME, gb.URL, "en", "application/json", body, "0" * 64)


def plan(*items):
    rows, skipped = gb.plan(gb.parse(pull(list(items))), TODAY)
    return rows, {o.item: o.reason for o in skipped}


# ── the recorded register ──────────────────────────────────────────────────────────────────────────
def test_every_recorded_entry_ends_visibly_and_only_authorised_ones_are_importable():
    outcomes = run()
    assert summary(outcomes) == {
        "pull": {"fetched": 1},
        "additive": {"importable": 775, "skipped:revoked": 168, "skipped:subject_to_review": 112,
                     "skipped:urgent_authorisation": 4, "skipped:no_identification_number": 393,
                     "skipped:transitional_measures": 10, "skipped:nations_differ": 2,
                     "skipped:ambiguous_identification_number": 169}}
    assert sum(1 for o in outcomes if o.kind == "additive") == 1633
    body = json.loads(run_body())
    status = {i["@id"].rsplit("/", 1)[-1]: i["phase"]["prefLabel"][0] for i in body["items"]}
    assert {status[o.item] for o in outcomes if o.status == "importable"} == set(gb.AUTHORISED)


def run_body():
    store = FakePullStore()
    run(store, Table())
    return next(iter(store.objects.values()))


def test_the_pull_is_stored_with_ogl_and_every_row_points_at_it():
    store, table = FakePullStore(), Table()
    outcomes = run(store, table)
    (row,) = store.rows.values()
    assert (row["licence"], row["retrieved_at"], row["language"]) == ("ogl", NOW, "en")
    assert next(iter(store.objects)).startswith("register/gb-feed-additives/authorisations/")
    assert {sid for _, sid in table.rows.values()} == {row["id"]}
    assert set(table.rows) == {o.id for o in outcomes if o.status == "imported"}
    assert all(r.expiry is None for r, _ in table.rows.values())          # the register gives none


def test_the_same_register_again_changes_nothing_and_an_unsupported_row_is_reported_stale():
    store, table = FakePullStore(), Table(["GONE-1"])
    first = run(store, table)
    assert [(o.id, o.reason) for o in first if o.status == "stale"] == [("GONE-1", "not_in_register")]
    assert table.withheld == ["GONE-1"]
    again = run(store, table)
    assert Counter(o.status for o in again if o.kind == "pull") == {"unchanged": 1}
    assert {o.status for o in again if o.kind == "additive"} == {"unchanged", "skipped", "stale"}


def test_patent_blue_v_where_the_nations_differ_is_never_imported():
    """docs/14 and D-48: the entry for Scotland and the transitional one for England and Wales."""
    got = {o.item: (o.status, o.reason) for o in run() if o.id == "2a131"}
    assert got["feedadd-253"] == got["feedadd-1646"] == ("skipped", "nations_differ")
    table = Table()
    run(FakePullStore(), table)
    assert "2a131" not in table.rows


# ── deciding what may be written ───────────────────────────────────────────────────────────────────
def test_entries_of_one_substance_become_one_row_with_every_species():
    rows, skipped = plan(item(12, species="Test cats"), item(3, species="Test dogs"), item(4, species="Test dogs"))
    ((entries, row),) = rows
    assert entries == ("feedadd-3", "feedadd-4", "feedadd-12") and skipped == {}
    assert (row.id, row.name, row.functional_group, row.species, row.authorising_act, row.expiry) == (
        "9z1", "Test additive", "Test group", ["Test dogs", "Test cats"], "Act 12; Act 3; Act 4", None)


@pytest.mark.parametrize("other", [{"substance": "s2"}, {"group": "8y"}, {"number": "9 Z1"}])
def test_one_number_for_different_substances_groups_or_spellings_is_not_guessed(other):
    rows, skipped = plan(item(1), item(2, **other))
    assert rows == [] and set(skipped.values()) == {"ambiguous_identification_number"} and len(skipped) == 2


@pytest.mark.parametrize("status", ["Revoked", "Subject to review", "Urgent authorisation"])
def test_a_number_a_refused_entry_gives_to_another_substance_is_not_imported(status):
    """A formula line holds only the number: it may mean the revoked product."""
    rows, skipped = plan(item(1), item(2, status=status, substance="s2"))
    assert rows == [] and skipped["feedadd-1"] == "ambiguous_identification_number"


def test_recorded_numbers_shared_with_a_revoked_or_reviewed_substance_are_not_imported():
    """3c305: one L-methionine strain is authorised and another revoked. E 141: one complex is under review."""
    table = Table()
    run(FakePullStore(), table)
    assert not {"3c305", "E 141", "E141"} & set(table.rows) and "3b606" in table.rows


@pytest.mark.parametrize(("change", "reason"), [
    ({"status": "Revoked"}, "revoked"), ({"status": "Subject to review"}, "subject_to_review"),
    ({"status": "Urgent authorisation"}, "urgent_authorisation"), ({"status": "Something new"}, "unknown_status"),
    ({"nations": ("GB-SCT",)}, "nations_differ"), ({"nations": ("GB-ENG", "GB-WLS")}, "nations_differ"),
    ({"notes": ["Transitional measures applied until 2099"]}, "transitional_measures"),
    ({"provision": True}, "transitional_measures"),
    ({"start": "2027-01-03"}, "not_yet_in_force"), ({"number": None}, "no_identification_number"),
])
def test_an_entry_not_plainly_authorised_across_great_britain_lends_nothing(change, reason):
    """Its species never join the row of an authorised entry with the same number."""
    rows, skipped = plan(item(1, species="Test dogs"), item(2, species="Test cats", **change))
    assert skipped == {"feedadd-2": reason}
    assert [r.species for _, r in rows] == [["Test dogs"]]


def test_an_article_10_entry_counts_and_one_in_force_today_does_too():
    rows, _ = plan(item(1, status="Authorised - Article 10", notes=["Re-evaluation application was received."],
                        start=TODAY.isoformat()))
    assert len(rows) == 1


# ── an answer of another shape writes nothing ──────────────────────────────────────────────────────
def broken(change):
    i = copy.deepcopy(item())
    change(i)
    return [i]


@pytest.mark.parametrize("items", [
    [], [item(1), item(1)], broken(lambda i: i.pop("phase")), broken(lambda i: i.pop("jurisdictionDetail")),
    broken(lambda i: i["phase"].update(prefLabel=["Authorised", "Revoked"])),
    broken(lambda i: i.update(regulatedSubstance=[])), broken(lambda i: i.update(regulatedUseCategory="9z")),
    broken(lambda i: i["jurisdictionDetail"][0].update(dateOfRegulation="soon")), ["text"],
])
def test_an_unexpected_shape_is_refused(items):
    with pytest.raises(SourceError) as exc:
        gb.parse(pull(items))
    assert exc.value.reason == "unexpected_shape"


def test_an_answer_that_may_be_cut_short_is_refused(monkeypatch):
    with pytest.raises(SourceError, match="cut short"):
        gb.parse(pull([item()], limit=100))                                # the server applied its own limit
    monkeypatch.setattr(gb, "LIMIT", 2)
    with pytest.raises(SourceError, match="cut short"):
        gb.parse(pull([item(1), item(2)], limit=2))


def test_a_failed_pull_writes_nothing(tmp_path):
    store, table = FakePullStore(), Table(["KEPT"])
    outcomes = run(store, table, rec=tmp_path)
    assert [(o.kind, o.status) for o in outcomes] == [("pull", "failed")]
    assert store.rows == {} and set(table.rows) == {"KEPT"}


def test_cli_dry_run_from_the_recording(capsys):
    assert cli.main(["sources", "import", "gb-additives", "--dry-run", "--replay", str(REC)]) == 0
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["summary"]["pull"] == {"fetched": 1} and last["requests"] == 1


def test_dates_are_read_as_dates():
    assert gb.parse(pull([item(start="2024-12-20")]))[0].in_force_from == date(2024, 12, 20)
