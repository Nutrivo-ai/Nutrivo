"""Evaluators for mandatory_particular and prescribed_wording (docs/05 §Shapes), and their registration in the
fixtures runner. Both are deterministic and judge only the printed text of the panel, in the panel's own language,
against the accepted term register entries for that language (BE-11, BE-22). Nothing is translated, and a value the
rule or the register does not give is withheld with `data_missing`, never assumed.

mandatory_particular
  params: `particular`, `conditions` (extraction), `detect.term_keys` (term register keys whose printed term shows the
  particular is present) and/or `detect.detector_keys` (accepted structured detectors, D-46), `scope`:
  `each_panel_in_node_language` (default: judged on each panel printed in one of the node's languages; not
  applicable on other panels) or `any_panel` (present when printed on any panel of the artwork, each in its own
  language). Passed when a linked term is printed or a linked detector matches (an info finding records the
  detector's match and its text object). Failed only when the rule links terms alone, is not conditional, and no
  term is printed; a detector's miss is withheld `not_detected`, and a conditional particular never fails.
prescribed_wording
  params: `term_key`, `alternative_term_keys` (register keys of wordings also permitted), `match`: `case_folded`
  (default) or `exact`. Judged on each panel printed in one of the node's languages (not applicable on other panels).
  Failed when neither the register entry for the panel's language nor an alternative's entry in that language is
  printed. The extraction's own `wordings` and `alternatives` are source text and are never matched (D-31): only
  register entries in the panel's language are, so a wording in another language can never pass a panel.
Matching is on NFC text with whitespace collapsed.

claim_judgement fixtures (#209 Q4, decided 7 Nov 2026; D-47, T-227) are judged by the engine's own claim_judgement
evaluator on recorded judgements: `nutrivo_worker.models` in replay mode (worker/tests/cassettes/claim_judgement/), so a
fixture run never calls a live model and gives the same result everywhere. `MODELS_MODE=record` is the only override, for
a person recording cassettes on dev. A fixture any of whose judgements has no cassette is withheld `evaluator_missing`,
never matched. The check-time harness threshold (#209 Q1, open) is not asked here: a fixture run proves the rule's
params on recorded judgements for the release gate (K05), and a real check still withholds the rule
`claim_not_evaluated` until a threshold record exists."""
from __future__ import annotations

from typing import Any

from .. import fixtures_runner as fr
from ..config import Settings
from ..errors import CassetteMissing, SafeError
from ..jurisdiction import detectors_for, terms_for
from ..models import Models
from . import detectors
from .core import (
    DATA_MISSING,
    DETECTOR_AMBIGUOUS,
    NOT_DETECTED,
    Coverage,
    Node,
    Panel,
    Rule,
    RuleContext,
    RuleResult,
    TextLine,
    evaluate_rule,
    evaluator,
    facts_for,
    find_printed,
)

SCOPES = ("each_panel_in_node_language", "any_panel")
MATCHES = ("case_folded", "exact")


class InvalidParams(SafeError):
    """The rule's params are not of its shape: withheld as an evaluator error, never passed."""


def _withheld(reason: str = DATA_MISSING) -> RuleResult:
    return RuleResult("withheld", reason)


def _terms(ctx: RuleContext, keys: list[str], language: str | None) -> list[str]:
    if not language:
        return []
    return [t for k in keys for t in ctx.terms.get((k, language), ())]


def _passed(line: TextLine | None) -> RuleResult:
    return RuleResult("passed", text_object_id=line.id if line else None, bbox_mm=line.bbox_mm if line else None)


def _key_list(detect: dict[str, Any], field: str) -> list[str] | None:
    """detect's term_keys or detector_keys: None when absent; [] (unusable) when not a non-empty list of keys."""
    if field not in detect:
        return None
    keys = detect[field]
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and k for k in keys):
        return []
    return keys


def _absent(ctx: RuleContext, particular: str, detector_reason: str | None, where: str) -> RuleResult:
    """What a panel that shows none of the linked evidence gets. A detector's miss proves nothing (D-46): withheld
    `not_detected`, never failed; several quantities where one is needed are withheld `detector_ambiguous` (#418,
    15 Dec 2026). A rule that links detectors none of which serves the panel, or a conditional particular (its
    extraction `conditions` are not empty: "if available"), never fails on absence either: withheld `data_missing`.
    Only a term-linked, unconditional particular fails."""
    params = ctx.rule.params
    if detector_reason:
        return _withheld(detector_reason)
    if "detector_keys" in params["detect"] or params.get("conditions"):
        return _withheld()
    return RuleResult("failed", message=f"{particular}: not found {where}.")


