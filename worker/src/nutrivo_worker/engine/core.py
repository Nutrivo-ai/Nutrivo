"""Evaluating one check: a node × language panel against the pinned ruleset (docs/05 §Evaluating one check).

1. Coverage first: every domain of the node that is not complete gives a not_assessed finding with its gap_id.
2. Member rules held on the node or its region are selected by applicability (three-valued: unknown is withheld
   with `data_missing`, never applied or skipped by default).
3. On a panel that is not assessable, every rule that reads panel text is withheld with the panel's failure code.
4. Each remaining rule runs its shape's evaluator: passed (no finding), failed (an `action` finding) or withheld
   (a `not_assessed` finding with a reason code). A shape without an evaluator is withheld `evaluator_missing`; an
   evaluator fault is withheld `evaluator_error` and reported; a model error is withheld with its own reason
   (`model_unavailable`, `model_refused`, ...). Nothing passes by default (BE-21).
5. label_state: action if anything failed; else not_assessed if anything was withheld, any of the six coverage
   domains (COVERAGE_DOMAINS) is incomplete or has no coverage row, or nothing applied; else clear. The database
   refuses clear unless all six are complete (private.node_fully_encoded in private.verdict_guard, #179 DB-1).

Evaluators judge the printed text of the panel in its own language only (BE-22): they never translate, and the terms
they look for are the accepted term register entries for that language."""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import sentry_sdk

from ..errors import ModelError
from ..jurisdiction import TermRegister, detectors_for, terms_for
from ..logs import get_logger, kv
from . import applicability

log = get_logger(__name__)

RuleOutcome = Literal["passed", "failed", "withheld", "not_applicable"]
LabelState = Literal["clear", "action", "not_assessed"]

# Reason codes the engine itself gives (docs/03 §Vocabularies, withheld reason_code).
DATA_MISSING = "data_missing"
EVALUATOR_MISSING = "evaluator_missing"
EVALUATOR_ERROR = "evaluator_error"
NOT_DETECTED = "not_detected"        # D-46: no accepted detector matched; never failed
DETECTOR_AMBIGUOUS = "detector_ambiguous"   # #418, 15 Dec 2026: several quantities where one is needed; never passed
NOT_APPLICABLE = "not_applicable"     # only reported by the fixtures adapter; never written as a finding

# Every shape reads printed panel text today, so a not-assessable panel withholds them all.
PANEL_TEXT_SHAPES = frozenset({"threshold", "mandatory_particular", "prescribed_wording", "character_height",
                               "additive_condition", "claim_judgement"})


@dataclass(frozen=True)
class Rule:
    rule_key: str
    version: int
    shape: str
    domain: str
    node_id: str
    title: str
    params: dict[str, Any]
    applicability: dict[str, Any]
    article_ref: str


@dataclass(frozen=True)
class TextLine:
    text: str
    id: str | None = None
    bbox_mm: list[float] | None = None
    x_height_mm: float | None = None      # BE-17: both heights, measured from the font, never estimated
    cap_height_mm: float | None = None
    is_ocr: bool = False                   # OCR geometry has no true physical scale (docs/06)


@dataclass(frozen=True)
class Panel:
    index: int
    language: str | None                 # None when the extraction could not tell ('und')
    status: Literal["extracted", "not_assessable"]
    failure_code: str | None = None
    lines: tuple[TextLine, ...] = ()
    id: str | None = None

    @property
    def assessable(self) -> bool:
        return self.status == "extracted" and self.failure_code is None


# The six coverage domains of a node, as ref.coverage_nodes.domain and private.node_fully_encoded (#179 DB-1).
COVERAGE_DOMAINS = ("mandatory_particulars", "composition", "claims_wording", "type_geometry", "language",
                    "registration")


@dataclass(frozen=True)
class Coverage:
    domain: str
    state: str
    gap_id: str | None
    reason_code: str | None


@dataclass(frozen=True)
class Node:
    id: str
    languages: tuple[str, ...]
    region: str | None


@dataclass
class RuleContext:
    """What an evaluator may read. `terms[(term_key, language)]` holds the accepted register entries and `detectors`
    the accepted detectors held for the panel's node and its region only (T-1154)."""

    rule: Rule
    panel: Panel
    panels: tuple[Panel, ...]
    node: Node
    terms: dict[tuple[str, str], tuple[str, ...]]
    facts: dict[str, Any]
    models: Any = None
    workspace_id: str | None = None
    model_store: Any = None
    claim_thresholds: Any = None          # engine.claims.ThresholdRecords; None means no harness record (T-503)
    judgement_cache: dict[Any, Any] | None = None   # engine.claims: one judgement per string per job
    detectors: dict[str, tuple[Any, ...]] = field(default_factory=dict)  # D-46: accepted, by detector_key
    model_budget: Any = None              # engine.claims.ModelBudget: the job's model call cap (#209 Q5); None: uncapped


