"""T-1148 on real Postgres: each market reads the catalogue of feed materials of its own node or region, and the EU
import touches no other catalogue. Synthetic rows only, rolled back with the test."""
import psycopg
import pytest
from test_additive_registers_pg import DE, GB, NI, PARAMS, conn, one  # noqa: F401  (conn is a fixture)

from nutrivo_worker.engine.core import Node, Panel, Rule, RuleContext, additives_at, facts_for
from nutrivo_worker.engine.envelope import build_node
from nutrivo_worker.engine.envelope_store import PgEnvelopeStore
from nutrivo_worker.engine.quantitative import additive_condition
from nutrivo_worker.engine.store import PgCheckStore
from nutrivo_worker.sources.catalogue import MaterialRow, PgMaterialTable

NUMBER = "99.99.1"
NO, CH = Node("NO-NO", ("nb",), "NO"), Node("CH-CH", ("de", "fr", "it"), "CH")


@pytest.fixture
def two(conn):  # noqa: F811
    """The same connection as the contract step will leave it: two catalogues may stand side by side. Rolled back."""
    conn.execute("alter table app.formula_lines drop constraint formula_lines_feed_material_ref_fkey")
    conn.execute("alter table ref.feed_materials drop constraint feed_materials_eu_until_contract,"
                 " drop constraint feed_materials_pkey")
    return conn


def material(conn, jurisdiction, number=NUMBER):  # noqa: F811
    conn.execute("insert into ref.feed_materials (jurisdiction, number, names) values (%s, %s, '{\"en\": \"Test\"}')",
                 (jurisdiction, number))


def product(conn, *numbers):  # noqa: F811
    ws = one(conn, "insert into app.workspaces (name) values ('T-1148') returning id")["id"]
    family = one(conn, "insert into app.families (workspace_id, name) values (%s, 'F') returning id", ws)["id"]
    pid = one(conn, "insert into app.products (workspace_id, family_id, name, stage) values (%s, %s, 'P', 'brief')"
                    " returning id", ws, family)["id"]
    for i, number in enumerate(numbers, 1):
        conn.execute("insert into app.formula_lines (workspace_id, product_id, position, ingredient,"
                     " feed_material_jurisdiction, feed_material_ref) values (%s, %s, %s, 'Test', 'EU', %s)",
                     (ws, pid, i, number))
    return str(pid)


def read(conn, pid, node):  # noqa: F811
    """What a market reads of the formula, the same for a check and for an envelope."""
    check, envelope = (additives_at(lines, node) for lines in
                       (PgCheckStore(conn)._additives(pid), PgEnvelopeStore(conn)._additives(pid, None)))
    assert check == envelope
    return check


@pytest.mark.parametrize(("held", "knows"), [(["EU"], {"EU-DE"}), (["UK-GB"], {"UK-GB"}), (["EU", "UK-GB"], {"EU-DE", "UK-GB"})])
def test_a_market_reads_a_feed_material_in_its_own_catalogue_only(two, held, knows):
    for j in held:
        material(two, j)
    pid = product(two, NUMBER)
    rule = Rule("TEST.T1148", 1, "additive_condition", "composition", "EU", "Synthetic", PARAMS, {"all": []}, "TEST")
    for node in (DE, GB, NI, NO, CH):
        assert read(two, pid, node) == ([] if node.id in knows else None)
        facts = {"species": "dog", "additives": PgCheckStore(two)._additives(pid)}
        panel = Panel(0, node.languages[0], "extracted", id="p")
        ctx = RuleContext(rule, panel, (panel,), node, {}, facts_for(facts, node, panel))
        # not in this market's catalogue: the line may be an additive, so the rule is withheld, never not applicable
        assert additive_condition(ctx).outcome == ("not_applicable" if node.id in knows else "withheld")
        kinds = [i["kind"] for i in build_node(node, [rule], [], {}, facts).items]
        assert kinds == ([] if node.id in knows else ["not_assessed"])


def test_one_material_a_market_does_not_know_withholds_its_whole_formula(two):
    for j in ("EU", "UK-GB"):
        material(two, j)
    material(two, "EU", "99.99.2")
    pid = product(two, NUMBER, "99.99.2")
    assert read(two, pid, DE) == [] and read(two, pid, GB) is None


def test_the_eu_import_changes_and_counts_eu_rows_only(two):
    material(two, "UK-GB")
    material(two, "UK-GB", "99.99.2")
    source = one(two, "insert into ref.sources (kind, celex, url, title, language, sha256, storage_path, retrieved_at,"
                      " licence) values ('eurlex', 'TEST-T1148', 'https://example.test', 'T', 'en', repeat('a', 64),"
                      " 'test/t1148', now(), 'eu_reuse') returning id")["id"]
    eu, gb = PgMaterialTable(two, "EU"), PgMaterialTable(two, "UK-GB")
    assert eu.upsert(MaterialRow(NUMBER, {"en": "EU name"}, None, []), source) is True
    assert eu.upsert(MaterialRow(NUMBER, {"en": "EU name"}, None, []), source) is False
    assert NUMBER in eu.numbers() and "99.99.2" not in eu.numbers() and gb.numbers() == {NUMBER, "99.99.2"}
    names = two.execute("select jurisdiction, names ->> 'en' as name from ref.feed_materials where number = %s"
                        " order by 1", (NUMBER,)).fetchall()
    assert [tuple(r.values()) for r in names] == [("EU", "EU name"), ("UK-GB", "Test")]


def test_no_other_catalogue_stands_until_the_contract_step(conn):  # noqa: F811
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        material(conn, "UK-GB")