def _evidence(ctx: RuleContext, panel: Panel, term_keys: list[str], detector_keys: list[str]
              ) -> tuple[bool | None, TextLine | None, str | None, str | None]:
    """(found, line, detected_by, detector_reason) on one panel; found is None when nothing linked serves its
    language (no accepted term entry and no accepted detector). detector_reason, when detectors were tried and none
    matched once: `detector_ambiguous` if one matched several times, else `not_detected`."""
    wordings = _terms(ctx, term_keys, panel.language)
    dets = detectors.for_language(ctx.detectors, detector_keys, panel.language)
    if not wordings and not dets:
        return None, None, None, None
    if wordings:
        found, line = find_printed(panel, wordings)
        if found:
            return True, line, None, None
    ambiguous = False
    for d in dets:
        outcome, line = detectors.match(panel, d)
        if outcome == "one":
            return True, line, d.kind, None
        ambiguous = ambiguous or outcome == "several"
    if not dets:
        return False, None, None, None
    return False, None, None, DETECTOR_AMBIGUOUS if ambiguous else NOT_DETECTED


def _passed_by(line: TextLine | None, detected_by: str | None) -> RuleResult:
    r = _passed(line)
    r.detected_by = detected_by
    return r


@evaluator("mandatory_particular")
def mandatory_particular(ctx: RuleContext) -> RuleResult:
    params = ctx.rule.params
    detect = params.get("detect")
    if not isinstance(detect, dict):
        return _withheld()
    term_keys, detector_keys = _key_list(detect, "term_keys"), _key_list(detect, "detector_keys")
    if (term_keys is None and detector_keys is None) or term_keys == [] or detector_keys == [] \
            or set(detect) - {"term_keys", "detector_keys"}:
        return _withheld()
    term_keys, detector_keys = term_keys or [], detector_keys or []
    scope = params.get("scope", SCOPES[0])
    if scope not in SCOPES:
        raise InvalidParams(f"{ctx.rule.rule_key}: unknown scope")
    particular = params.get("particular") or ctx.rule.title
    if scope == "each_panel_in_node_language":
        if not ctx.panel.language:
            return _withheld()
        if ctx.panel.language not in ctx.node.languages:
            return RuleResult("not_applicable")
        found, line, by, tried = _evidence(ctx, ctx.panel, term_keys, detector_keys)
        if found is None:
            return _withheld()
        if found:
            return _passed_by(line, by)
        return _absent(ctx, particular, tried, f"on the {ctx.panel.language} panel")
    # any_panel: printed on any panel of the artwork, each panel read in its own language.
    unknown, reason_any = False, None
    for p in ctx.panels:
        if not p.assessable:
            unknown = True
            continue
        found, line, by, tried = _evidence(ctx, p, term_keys, detector_keys)
        if tried and reason_any != DETECTOR_AMBIGUOUS:
            reason_any = tried
        if found is None:
            unknown = True
            continue
        if found:
            return _passed_by(line if p.id == ctx.panel.id else None, by)
    if unknown:
        return _withheld()
    return _absent(ctx, particular, reason_any, "on any panel")


@evaluator("prescribed_wording")
def prescribed_wording(ctx: RuleContext) -> RuleResult:
    params = ctx.rule.params
    term_key = params.get("term_key")
    if not isinstance(term_key, str) or not term_key:
        return _withheld()
    match = params.get("match", MATCHES[0])
    if match not in MATCHES:
        raise InvalidParams(f"{ctx.rule.rule_key}: unknown match")
    language = ctx.panel.language
    if language and ctx.node.languages and language not in ctx.node.languages:
        return RuleResult("not_applicable")          # a market's wording is judged on its own language panels
    prescribed = _terms(ctx, [term_key], language)
    if not prescribed:
        return _withheld()
    alt_keys = params.get("alternative_term_keys") or []
    if not isinstance(alt_keys, list) or not all(isinstance(k, str) and k for k in alt_keys):
        raise InvalidParams(f"{ctx.rule.rule_key}: alternative_term_keys are not a list of term keys")
    alternatives = _terms(ctx, alt_keys, language) if alt_keys else []
    found, line = find_printed(ctx.panel, prescribed + alternatives, fold=match == "case_folded")
    if found:
        return _passed(line)
    return RuleResult("failed", message=f"{ctx.rule.title}: the prescribed {language} wording is not printed.")


# ─── The fixtures runner (docs/05 §The runner) ─────────────────────────────────────────────────────────────────────
# A rule fixture's input: {"panel": {...}, "panels": [{...}] (optional, the whole artwork), "node": {"id",
# "languages", "region"}, "classification": {...}, "product": {"format"}}; a panel is {"index", "language", "status",
# "failure_code", "text_objects": [{"text", "x_height_mm"?, "cap_height_mm"?, "is_ocr"?}]}; "product" may also carry
# "quantity" ({value, unit}), "quantities" ({name: {value, unit}}) and "additives" (formula lines with their register
# row) for character_height, threshold and additive_condition (T-502). Params, applicability and terms come from the store, never the input.