@dataclass
class RuleResult:
    outcome: RuleOutcome
    reason: str | None = None
    message: str | None = None
    provenance: str = "deterministic_rule"
    text_object_id: str | None = None
    bbox_mm: list[float] | None = None
    confidence: float | None = None
    model_call_id: str | None = None
    measured_mm: float | None = None       # character_height (D05, contract 2)
    required_mm: float | None = None
    height_definition: str | None = None
    detected_by: str | None = None         # D-46: the kind of the accepted detector that matched (an info finding)


Evaluator = Callable[[RuleContext], RuleResult]
EVALUATORS: dict[str, Evaluator] = {}


def evaluator(shape: str) -> Callable[[Evaluator], Evaluator]:
    def decorator(fn: Evaluator) -> Evaluator:
        EVALUATORS[shape] = fn
        return fn
    return decorator


@dataclass
class CheckResult:
    node_id: str
    panel: Panel
    label_state: LabelState
    applied: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    withheld: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)

    @property
    def open_actions(self) -> int:
        return sum(1 for f in self.findings if f["state"] == "action")


def normalise(text: str, *, fold: bool = True) -> str:
    """NFC, whitespace collapsed, and case-folded unless an exact match is asked for."""
    out = " ".join(unicodedata.normalize("NFC", text).split())
    return out.casefold() if fold else out


def contains_term(text: str, wording: str) -> bool:
    """Whether `wording` occurs in `text` as whole words (audit finding 5, founder decision on #38, 8 Dec 2026): the
    character before it and the one after it, where there is one, is not a letter or a digit. So a term inside a
    longer word ("futtermittel" in "Ergänzungsfuttermittel") is not printed; hyphens, punctuation and spaces are
    boundaries. Both are already normalised."""
    if not wording:
        return False
    return re.search(rf"(?<![^\W_]){re.escape(wording)}(?![^\W_])", text) is not None


def find_printed(panel: Panel, wordings: list[str], *, fold: bool = True) -> tuple[bool, TextLine | None]:
    """Whether one of the wordings is printed on the panel as whole words: in one text object (returned, for its
    pin), or across the panel's lines in reading order, joined by one space (a word hyphenated across a line end is
    not re-joined, so it reads as not printed: the cautious side)."""
    wanted = [normalise(w, fold=fold) for w in wordings if w and w.strip()]
    if not wanted:
        return False, None
    for line in panel.lines:
        got = normalise(line.text, fold=fold)
        if any(contains_term(got, w) for w in wanted):
            return True, line
    joined = normalise(" ".join(line.text for line in panel.lines), fold=fold)
    return any(contains_term(joined, w) for w in wanted), None


def additives_at(additives: Any, node: Node) -> Any:
    """The formula's additive lines with the register row of this market (T-1136). A line read from the database holds
    the rows its identification number has in every register, by jurisdiction (`registers`); a market reads its own
    node's or its region's, never another tree's (an EU row never serves UK-GB, nor the reverse). None held: `register`
    is None and the additive is unknown, so its rule is withheld. A line without `registers` (a fixture) is unchanged.

    A feed-material line (`catalogues`: the jurisdictions whose catalogue holds its number) is never an additive line,
    so it is dropped. When this market's catalogue does not hold it, the line is matched to nothing here and may be an
    additive: the whole formula is then unknown (None) for this market, and its additive rules are withheld (T-1148, as
    #76 for an unmatched line)."""
    if not isinstance(additives, list):
        return additives
    out = []
    for line in additives:
        if isinstance(line, dict) and "catalogues" in line:
            if not {node.id, node.region} & set(line["catalogues"]):
                return None
            continue
        if isinstance(line, dict) and "registers" in line:
            held = line["registers"] or {}
            row = held.get(node.id) or (held.get(node.region) if node.region else None)
            line = {**{k: v for k, v in line.items() if k != "registers"}, "register": row}
        out.append(line)
    return out


def facts_for(base: dict[str, Any], node: Node, panel: Panel) -> dict[str, Any]:
    return {**base, "node_id": node.id, "region": node.region, "panel_language": panel.language,
            "additives": additives_at(base.get("additives"), node)}


def evaluate_rule(ctx: RuleContext) -> RuleResult:
    rule = ctx.rule
    try:
        applies = applicability.evaluate(rule.applicability, ctx.facts)
    except applicability.InvalidPredicate as exc:
        sentry_sdk.capture_exception(exc)
        return RuleResult("withheld", EVALUATOR_ERROR)
    if applies is False:
        return RuleResult("not_applicable", NOT_APPLICABLE)
    if applies == applicability.UNKNOWN:
        return RuleResult("withheld", DATA_MISSING)
    if rule.shape in PANEL_TEXT_SHAPES and not ctx.panel.assessable:
        return RuleResult("withheld", ctx.panel.failure_code or DATA_MISSING)
    fn = EVALUATORS.get(rule.shape)
    if fn is None:
        return RuleResult("withheld", EVALUATOR_MISSING)
    try:
        result = fn(ctx)
    except ModelError as exc:
        return RuleResult("withheld", exc.reason)
    except Exception as exc:  # noqa: BLE001  an evaluator fault is a withhold with a reason, never a pass
        sentry_sdk.capture_exception(exc)
        log.warning("evaluator failed", extra=kv(rule_key=rule.rule_key, shape=rule.shape,
                                                 error=type(exc).__name__))
        return RuleResult("withheld", EVALUATOR_ERROR)
    if result.outcome == "withheld" and not result.reason:
        result.reason = DATA_MISSING
    return result


