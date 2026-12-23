"""T-1154 · Terms and detectors by jurisdiction (K06.must.3). A term entry and a D-46 detector are held for the node a
person accepted them FOR; their source is recorded separately and may be EUR-Lex. A panel reads the entries of its node
and that node's ancestors in its own region tree (BE-07: the node and its region), never another tree's: an EU entry
never serves a CH-CH or UK-NI panel. This mirrors private.jurisdiction_tree. Every reader scopes here, when it builds
what one node's panel may read, so evaluation, envelopes, Fix mode's worker twin and the fixture runs agree."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

# The accepted register as the readers load it: (term_key, language, node) -> printed terms.
TermRegister = dict[tuple[str, str, str], list[str]]


# T-1152 (D-49, docs/26 section 4): Norway and Switzerland are legal regions with one market each (NO-NO, CH-CH). Such a
# market prints its name only ("Norway"), never "NO · NO", and never under the European Union. The names are the seeded
# ref.jurisdictions names (T-1130), for when a caller has no name at hand. is_one_market reads the id alone; the region
# test in market_label reads this map, so a migration that seeds another one-market region adds it here and in
# apps/web/src/lib/markets/label.ts.
ONE_MARKET_NAMES = {"NO-NO": "Norway", "CH-CH": "Switzerland"}


def is_one_market(node_id: str) -> bool:
    """A region's only market: its code repeats its region's (NO-NO, CH-CH)."""
    region, _, code = node_id.partition("-")
    return bool(code) and code == region


def market_label(node_id: str, name: str | None = None) -> str:
    """The market as the product writes it: EU-FR reads "EU · FR", US-TX "US · TX", a region alone as itself, and a
    region's only market by its name ("Norway", never "NO · NO")."""
    if is_one_market(node_id):
        return name or ONE_MARKET_NAMES.get(node_id) or node_id.partition("-")[0]
    if f"{node_id}-{node_id}" in ONE_MARKET_NAMES:
        return name or ONE_MARKET_NAMES[f"{node_id}-{node_id}"]
    region, _, code = node_id.partition("-")
    return f"{region} · {code}" if code else region


def tree(node_id: str | None, region: str | None) -> tuple[str, ...]:
    """A node and its ancestors in its own tree: the node and its region. Nothing for a panel with no node."""
    return tuple(dict.fromkeys(n for n in (node_id, region) if n))


def terms_for(register: Mapping[Any, Any] | None, node_id: str | None,
              region: str | None) -> dict[tuple[str, str], tuple[str, ...]]:
    """What a panel of the node may read, by (term_key, language): the entries held for its node and its region, never
    another tree's, and nothing when the node is unknown (withheld, never a guess). Refuses a register that is not
    keyed by node, so no reader can skip the scope."""
    own = tree(node_id, region)
    out: dict[tuple[str, str], tuple[str, ...]] = {}
    for key, terms in (register or {}).items():
        if not (isinstance(key, tuple) and len(key) == 3):
            raise TypeError("T-1154: a term register is keyed by (term_key, language, node)")
        term_key, language, node = key
        if node in own:
            out[(term_key, language)] = tuple(dict.fromkeys((*out.get((term_key, language), ()), *terms)))
    return out


def detectors_for(detectors: Mapping[str, tuple[Any, ...]] | None, node_id: str | None,
                  region: str | None) -> dict[str, tuple[Any, ...]]:
    """The accepted detectors a panel of the node may read, by key: those held for its node or its region only."""
    own = tree(node_id, region)
    out: dict[str, tuple[Any, ...]] = {}
    for key, dets in (detectors or {}).items():
        kept = tuple(d for d in dets if d.jurisdiction in own)
        if kept:
            out[key] = kept
    return out


__all__ = ["ONE_MARKET_NAMES", "TermRegister", "detectors_for", "is_one_market", "market_label", "terms_for", "tree"]
