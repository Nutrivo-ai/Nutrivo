"""Copy decks (T-308): reading a customer's copy deck and the model's mapping of its texts to a language and a section,
for a person to confirm. Nothing here judges a text or compares it with the artwork (that is T-309, from a confirmed
mapping only)."""
from .compare import COMPARATOR_VERSION, THRESHOLD, Comparison, DeckEntry, Note, PrintedLine, PrintedPanel, compare
from .mapping import (
    MIN_CONFIDENCE,
    PROMPT_VERSION,
    SECTIONS,
    UNPLACED_REASONS,
    CopyDeckMapping,
    Placement,
    TextPlacement,
    guard,
    map_texts,
)
from .reader import MAX_BYTES, MAX_TEXTS, READ_FAILURES, READER_VERSION, DeckText, ReadFailure, read_deck, sniff

__all__ = [
    "COMPARATOR_VERSION",
    "MAX_BYTES",
    "MAX_TEXTS",
    "MIN_CONFIDENCE",
    "PROMPT_VERSION",
    "READER_VERSION",
    "READ_FAILURES",
    "SECTIONS",
    "THRESHOLD",
    "UNPLACED_REASONS",
    "Comparison",
    "CopyDeckMapping",
    "DeckEntry",
    "DeckText",
    "Note",
    "Placement",
    "PrintedLine",
    "PrintedPanel",
    "ReadFailure",
    "TextPlacement",
    "compare",
    "guard",
    "map_texts",
    "read_deck",
    "sniff",
]
