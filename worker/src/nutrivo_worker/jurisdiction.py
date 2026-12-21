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


__all__ = ["TermRegister", "detectors_for", "terms_for", "tree"]
