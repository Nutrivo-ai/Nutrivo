"""The contradiction check of K01/K02 (T-231 (b)): a key's answer whose wording excludes the species or feed type it is
filed under is withheld from acceptance, with a reason the reviewer sees.

It only ever withholds. A contradiction is stored on the key's value (`contradictions`: field, wording, filed under,
reason) and makes the value unverified (`verified` false, the field in `unverified_fields`), so `app.accept_candidate`
refuses it and the candidate goes to a person with both keys' answers. Nothing here decides that a wording applies.

additive_condition files each register species string under `dog` or `cat`. A string is contradictory under its key
when no `;`-separated part of it covers that animal: a part covers it when it names the animal (`dog`/`dogs`,
`cat`/`cats`, as whole words) or opens with every species ("All animal species", "All animals", "All species or
categories of animals"; not "All avian species"), and in either case names neither the animal nor pets after an
exception ("except", "other than", "excluding", "apart from", "with the exception of"). The reason is
`excludes_species` when a part names the animal or pets after an exception, `species_not_named` otherwise. The words are English: the target runs on `en` only, because the
register's species strings are English (#426 Q3); in any other language every string is `species_not_checkable`.

prescribed_wording files each value under `wordings` (a designation the text prescribes) or `alternatives` (one it
permits instead), with the conditions the text prints beside it (`applicability`, T-231 (a)). A value filed as a
prescribed designation but printed with a limit on species or feed type, or as standing for another designation, is
`conditional_wording_filed_as_prescribed`; an alternative that stands for no designation is
`alternative_replaces_nothing`; one that stands for a designation the answer does not prescribe is
`replaces_unknown_designation`."""
from __future__ import annotations

import re
from typing import Any

from . import articles

SPECIES_WORDS: dict[str, tuple[str, ...]] = {"dog": ("dog", "dogs"), "cat": ("cat", "cats")}
# An exception naming pets as a whole category leaves the animal out too ("… fish and pets."); "pet" as a modifier
# ("except pet birds") names another animal and is not one of these.
EXCLUDED_WITH: tuple[str, ...] = ("pets", "pet animals")
# The shapes this check reads: a first value of these stored without `contradictions` predates it (extract.stale).
CHECKED_SHAPES: tuple[str, ...] = ("additive_condition", "prescribed_wording")
_EXCEPT = re.compile(r"\b(?:except|excluding|other than|apart from|with the exception of)\b", re.IGNORECASE)
_ALL = re.compile(r"^\s*all\s+(?:animal\s+species|animals|species)\b", re.IGNORECASE)
_QUOTES = "\"'‘’‚‛“”„‟«»‹›"


def _names(text: str, words: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![^\W_]){re.escape(w)}(?![^\W_])", text, re.IGNORECASE) for w in words)


def species_reason(string: str, species: str, language: str | None) -> str | None:
    """None when the register string covers `species` as written; otherwise why it does not."""
    if language != "en":
        return "species_not_checkable"
    words = SPECIES_WORDS[species]
    excluded = False
    for part in articles.normalise(string).split(";"):
        if not part.strip():
            continue
        m = _EXCEPT.search(part)
        head, tail = (part[:m.start()], part[m.start():]) if m else (part, "")
        if tail and _names(tail, words + EXCLUDED_WITH):
            excluded = True
            continue
        if _names(head, words) or _ALL.search(head):
            return None
    return "excludes_species" if excluded else "species_not_named"


def bare(text: str) -> str:
    """A designation without its surrounding quotation marks, for comparing one value with another."""
    return articles.normalise(text).strip(_QUOTES + " ").casefold()


def find(shape: str, params: Any, language: str | None) -> list[dict[str, str]]:
    """Every contradiction in one key's params: [{field, wording, filed_under, reason}]."""
    if not isinstance(params, dict):
        return []
    out: list[dict[str, str]] = []
    if shape == "additive_condition":
        table = params.get("species_wordings")
        for species in SPECIES_WORDS:
            for s in (table.get(species) or []) if isinstance(table, dict) else []:
                if isinstance(s, str) and (reason := species_reason(s, species, language)):
                    out.append({"field": f"params.species_wordings.{species}", "wording": s,
                                "filed_under": species, "reason": reason})
    elif shape == "prescribed_wording":
        prescribed = {bare(w) for w in params.get("wordings") or [] if isinstance(w, str)}
        alternatives = {bare(w) for w in params.get("alternatives") or [] if isinstance(w, str)}
        for entry in params.get("applicability") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("wording"), str):
                continue
            wording, key = entry["wording"], bare(entry["wording"])
            replaces = [bare(r) for r in entry.get("replaces") or [] if isinstance(r, str)]
            limited = any(entry.get(k) for k in ("species", "feed_types", "replaces"))
            if key in prescribed and limited:
                out.append({"field": "params.wordings", "wording": wording, "filed_under": "wordings",
                            "reason": "conditional_wording_filed_as_prescribed"})
            if key in alternatives and key not in prescribed:
                if not replaces:
                    out.append({"field": "params.alternatives", "wording": wording, "filed_under": "alternatives",
                                "reason": "alternative_replaces_nothing"})
                elif any(r not in prescribed for r in replaces):
                    out.append({"field": "params.applicability", "wording": wording, "filed_under": "alternatives",
                                "reason": "replaces_unknown_designation"})
    return out


def applicability_complete(params: Any) -> bool:
    """Each value of `wordings` and `alternatives` has exactly one applicability entry, and every entry names one."""
    if not isinstance(params, dict):
        return True
    values = [bare(w) for k in ("wordings", "alternatives") for w in params.get(k) or [] if isinstance(w, str)]
    named = [bare(e["wording"]) for e in params.get("applicability") or []
             if isinstance(e, dict) and isinstance(e.get("wording"), str)]
    return sorted(set(values)) == sorted(named) and len(named) == len(params.get("applicability") or [])
