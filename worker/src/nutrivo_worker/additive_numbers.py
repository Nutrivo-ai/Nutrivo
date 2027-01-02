"""How identification numbers of feed additives compare. The registers print one number in several ways, and the EU and
GB registers do not always print it the same (T-1136)."""
from __future__ import annotations


def number_key(code: str) -> str:
    """An identification number as compared for ambiguity: the register prints one number several ways
    (`4d3` and `4d 3`, `E 160a` and `E 160 a`, `51763` and `5 1 763`)."""
    return "".join(ch for ch in code if not ch.isspace() and ch != ".").casefold()


def names(named: list[str] | None, ref: object) -> bool:
    """Whether a rule's `additives` (None: every additive) name this formula line, however each register prints it. A
    line picked from the EU register as `5 1 772` is the one a GB rule names `51772`: the rule then applies, and is
    withheld when the market's register holds no row under the line's own number."""
    return named is None or (isinstance(ref, str) and number_key(ref) in {number_key(n) for n in named})