def _panel(data: Any, index: int = 0) -> Panel:
    if not isinstance(data, dict):
        raise InvalidParams("a fixture panel is an object")
    lines = tuple(TextLine(str(t.get("text", "")), str(t["id"]) if t.get("id") else None, t.get("bbox_mm"),
                           t.get("x_height_mm"), t.get("cap_height_mm"), bool(t.get("is_ocr")))
                  for t in data.get("text_objects") or [] if isinstance(t, dict))
    language = data.get("language")
    status = data.get("status") or ("not_assessable" if data.get("failure_code") else "extracted")
    return Panel(int(data.get("index", index)), language if language and language != "und" else None, status,
                 data.get("failure_code"), lines, str(data.get("id", f"panel-{data.get('index', index)}")))


def evaluate_fixture(f: fr.RuleFixture, *, models: Any = None, model_store: Any = None,
                     claim_thresholds: Any = None) -> fr.Evaluation:
    data = f.input or {}
    panel = _panel(data.get("panel"))
    panels = tuple(_panel(p, i) for i, p in enumerate(data.get("panels") or [])) or (panel,)
    n = data.get("node") or {}
    node = Node(str(n.get("id", "")), tuple(n.get("languages") or ()), n.get("region"))
    product = data.get("product") or {}
    base = {**{k: v for k, v in (data.get("classification") or {}).items()},
            "format": product.get("format"), "quantity": product.get("quantity"),
            "quantities": product.get("quantities") or {},
            # no "additives" key means no formula entered: missing data, withheld (#172), never [] (no additives)
            "additives": product.get("additives")}
    rule = Rule(f.rule_key, f.version, f.shape, "", node.id, f.name, f.params or {}, f.applicability or {"all": []},
                "")
    # T-1154: the fixture's node and its region only; a fixture without a node reads no term (withheld, never a guess)
    terms = terms_for(f.terms, node.id or None, node.region)
    ctx = RuleContext(rule, panel, panels, node, terms, facts_for(base, node, panel), models=models,
                      model_store=model_store, claim_thresholds=claim_thresholds,
                      detectors=detectors_for(f.detectors, node.id or None, node.region))
    r = evaluate_rule(ctx)
    if r.outcome == "not_applicable":
        return fr.Evaluation("withheld", reason=r.reason or "not_applicable")
    if r.outcome == "failed":
        return fr.Evaluation("failed", findings=[{"rule_key": f.rule_key, "state": "action",
                                                   "provenance": r.provenance}])
    return fr.Evaluation(r.outcome, reason=r.reason if r.outcome == "withheld" else None)


for _shape in ("mandatory_particular", "prescribed_wording", "character_height", "threshold", "additive_condition"):
    fr.EVALUATORS[_shape] = evaluate_fixture


# ─── claim_judgement fixtures on recorded judgements (#209 Q4, T-227) ──────────────────────────────────────────────

class _FixtureRun:
    """The check-time harness threshold (#209 Q1) is not a fixture's question: a fixture run judges the rule on recorded
    judgements, so every (rule version, language) is judged here. Real checks keep their own ThresholdRecords."""

    def passed(self, rule_key: str, version: int, lang: str) -> bool:
        return True


class _CassetteCallIds:
    """A fixture run writes no app.model_calls row (it reads in a read-only snapshot): a judgement's id is its cassette,
    so a model_judgement failure still names the call it rests on."""

    def insert_model_call(self, row: dict[str, Any]) -> str:
        return f"cassette:{row['input_hash']}"


class _Replayed:
    """Counts the judgements a fixture needed that have no cassette."""

    def __init__(self, inner: Any):
        self.inner, self.missing = inner, 0

    def call(self, *args: Any, **kwargs: Any) -> Any:
        try:
            return self.inner.call(*args, **kwargs)
        except CassetteMissing:
            self.missing += 1
            raise


def replay_models(settings: Settings | None = None) -> Models:
    """`nutrivo_worker.models` replaying cassettes, whatever MODELS_MODE says, except `record` (a person on dev)."""
    s = settings or Settings.from_env()
    return Models(s.model_copy(update={"models_mode": "record" if s.models_mode == "record" else "replay"}))


def claim_fixture_evaluator(models: Any) -> fr.Evaluator:
    """A fixtures-runner evaluator for claim_judgement on `models` (replay_models in a real run)."""

    def evaluate(f: fr.RuleFixture) -> fr.Evaluation:
        replayed = _Replayed(models)
        got = evaluate_fixture(f, models=replayed, model_store=_CassetteCallIds(), claim_thresholds=_FixtureRun())
        if replayed.missing:
            # No recorded judgement for part of the input: nothing judged it, so the runner withholds it
            # evaluator_missing as before (#209 Q4), and it never matches, even a fixture expecting that withhold.
            raise fr.EvaluatorUnavailable(fr.EVALUATOR_MISSING)
        return got

    return evaluate


_replay: Models | None = None


def evaluate_claim_fixture(f: fr.RuleFixture) -> fr.Evaluation:
    global _replay
    if _replay is None:
        _replay = replay_models()
    return claim_fixture_evaluator(_replay)(f)


fr.EVALUATORS["claim_judgement"] = evaluate_claim_fixture

__all__ = ["Coverage", "claim_fixture_evaluator", "evaluate_claim_fixture", "evaluate_fixture", "mandatory_particular",
           "prescribed_wording", "replay_models"]
