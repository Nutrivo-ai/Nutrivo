"""T-222: grouping, collapsing, scope and dedupe of the Nutrion worklist, on synthetic records (no Nutrion content)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import nutrion_targets as nt

FORBIDDEN = ["SENTINEL-STATEMENT", "SENTINEL-NOTE", "SENTINEL-CITED", "SENTINEL-PARAM", "blocker", "ai_dual_verified"]


def rec(uid, celex, article, check_type="presence", domain="feed_labelling", classes=("complete",), juris=("EU",),
        instrument=None):
    return {
        "rule_uid": uid, "jurisdictions": list(juris), "domain": domain, "check_type": check_type,
        "applies_to": {"product_classes": list(classes)}, "severity_default": "blocker",
        "statement": "SENTINEL-STATEMENT", "interpretive_note": "SENTINEL-NOTE",
        "check_params": {"element": "SENTINEL-PARAM", "min": 9.9},
        "verification": {"status": "ai_dual_verified"},
        "source": {"instrument": instrument or "Reg (EC) 767/2009", "article": article, "celex": celex,
                   "cited_text": "SENTINEL-CITED"},
    }


SOURCES = {(2009, 767): "32009R0767", (2017, 2279): "32017R2279", (1976, 211): "31976L0211",
           (2020, 354): "32020R0354"}


def target(key, source, shape="mandatory_particular"):
    return nt.Target(key, "eu-core.yaml", shape, tuple((a, loc) for a, loc in nt.parse_refs(source) if a))


def build(records, targets=()):
    return nt.build([nt.rule_from_json(r) for r in records], SOURCES, list(targets))


class Parsing(unittest.TestCase):
    def test_T222_parses_target_citations(self):
        refs = nt.parse_refs("Reg. 767/2009, Art. 15(c) (approval number, with Reg. 183/2005 Art. 10) and "
                             "Art. 17(1)(c) (producer)")
        self.assertEqual(refs, [((2009, 767), ("art:15", "p:c")), ((2005, 183), ("art:10",)),
                                ((2009, 767), ("art:17", "p:1", "p:c"))])
        refs = nt.parse_refs("Reg. 767/2009, Art. 17(1)(a) (species) and 17(1)(b) (use, with Annex II point 4 "
                             "where applicable)")
        self.assertEqual([loc for _, loc in refs],
                         [("art:17", "p:1", "p:a"), ("art:17", "p:1", "p:b"), ("annex:II", "pt:4")])
        self.assertEqual([loc for _, loc in nt.parse_refs("Reg. (EC) No 1831/2003, Art. 3(1)(a) and (b)")],
                         [("art:3", "p:1", "p:a"), ("art:3", "p:1", "p:b")])
        self.assertEqual(nt.parse_refs("Reg. 767/2009, Annex VII (Chapter II, point 1, compound feed)"),
                         [((2009, 767), ("annex:VII", "ch:II", "pt:1"))])
        self.assertEqual(nt.parse_refs("Dir. 76/211/EEC, Annex I point 3.1, as amended"),
                         [((1976, 211), ("annex:I", "pt:3.1"))])

    def test_T222_parses_nutrion_articles(self):
        self.assertEqual([loc for _, loc in nt.parse_refs("15(d)")], [("art:15", "p:d")])
        self.assertEqual([loc for _, loc in nt.parse_refs("14(1), 14(2)")], [("art:14", "p:1"), ("art:14", "p:2")])
        self.assertEqual([loc for _, loc in nt.parse_refs("Annex, Part B, entry 12 (column 6)")],
                         [("annex:", "part:B", "entry:12")])
        self.assertEqual([loc for _, loc in nt.parse_refs("Annex VIII, Chapter II, point 2(b)(vii)")],
                         [("annex:VIII", "ch:II", "pt:2", "p:b", "p:vii")])

    def test_T222_act_ids(self):
        self.assertEqual(nt.act_id("767", "2009"), (2009, 767))
        self.assertEqual(nt.act_id("2017", "2279"), (2017, 2279))
        self.assertEqual(nt.act_id("1831", "2003"), (2003, 1831))
        self.assertEqual(nt.act_id("76", "211"), (1976, 211))
        self.assertEqual(nt.celex_id("31976L0211"), (1976, 211))


class Grouping(unittest.TestCase):
    def test_T222_collapses_per_class_and_per_market_copies(self):
        wl = build([
            rec("A-BATCH", "32009R0767", "15(d)"),
            rec("A-SUPPLEMENT-BATCH", "32009R0767", "15(d)", classes=("supplement",)),
            rec("A-PARNUT-BATCH", "32009R0767", "18, 15(d)", domain="parnut", classes=("parnut",)),
            rec("L-AT", "32009R0767", "14(1)", "language_coverage", "language", juris=("AT",)),
            rec("L-DE", "32009R0767", "14(1)", "language_coverage", "language", juris=("DE",)),
        ])
        self.assertEqual([(r["group"].locus_text(), r["uids"]) for r in wl.proposed], [
            ("Art. 14(1)", ["L-AT", "L-DE"]),
            ("Art. 15(d)", ["A-BATCH", "A-PARNUT-BATCH", "A-SUPPLEMENT-BATCH"]),
        ])
        self.assertEqual([(r["shape"], r["domain"]) for r in wl.proposed],
                         [("mandatory_particular", "language"), ("mandatory_particular", "mandatory_particulars")])
        self.assertEqual(wl.parnut, [])

    def test_T222_amending_act_groups_under_the_act_it_replaces(self):
        wl = build([rec("ANNEX7", "32017R2279", "Annex VII Chapter I point 1", "presence", "additives",
                        instrument="Reg (EC) 767/2009 Annex VII (as replaced by Reg (EU) 2017/2279)")])
        self.assertEqual(wl.proposed[0]["group"].act, (2009, 767))
        self.assertEqual(wl.proposed[0]["domain"], "composition")

    def test_T222_a_uid_that_would_break_the_table_stops_the_run(self):
        for bad in ["A|B", "A`B", "A\nB", "", " A"]:
            with self.assertRaises(ValueError):
                nt.rule_from_json(rec(bad, "32009R0767", "Art. 17(1)"))
        self.assertEqual(nt.rule_from_json(rec("EU-767-ART17.1:a/b_c", "32009R0767", "Art. 17(1)")).uid,
                         "EU-767-ART17.1:a/b_c")


class Scope(unittest.TestCase):
    def test_T222_drops_acts_not_in_sources(self):
        wl = build([rec("GREEN", "32024L0825", "Article 1(2)(b)", "llm_judgement", "green_claims"),
                    rec("BATCH", "32009R0767", "15(d)")])
        self.assertEqual(list(wl.out_of_scope), [(2024, 825)])
        self.assertEqual([r["uids"] for r in wl.proposed], [["BATCH"]])

    def test_T222_parnut_specific_formats_and_judgements_go_to_their_lists(self):
        wl = build([
            rec("P-STATEMENT", "32009R0767", "18(b)", domain="parnut", classes=("parnut",)),
            rec("P-354", "32020R0354", "Annex, Part A, point 5", "format", "parnut", classes=("parnut",)),
            rec("FMT", "31976L0211", "Annex I, point 3.1", "format", "weights_measures"),
            rec("JUDGE", "32009R0767", "16(1)(a)", "llm_judgement", "feed_materials"),
            rec("CLAIM", "32009R0767", "13(1)", "llm_judgement", "claims"),
            rec("HEIGHT", "31976L0211", "Annex I, point 3.1", "numeric_threshold", "weights_measures"),
            rec("ODD", "32009R0767", "19", "something_new"),
        ])
        self.assertEqual(sorted(u for g in wl.parnut for u in g.uids), ["P-354", "P-STATEMENT"])
        self.assertEqual([r["uids"] for r in wl.formats], [["FMT"]])
        self.assertEqual([r["uids"] for r in wl.judgements], [["JUDGE"]])
        shapes = {r["uids"][0]: (r["shape"], r["domain"]) for r in wl.proposed}
        self.assertEqual(shapes, {"CLAIM": ("claim_judgement", "claims_wording"),
                                  "HEIGHT": ("character_height", "type_geometry"),
                                  "ODD": (nt.NO_SHAPE, "mandatory_particulars")})
        for shape, domain in shapes.values():
            self.assertIn(shape, nt.SHAPES | {nt.NO_SHAPE})
            self.assertIn(domain, nt.DOMAINS | {nt.NO_DOMAIN})


class Dedupe(unittest.TestCase):
    def test_T222_drops_what_an_existing_target_names(self):
        targets = [target("EU.767.BATCH", "Reg. 767/2009, Art. 15(d) (batch)"),
                   target("EU.767.ADDITIVES", "Reg. 767/2009, Art. 15(f) with Annex VII Chapter I"),
                   target("EU.767.SPECIES", "Reg. 767/2009, Art. 17(1)(a) (species)")]
        wl = build([
            rec("BATCH", "32009R0767", "15(d)"),                       # equal locus
            rec("ADD", "32017R2279", "Annex VII Chapter I point 4", "presence", "additives",
                instrument="Reg (EC) 767/2009 Annex VII (as replaced by Reg (EU) 2017/2279)"),  # inside the target
            rec("WHOLE17", "32009R0767", "17"),                        # around the target
            rec("OTHER", "32009R0767", "15(e)"),                       # sibling point: not named
            rec("OTHERACT", "31976L0211", "Annex I, point 3.1"),       # same-looking locus, other act
        ], targets)
        self.assertEqual({r["uids"][0]: r["covered_by"] for r in wl.covered},
                         {"BATCH": ["EU.767.BATCH"], "ADD": ["EU.767.ADDITIVES"], "WHOLE17": ["EU.767.SPECIES"]})
        self.assertEqual(sorted(r["uids"][0] for r in wl.proposed), ["OTHER", "OTHERACT"])

    def test_T222_a_group_is_covered_only_when_every_locus_is(self):
        wl = build([rec("LEG", "32009R0767", "14(1), 14(2)")],
                   [target("EU.767.LANGUAGE", "Reg. 767/2009, Art. 14(1) (language)")])
        self.assertEqual(wl.covered, [])
        self.assertEqual(wl.proposed[0]["near"], ["EU.767.LANGUAGE"])

    def test_T222_format_and_judgement_rules_are_never_dropped_as_covered(self):
        wl = build([rec("DATE", "32009R0767", "17(1)(d)", "format"),
                    rec("ORDER", "32009R0767", "17(1)(d)", "llm_judgement"),
                    rec("LIFE", "32009R0767", "17(1)(d)")],
                   [target("EU.767.MSL", "Reg. 767/2009, Art. 17(1)(d) (minimum storage life)")])
        self.assertEqual([r["uids"] for r in wl.covered], [["LIFE"]])
        self.assertEqual([(r["uids"], r["near"]) for r in wl.formats], [(["DATE"], ["EU.767.MSL"])])
        self.assertEqual([(r["uids"], r["near"]) for r in wl.judgements], [(["ORDER"], ["EU.767.MSL"])])

    def test_T222_term_groups_count_as_targets(self):
        with tempfile.TemporaryDirectory() as d:
            core, terms = Path(d, "eu-core.yaml"), Path(d, "eu-core-terms.yaml")
            core.write_text("targets: []\n")
            terms.write_text("groups:\n  - group: EU.767.TERMS.HEADING_ADDITIVES\n    kind: heading\n"
                             "    candidate_source: Reg. 767/2009, Art. 15(f) (the heading)\n    terms: []\n")
            wl = build([rec("HEAD", "32009R0767", "15(f)")], nt.load_targets(core, terms))
        self.assertEqual(wl.covered[0]["covered_by"], ["EU.767.TERMS.HEADING_ADDITIVES"])


class Output(unittest.TestCase):
    def test_T222_output_has_the_header_every_uid_once_and_no_content(self):
        records = [rec("BATCH", "32009R0767", "15(d)"), rec("NEW", "32009R0767", "13(1)", "llm_judgement", "claims"),
                   rec("P", "32009R0767", "18(b)", domain="parnut", classes=("parnut",)),
                   rec("G", "32025R0040", "Article 12(1)", "llm_judgement", "ppwr"),
                   rec("F", "32009R0767", "17(1)(d)", "format"),
                   rec("J", "32009R0767", "16(1)(a)", "llm_judgement", "feed_materials")]
        with tempfile.TemporaryDirectory() as d:
            rules = Path(d, "nutrion", nt.RULES_DIR)
            rules.mkdir(parents=True)
            for r in records:
                Path(rules, r["rule_uid"] + ".json").write_text(json.dumps(r))
            out = Path(d, "out.md")
            nt.main([str(Path(d, "nutrion")), "--out", str(out)])
            md = out.read_text()
        self.assertIn("This file is not content", md)
        self.assertIn("Nutrion uids are opaque identifiers", md)
        self.assertIn("checked by a person against Nutrivo's own stored consolidated text (T-223)", md)
        self.assertIn("nothing in it marks coverage", md)
        for heading in ("## Proposed targets", "## PARNUT-specific labelling rules", "## Out-of-scope acts",
                        "## Format rules", "## Non-claim judgement rules"):
            self.assertIn(heading, md)
        for r in records:
            self.assertEqual(md.count(f"`{r['rule_uid']}`"), 1, r["rule_uid"])
        for s in FORBIDDEN:
            self.assertNotIn(s, md)
        self.assertNotIn("9.9", md)


if __name__ == "__main__":
    unittest.main()
