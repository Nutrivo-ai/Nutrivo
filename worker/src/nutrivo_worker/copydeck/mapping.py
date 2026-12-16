"""The model maps each copy deck text to a language and a section (T-308, Q1 and Q3 on #584). It never judges, never
writes and never changes a text: it only says where a text belongs, or abstains.

- **One purpose** through `nutrivo_worker.models`: `copy_deck_mapping`, prompt `copy_deck_mapping.v1` (judgement
  class). Texts go in batches of BATCH_SIZE, each batch one call (one app.model_calls row, one Langfuse generation,
  one cassette). A model error in any batch is raised: the read is all or nothing.
- **Unplaced, never guessed.** A text is placed only when the model did not abstain, gave a language that is a
  labelling language of a market (ref.jurisdictions) and a section from SECTIONS, with a confidence from 0.7 to 1,
  and answered for that text exactly once. Anything else leaves it unplaced with the reason, and a person places it
  (app.confirm_copy_deck). The model's placement is a suggestion until a person confirms it.
- The text the model sees is cut at MODEL_TEXT_CHARS; the stored text is whole."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict

from .. import models
from .reader import DeckText

PROMPT_VERSION = "v1"
PURPOSE = "copy_deck_mapping"
MIN_CONFIDENCE = 0.7
BATCH_SIZE = 100
MODEL_TEXT_CHARS = 1500

# Q1 on #584 (provisional, docs/03): where a text belongs on a pet-food label. The database checks the same list
# (private.copy_deck_sections); a worker test keeps the two equal.
SECTIONS: tuple[str, ...] = ("product_name", "species_and_use", "composition", "analytical_constituents",
                             "additives", "feeding_instructions", "claims", "net_quantity", "operator",
                             "batch_and_dates", "storage", "other")
UNPLACED_REASONS = ("abstained", "low_confidence", "language_not_allowed", "section_not_allowed", "not_answered")


class TextPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text_id: int
    abstain: bool
    language: str | None      # checked in guard(): an out-of-list value is unplaced, not an invalid output
    section: str | None
    confidence: float         # 0..1, checked in guard(): structured outputs refuse number bounds


class CopyDeckMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    placements: list[TextPlacement]


@dataclass(frozen=True)
class Placement:
    language: str | None
    section: str | None
    confidence: float | None
    unplaced_reason: str | None

    @property
    def placed(self) -> bool:
        return self.unplaced_reason is None


def model_inputs(texts: Sequence[DeckText], languages: Sequence[str]) -> dict[str, Any]:
    return {"languages": sorted(languages), "sections": list(SECTIONS),
            "texts": [{"text_id": t.ordinal, "text": t.text[:MODEL_TEXT_CHARS], "location": t.location}
                      for t in texts]}


def guard(out: CopyDeckMapping, texts: Sequence[DeckText], languages: Sequence[str]) -> dict[int, Placement]:
    allowed = set(languages)
    answers = Counter(p.text_id for p in out.placements)
    by_id = {p.text_id: p for p in out.placements if answers[p.text_id] == 1}
    result: dict[int, Placement] = {}
    for t in texts:
        p = by_id.get(t.ordinal)
        if p is None:                         # no answer, or two answers for one text: neither is trusted
            result[t.ordinal] = Placement(None, None, None, "not_answered")
            continue
        confidence = p.confidence if 0 <= p.confidence <= 1 else None
        language = (p.language or "").strip().lower() or None
        if p.abstain or language is None or not p.section:
            reason: str | None = "abstained"
        elif language not in allowed:
            reason = "language_not_allowed"
        elif p.section not in SECTIONS:
            reason = "section_not_allowed"
        elif confidence is None or confidence < MIN_CONFIDENCE:
            reason = "low_confidence"
        else:
            reason = None
        result[t.ordinal] = (Placement(language, p.section, confidence, None) if reason is None
                             else Placement(None, None, confidence, reason))
    return result


def map_texts(texts: Sequence[DeckText], languages: Sequence[str], *, workspace_id: str | None = None,
              store: Any = None, on_batch: Any = None) -> dict[int, Placement]:
    """Every text's placement; raises a ModelError (the read fails, nothing is kept) when any batch fails."""
    placements: dict[int, Placement] = {}
    batches = [texts[i:i + BATCH_SIZE] for i in range(0, len(texts), BATCH_SIZE)]
    for n, batch in enumerate(batches, start=1):
        if on_batch is not None:
            on_batch(n, len(batches))
        out = models.call(PURPOSE, PROMPT_VERSION, model_inputs(batch, languages), CopyDeckMapping,
                          workspace_id=workspace_id, store=store, max_tokens=8192)
        placements.update(guard(out, batch, languages))
    return placements
