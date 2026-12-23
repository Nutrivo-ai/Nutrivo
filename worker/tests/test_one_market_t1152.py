"""T-1152 (D-49, docs/26 section 4): a region with one market (NO-NO, CH-CH) prints the market's name only, never
"NO · NO", and a NO-NO or CH-CH report or share never names the European Union. Names and rules are synthetic, never
law."""
import re
from datetime import UTC, date, datetime

import pytest
from test_report import ISSUED, fixture_events, text_of

from nutrivo_worker import email_templates as et
from nutrivo_worker.jurisdiction import is_one_market, market_label
from nutrivo_worker.reporting import model as m
from nutrivo_worker.reporting import render as r

ONE = [("NO-NO", "Norway", "nb", "Norwegian Bokmål"), ("CH-CH", "Switzerland", "de", "German")]
NEVER = re.compile(r"European Union|\bEU\b|NO · NO|CH · CH")


def one_market_model(node_id: str, name: str, language: str) -> dict:
    ev, sn = fixture_events()
    ev.check.update(node_id=node_id, language=language)
    ev.siblings[:] = [{**ev.siblings[0], "node_id": node_id, "language": "fr" if node_id == "CH-CH" else "nb"}]
    sn = sn.__class__(**{**sn.__dict__, "node_name": name, "node_names": {node_id: name}})
    return m.build(ev, sn, ref="ABCDEFGHIJKLMNOPQRSTUVWXYZ", issued_at=ISSUED, workspace_id="00000000-0000-0000-0000-000000000009")


def test_T1152_market_label_names_a_regions_only_market():
    """T-1152: NO-NO reads Norway and CH-CH Switzerland; every other market keeps REGION · CODE."""
    assert market_label("NO-NO") == "Norway" and market_label("CH-CH") == "Switzerland"
    assert market_label("NO-NO", "Norge") == "Norge"
    assert market_label("NO") == "Norway" and market_label("CH") == "Switzerland"
    assert market_label("EU-FR") == "EU · FR" and market_label("US-TX") == "US · TX" and market_label("EU") == "EU"
    assert is_one_market("CH-CH") and not is_one_market("EU-DE") and not is_one_market("EU")
    assert et.market_code("NO-NO") == "Norway" and et.market_code("EU-FR") == "EU · FR"


@pytest.mark.parametrize(("node_id", "name", "language", "language_name"), ONE)
def test_T1152_a_no_no_or_ch_ch_report_never_names_the_european_union(node_id, name, language, language_name):
    """T-1152: the report PDF of a NO-NO or CH-CH check names its market and its panel's language, never the EU and
    never "NO · NO"."""
    doc = one_market_model(node_id, name, language)
    html = r.to_html(doc)
    text = text_of(r.render(doc))
    for out in (html, text):
        assert name in out
        assert not NEVER.search(out), NEVER.search(out)
    assert language_name.lower() in text.lower()


@pytest.mark.parametrize(("node_id", "name", "language", "language_name"), ONE)
def test_T1152_a_no_no_or_ch_ch_share_never_names_the_european_union(node_id, name, language, language_name):
    """T-1152: the shared report's email and a rule change for a NO-NO or CH-CH market never name the EU or
    "NO · NO"."""
    summary = et.ReportSummary(product="Laks Voksen 12 kg", ruleset_version="2026.12",
                               checked_at=datetime(2026, 12, 22, 9, tzinfo=UTC), markets=1, panels=1, clear=0,
                               action=0, not_assessed=6, blocked=0)
    shared = et.report(to="r@example.test", sender="Ingrid", workspace="Fjord Petfood AS", summary=summary,
                       url="https://app.example.test/share/x")
    changed = et.rule_changed(to="r@example.test", effect_type="new_obligation", held_in=name,
                              rule_title="Synthetic rule", effective_from=date(2027, 1, 1),
                              recipes=["Laks Voksen 12 kg"], markets=[node_id], url="https://app.example.test/x",
                              today=date(2026, 12, 23))
    for email in (shared, changed):
        for part in (email.subject, email.html, email.text):
            assert not NEVER.search(part), (part, NEVER.search(part))
    assert name in changed.text