def _withheld_message(reason: str) -> str:
    return f"Not assessed ({reason})."


def evaluate_check(node: Node, panel: Panel, panels: tuple[Panel, ...], rules: list[Rule],
                   coverage: list[Coverage], terms: TermRegister | dict[tuple[str, str, str], tuple[str, ...]],
                   base_facts: dict[str, Any], *, models: Any = None, workspace_id: str | None = None,
                   model_store: Any = None, claim_thresholds: Any = None,
                   judgement_cache: dict[Any, Any] | None = None,
                   detectors: dict[str, tuple[Any, ...]] | None = None,
                   model_budget: Any = None) -> CheckResult:
    """One node × panel. `rules` are the ruleset's members held on the node or its region. `terms` is the register by
    (term_key, language, node) and `detectors` the accepted detectors by key; the panel reads only those held for its
    node and its region (T-1154), never another tree's."""
    result = CheckResult(node.id, panel, "not_assessed")
    common = {"panel_id": panel.id, "language": panel.language}
    incomplete = coverage_incomplete(coverage)
    for c in coverage:
        if c.state != "complete":
            # D06: a registration-domain gap is a finding of kind registration, as the demo seed and the report read it;
            # it still withholds the label verdict, as verdict_guard requires (#54)
            result.findings.append({**common, "rule_key": None, "rule_version": None, "gap_id": c.gap_id,
                                    "kind": "registration" if c.domain == "registration" else "label",
                                    "state": "not_assessed", "provenance": "not_assessed",
                                    "reason_code": c.reason_code or ("partially_encoded" if c.state == "partial"
                                                                     else "not_encoded"),
                                    "message": _withheld_message(c.domain), "citation": None})
    # A domain with no coverage row is not encoded (no rule, no verdict). It gets no finding of its own: a withheld
    # finding needs a gap_id from ref.coverage_gaps, which a missing row does not give, and none is invented here.
    # The check is not_assessed, as private.verdict_guard requires (coverage_incomplete).
    facts = facts_for(base_facts, node, panel)
    own_terms = terms_for(terms, node.id, node.region)
    own_detectors = detectors_for(detectors, node.id, node.region)
    failed = False
    for rule in sorted(rules, key=lambda r: r.rule_key):
        ctx = RuleContext(rule, panel, panels, node, own_terms, facts, models, workspace_id, model_store,
                          claim_thresholds, judgement_cache, own_detectors, model_budget)
        r = evaluate_rule(ctx)
        if r.outcome == "not_applicable":
            continue
        base = {**common, "rule_key": rule.rule_key, "rule_version": rule.version, "gap_id": None,
                "citation": rule.article_ref}
        if r.outcome == "withheld":
            result.withheld.append(rule.rule_key)
            result.findings.append({**base, "state": "not_assessed", "provenance": "not_assessed",
                                    "reason_code": r.reason, "message": _withheld_message(r.reason or DATA_MISSING),
                                    "confidence": r.confidence, "model_call_id": r.model_call_id})
            continue
        result.applied.append(rule.rule_key)
        if r.outcome == "passed":
            result.passed.append(rule.rule_key)
            if r.detected_by:
                # D-46: a detector's match is recorded as evidence, with its provenance and the matched text object
                result.findings.append({**base, "state": "info", "provenance": "deterministic_rule",
                                        "reason_code": None, "kind": "label",
                                        "message": f"{rule.title}: detected on the panel ({r.detected_by}).",
                                        "text_object_id": r.text_object_id, "bbox_mm": r.bbox_mm})
            continue
        failed = True
        result.findings.append({**base, "state": "action", "provenance": r.provenance, "reason_code": None,
                                "message": r.message or f"{rule.title}: not as required.",
                                "text_object_id": r.text_object_id, "bbox_mm": r.bbox_mm,
                                "confidence": r.confidence, "model_call_id": r.model_call_id,
                                "measured_mm": r.measured_mm, "required_mm": r.required_mm,
                                "height_definition": r.height_definition})
    result.label_state = label_state(failed, bool(result.withheld), incomplete, bool(result.applied))
    return result


def coverage_incomplete(coverage: list[Coverage]) -> bool:
    """Any of the six domains not complete, or without a coverage row (no rule, no verdict)."""
    return (any(c.state != "complete" for c in coverage)
            or not {c.domain for c in coverage}.issuperset(COVERAGE_DOMAINS))


def label_state(failed: bool, withheld: bool, incomplete: bool, applied: bool) -> LabelState:
    """Step 5: action if anything failed; else not_assessed if anything was withheld, coverage is incomplete or
    nothing applied; else clear."""
    if failed:
        return "action"
    if withheld or incomplete or not applied:
        return "not_assessed"
    return "clear"


def worst(states: list[LabelState]) -> LabelState:
    """A market's label state over its panels: action, then not_assessed, then clear."""
    if "action" in states:
        return "action"
    if not states or "not_assessed" in states:
        return "not_assessed"
    return "clear"
