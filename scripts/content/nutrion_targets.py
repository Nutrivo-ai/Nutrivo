"""T-222 (D-45): a worklist of extraction targets suggested by the Nutrion rules. Research input, never content.

    python scripts/content/nutrion_targets.py /path/to/nutrion [--out content/candidates/research/nutrion-targets.md]

Reads, never writes, the Nutrion checkout (packages/rules/rules/*.json). From each rule it uses only the uid, the
cited CELEX and article, its domain, check type, product classes and jurisdictions, and the key names of its check
params. It never reads into the output a statement, interpretive note, value, param value, severity, verification
flag or cited text (D-45), and it does not judge whether a Nutrion rule is legally right.

Steps: group by act and article or paragraph (a per-class or per-market copy cites the same act and locus, so it
falls into the same group), drop acts not in content/sources.yaml, drop groups an existing target in
content/candidates/eu-core.yaml or eu-core-terms.yaml already names (same act, a locus equal to, inside or around
it), then map what remains to one of Nutrivo's rule shapes where the check type implies one, else "no shape".
PARNUT-specific labelling rules, out-of-scope acts, format rules and non-claim judgement rules go to separate lists.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "content/candidates/research/nutrion-targets.md"
RULES_DIR = Path("packages/rules/rules")

# Nutrivo's shapes and domains (supabase/migrations/20261008000002_reference.sql, docs/05).
SHAPES = {"threshold", "mandatory_particular", "prescribed_wording", "character_height", "additive_condition",
          "claim_judgement"}
DOMAINS = {"mandatory_particulars", "composition", "claims_wording", "type_geometry", "language", "registration"}
NO_SHAPE = "no shape"
NO_DOMAIN = "no domain"

# Nutrion domain -> Nutrivo domain. A Nutrion domain missing here maps to "no domain".
DOMAIN_MAP = {
    "feed_labelling": "mandatory_particulars",
    "language": "language",
    "additives": "composition",
    "feed_materials": "composition",
    "claims": "claims_wording",
    "weights_measures": "mandatory_particulars",
}
CLAIM_DOMAINS = {"claims"}

# ── acts ────────────────────────────────────────────────────────────────────────────────────────────────────────────
ACT_RE = (r"(?:Council\s+)?(?:Reg(?:ulation)?|Dir(?:ective)?)\.?\s*(?:\((?:EC|EU|EEC)\)\s*)?(?:No\.?\s*)?"
          r"(?P<a>\d{1,4})/(?P<b>\d{1,4})(?:/(?:EEC|EC|EU))?")


def _year(s: str) -> int | None:
    n = int(s)
    if len(s) == 4 and 1950 <= n <= 2099:
        return n
    if len(s) == 2:
        return 1900 + n if n >= 50 else 2000 + n
    return None


def act_id(a: str, b: str) -> tuple[int, int]:
    """'767/2009' and '2017/2279' and '76/211' -> (year, number). The year is the side that reads as one; a
    two-digit side is a year only when the other side is not a four-digit year (old directives: 76/211/EEC)."""
    ya, yb = (_year(a) if len(a) == 4 else None), (_year(b) if len(b) == 4 else None)
    if ya and not yb:
        return ya, int(b)
    if yb and not ya:
        return yb, int(a)
    if ya and yb:  # both plausible (e.g. 1831/2003): the later one is the year
        return (yb, int(a)) if yb >= ya else (ya, int(b))
    y = _year(a)
    return (y, int(b)) if y else (int(b), int(a))


def celex_id(celex: str) -> tuple[int, int]:
    m = re.fullmatch(r"3(\d{4})[A-Z](\d{4})", celex)
    if not m:
        raise ValueError(f"not a CELEX of a legislative act: {celex}")
    return int(m[1]), int(m[2])


def act_label(aid: tuple[int, int], celex: str) -> str:
    year, num = aid
    kind = celex[5] if len(celex) > 5 else "?"
    if kind == "L" and year < 2015:
        return f"Dir. {year % 100:02d}/{num}" if year < 1993 else f"Dir. {year}/{num}"
    if kind == "L":
        return f"Dir. {year}/{num}"
    return f"Reg. {year}/{num}" if year >= 2015 else f"Reg. {num}/{year}"


# ── loci ────────────────────────────────────────────────────────────────────────────────────────────────────────────
# A locus is a tuple of tokens, outermost first: ('art:15', 'p:d'), ('annex:VII', 'ch:I', 'pt:1'),
# ('annex:', 'part:A', 'pt:5'). One locus covers another when either is a prefix of the other.
SUB = r"(?:\([0-9a-z]+\))*"
TOKEN_RE = re.compile(
    rf"(?P<act>{ACT_RE})"
    r"|(?P<annex>Annex(?:\s+(?P<anum>[IVXLC]+))?"
    r"(?:[\s,]+Chapter\s+(?P<ch>[IVXLC]+))?(?:[\s,]+Part\s+(?P<part>[A-Z]))?"
    rf"(?:[\s,]+(?P<ptkind>point|entry)\s+(?P<pt>\d+(?:\.\d+)*)(?P<ptsub>{SUB}))?)"
    rf"|(?P<art>Art(?:icle)?\.?\s*(?P<artn>\d+)(?P<artsub>{SUB}))"
    rf"|(?:(?<=and )|(?<=, )|^)(?P<bare>(?P<baren>\d+)(?P<baresub>{SUB}))(?![\d/.])"
    rf"|(?<=and )(?P<cont>(?:\([0-9a-z]+\))+)"
)


def _subs(s: str) -> tuple[str, ...]:
    return tuple(f"p:{x}" for x in re.findall(r"\(([0-9a-z]+)\)", s or ""))


def _split_parens(text: str) -> list[tuple[str, str]]:
    """Top-level text and descriptive parentheticals, in order. '(1)', '(a)' stay inline as locus parts; an annex's
    '(Chapter II, point 1, ...)' is inlined as ', Chapter II, point 1, ...'; anything else is a descriptive segment."""
    out: list[tuple[str, str]] = []
    buf, i = "", 0
    while i < len(text):
        if text[i] != "(":
            buf += text[i]
            i += 1
            continue
        depth, j = 0, i
        while j < len(text):
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            if depth == 0:
                break
            j += 1
        inner = text[i + 1:j]
        if not re.search(r"\s", inner):
            buf += f"({inner})"
        elif re.search(r"Annex\s+[IVXLC]+\s*$", buf) and re.match(r"(Chapter|Part|point|entry)\b", inner):
            buf += ", " + inner
        else:
            out.append(("text", buf))
            out.append(("paren", inner))
            buf = ""
        i = j + 1
    out.append(("text", buf))
    return out


def parse_refs(text: str, act: tuple[int, int] | None = None) -> list[tuple[tuple[int, int] | None, tuple]]:
    """Every (act, locus) a citation string names. An act named inside a descriptive parenthetical applies only
    there; a bare 'and 17(1)(b)' continues the article numbering, 'and (b)' replaces the last part."""
    refs: list[tuple[tuple[int, int] | None, tuple]] = []
    last: tuple | None = None
    for kind, seg in _split_parens(text):
        if kind == "paren":
            refs += parse_refs(seg, act)
            continue
        for m in TOKEN_RE.finditer(seg):
            if m["act"]:
                act = act_id(m["a"], m["b"])
                continue
            if m["annex"]:
                loc = (f"annex:{m['anum'] or ''}",)
                loc += (f"ch:{m['ch']}",) if m["ch"] else ()
                loc += (f"part:{m['part']}",) if m["part"] else ()
                if m["pt"]:
                    loc += (f"{'pt' if m['ptkind'] == 'point' else 'entry'}:{m['pt']}",) + _subs(m["ptsub"])
            elif m["art"]:
                loc = (f"art:{m['artn']}",) + _subs(m["artsub"])
            elif m["bare"]:
                loc = (f"art:{m['baren']}",) + _subs(m["baresub"])
            elif m["cont"] and last and len(last) > 1:
                loc = last[:-1] + _subs(m["cont"])
            else:
                continue
            refs.append((act, loc))
            last = loc
    return refs


def overlaps(a: tuple, b: tuple) -> bool:
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def render_locus(loc: tuple) -> str:
    out = ""
    for tok in loc:
        k, _, v = tok.partition(":")
        if k == "art":
            out += f"Art. {v}"
        elif k == "p":
            out += f"({v})"
        elif k == "annex":
            out += f"Annex {v}".rstrip()
        elif k == "ch":
            out += f", Chapter {v}"
        elif k == "part":
            out += f", Part {v}"
        elif k == "pt":
            out += f", point {v}"
        elif k == "entry":
            out += f", entry {v}"
    return out


# ── inputs ──────────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Rule:
    uid: str
    celex: str
    act: tuple[int, int]
    loci: tuple[tuple, ...]
    domain: str
    check_type: str
    classes: frozenset[str]
    jurisdictions: frozenset[str]
    param_keys: frozenset[str]


@dataclass(frozen=True)
class Target:
    key: str
    file: str
    shape: str | None
    refs: tuple[tuple[tuple[int, int], tuple], ...]


# A uid goes into a Markdown table cell as code; a '|', a backtick or a line break would break the table and the
# exactly-once check, so a uid outside this set stops the run instead of being escaped into a different string.
UID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*")


def rule_from_json(d: dict) -> Rule:
    """Only the fields this worklist may use. Anything else in the record is never read."""
    if not isinstance(d.get("rule_uid"), str) or not UID_RE.fullmatch(d["rule_uid"]):
        raise ValueError(f"a Nutrion rule_uid this worklist cannot print safely: {d.get('rule_uid')!r}")
    src = d["source"]
    celex = src["celex"]
    act = celex_id(celex)
    # An amending act whose text sits in another act's annex (Annex VII of 767/2009 as replaced by 2017/2279) is
    # grouped under the act the instrument names first.
    named = [a for a, _ in parse_refs(src.get("instrument") or "") if a]
    if named and named[0] != act:
        act = named[0]
    loci = [loc for _, loc in parse_refs(str(src.get("article") or ""))]
    classes = frozenset(d.get("applies_to", {}).get("product_classes") or [])
    # A PARNUT copy of a general particular cites 'Art. 18, <particular>': the particular is its locus.
    if classes == {"parnut"} and len(loci) > 1 and ("art:18",) in loci:
        loci = [loc for loc in loci if loc != ("art:18",)]
    return Rule(uid=d["rule_uid"], celex=celex, act=act, loci=tuple(sorted(set(loci))), domain=d.get("domain") or "",
                check_type=d.get("check_type") or "", classes=classes,
                jurisdictions=frozenset(d.get("jurisdictions") or []),
                param_keys=frozenset((d.get("check_params") or {}).keys()))


def load_rules(nutrion: Path) -> list[Rule]:
    files = sorted((nutrion / RULES_DIR).glob("*.json"))
    if not files:
        sys.exit(f"no rules under {nutrion / RULES_DIR}")
    return [rule_from_json(json.loads(f.read_text(encoding="utf-8"))) for f in files]


def load_sources(path: Path) -> dict[tuple[int, int], str]:
    acts = yaml.safe_load(path.read_text(encoding="utf-8"))["acts"]
    return {celex_id(a["celex"]): a["celex"] for a in acts}


def load_targets(core: Path, terms: Path) -> list[Target]:
    out = []
    for t in yaml.safe_load(core.read_text(encoding="utf-8"))["targets"]:
        refs = tuple((a, loc) for a, loc in parse_refs(t["candidate_source"]) if a)
        out.append(Target(t["key"], core.name, t.get("shape"), refs))
    for g in yaml.safe_load(terms.read_text(encoding="utf-8"))["groups"]:
        refs = tuple((a, loc) for a, loc in parse_refs(g["candidate_source"]) if a)
        out.append(Target(g["group"], terms.name, None, refs))
    return out


# ── grouping, dedupe, mapping ───────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Group:
    act: tuple[int, int]
    celexes: set[str]
    loci: tuple[tuple, ...]
    rules: list[Rule] = field(default_factory=list)

    @property
    def uids(self) -> list[str]:
        return sorted(r.uid for r in self.rules)

    def locus_text(self) -> str:
        return " + ".join(render_locus(loc) for loc in self.loci) or "(no locus cited)"


def group_rules(rules: list[Rule]) -> list[Group]:
    """One group per act and cited locus set: the per-class and per-market copies of a rule cite the same act and
    locus, so they collapse into one group."""
    groups: dict[tuple, Group] = {}
    for r in rules:
        g = groups.setdefault((r.act, r.loci), Group(r.act, set(), r.loci))
        g.celexes.add(r.celex)
        g.rules.append(r)
    return sorted(groups.values(), key=lambda g: (g.act, g.loci))


def covering(group: Group, targets: list[Target]) -> list[Target]:
    """The existing targets that name every locus of the group (same act, equal, inside or around it). A group
    with no parsed locus is never covered."""
    if not group.loci:
        return []
    hits: list[Target] = []
    for loc in group.loci:
        here = [t for t in targets if any(a == group.act and overlaps(loc, tl) for a, tl in t.refs)]
        if not here:
            return []
        hits += [t for t in here if t not in hits]
    return hits


def partly_named_by(group: Group, targets: list[Target]) -> list[Target]:
    return [t for t in targets if any(a == group.act and overlaps(loc, tl) for a, tl in t.refs for loc in group.loci)]


def shape_for(r: Rule) -> str:
    """Nutrivo's shape where the Nutrion check type implies one. Only key names of the check params are read."""
    ct = r.check_type
    if ct in ("presence", "language_coverage"):
        return "mandatory_particular"
    if ct == "llm_judgement" and r.domain in CLAIM_DOMAINS:
        return "claim_judgement"
    if ct in ("numeric_threshold", "conditional"):
        return "character_height" if r.domain == "weights_measures" else "threshold"
    return NO_SHAPE


def domain_for(r: Rule, shape: str) -> str:
    if shape == "character_height":
        return "type_geometry"
    return DOMAIN_MAP.get(r.domain, NO_DOMAIN)


def category(r: Rule) -> str:
    if r.check_type == "format":
        return "format"
    if r.check_type == "llm_judgement" and r.domain not in CLAIM_DOMAINS:
        return "judgement"
    return "target"


@dataclass
class Worklist:
    proposed: list[dict]
    parnut: list[Group]
    out_of_scope: dict[tuple[int, int], list[Rule]]
    formats: list[dict]
    judgements: list[dict]
    covered: list[dict]
    total: int


def build(rules: list[Rule], sources: dict[tuple[int, int], str], targets: list[Target]) -> Worklist:
    out_of_scope: dict[tuple[int, int], list[Rule]] = defaultdict(list)
    in_scope = []
    for r in rules:
        # A rule is in scope when the act it is grouped under and the CELEX it cites are both stored sources.
        if r.act in sources and celex_id(r.celex) in sources:
            in_scope.append(r)
        else:
            out_of_scope[celex_id(r.celex)].append(r)
    wl = Worklist([], [], dict(sorted(out_of_scope.items())), [], [], [], len(rules))
    for g in group_rules(in_scope):
        if all(r.classes == {"parnut"} for r in g.rules) or all(r.domain == "parnut" for r in g.rules):
            wl.parnut.append(g)
            continue
        hit = covering(g, targets)
        near = [t.key for t in partly_named_by(g, targets)]
        buckets: dict[tuple, list[Rule]] = defaultdict(list)
        # A PARNUT copy of a general particular collapses with its siblings: it takes their domain when they agree.
        sibling = {r.domain for r in g.rules if r.domain != "parnut"}
        for r in g.rules:
            if r.domain == "parnut" and len(sibling) == 1:
                r = replace(r, domain=next(iter(sibling)))
            cat = category(r)
            shape = shape_for(r) if cat == "target" else NO_SHAPE
            buckets[(cat, shape, domain_for(r, shape))].append(r)
        for (cat, shape, domain), rs in sorted(buckets.items()):
            row = {"group": g, "shape": shape, "domain": domain, "uids": sorted(r.uid for r in rs), "near": near,
                   "check_types": sorted({r.check_type for r in rs})}
            # Only a rule that maps to a shape can be stood in for by a target at the same locus; no target checks
            # a format or makes a non-claim judgement, so those always reach their own list.
            if cat == "target" and hit:
                row["covered_by"] = [t.key for t in hit]
                wl.covered.append(row)
            else:
                {"target": wl.proposed, "format": wl.formats, "judgement": wl.judgements}[cat].append(row)
    return wl


# ── output ──────────────────────────────────────────────────────────────────────────────────────────────────────────
HEADER = """\
# Nutrion target worklist (T-222, D-45)

> **This file is not content.** It is a research worklist generated from the Nutrion repository (Retzlik/nutrion,
> packages/rules), which is research input only (D-45). Nothing here is a rule, a term, a value or a verdict, and
> nothing in it marks coverage: Nutrion counts, statements and verification flags never count as coverage or
> acceptance.
>
> **Every pointer must be checked by a person against Nutrivo's own stored consolidated text (T-223)** before it
> joins content/candidates/eu-core.yaml or eu-core-terms.yaml; from there it goes through K01/K02 and K03 like any
> other target. The act and locus below are as Nutrion cites them (often a first-published act); the shape and
> domain are a mechanical mapping of Nutrion's check type, not a judgement of the law.
>
> Nutrion uids are opaque identifiers, kept only to trace a row back to Nutrion: value-like text inside a uid (a
> height, a statement name) is not content, never a value, and never read as one.
>
> Generated by `scripts/content/nutrion_targets.py` from Nutrion commit `{commit}`. Do not edit by hand: regenerate.
"""


def _act(g_or_aid, celexes=None) -> str:
    if isinstance(g_or_aid, Group):
        aid, cs = g_or_aid.act, sorted(g_or_aid.celexes)
    else:
        aid, cs = g_or_aid, sorted(celexes or [])
    main = act_label(aid, cs[0] if cs else "")
    return f"{main} ({', '.join(cs)})"


def _uids(uids: list[str]) -> str:
    return ", ".join(f"`{u}`" for u in uids)


def render(wl: Worklist, commit: str) -> str:
    lines = [HEADER.format(commit=commit)]
    in_lists = (sum(len(r["uids"]) for r in wl.proposed + wl.formats + wl.judgements)
                + sum(len(g.rules) for g in wl.parnut) + sum(len(r["uids"]) for r in wl.covered)
                + sum(len(v) for v in wl.out_of_scope.values()))
    lines.append(f"Nutrion rules read: {wl.total}; every one appears exactly once below ({in_lists}).\n")

    lines.append("## Proposed targets\n")
    lines.append("Act and locus not named by any existing target. Shape and domain are the mapping of the Nutrion "
                 "check type; `no shape` means the check type implies none of Nutrivo's shapes.\n")
    lines.append("| Act | Article or paragraph | Shape | Domain | Nutrion uids |")
    lines.append("|---|---|---|---|---|")
    for r in wl.proposed:
        lines.append(f"| {_act(r['group'])} | {r['group'].locus_text()} | {r['shape']} | {r['domain']} | "
                     f"{_uids(r['uids'])} |")
    if not wl.proposed:
        lines.append("| (none) | | | | |")

    lines.append("\n## PARNUT-specific labelling rules (not in 1.0, D-45)\n")
    lines.append("| Act | Article or paragraph | Nutrion uids |")
    lines.append("|---|---|---|")
    for g in wl.parnut:
        lines.append(f"| {_act(g)} | {g.locus_text()} | {_uids(g.uids)} |")

    lines.append("\n## Out-of-scope acts (not in content/sources.yaml)\n")
    lines.append("| Act | Nutrion uids |")
    lines.append("|---|---|")
    for aid, rs in wl.out_of_scope.items():
        lines.append(f"| {_act(aid, {r.celex for r in rs})} | {_uids(sorted(r.uid for r in rs))} |")

    for title, rows, note in (
            ("Format rules", wl.formats, "Nutrion `format` checks. No Nutrivo shape checks a format."),
            ("Non-claim judgement rules", wl.judgements,
             "Nutrion `llm_judgement` checks outside claims. Nutrivo's only model-judged shape is claim_judgement.")):
        lines.append(f"\n## {title}\n")
        lines.append(note + " `Also named by` lists an existing target at an overlapping locus.\n")
        lines.append("| Act | Article or paragraph | Domain | Also named by | Nutrion uids |")
        lines.append("|---|---|---|---|---|")
        for r in rows:
            lines.append(f"| {_act(r['group'])} | {r['group'].locus_text()} | {r['domain']} | "
                         f"{', '.join(r['near']) or '—'} | {_uids(r['uids'])} |")
        if not rows:
            lines.append("| (none) | | | | |")

    lines.append("\n## Dropped: already named by an existing target\n")
    lines.append("Rules that map to a shape, at a locus an existing target names (equal, wider or narrower), listed "
                 "so a person can check the dedupe. Format and non-claim judgement rules are never dropped here.\n")
    lines.append("| Act | Article or paragraph | Shape | Existing target | Nutrion check types | Nutrion uids |")
    lines.append("|---|---|---|---|---|---|")
    for r in wl.covered:
        lines.append(f"| {_act(r['group'])} | {r['group'].locus_text()} | {r['shape']} | {', '.join(r['covered_by'])} | "
                     f"{', '.join(r['check_types'])} | {_uids(r['uids'])} |")
    return "\n".join(lines) + "\n"


def nutrion_commit(nutrion: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(nutrion), "rev-parse", "HEAD"], check=True, capture_output=True,
                              text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("nutrion", type=Path, help="path to a Retzlik/nutrion checkout (read only)")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--sources", type=Path, default=ROOT / "content/sources.yaml")
    ap.add_argument("--core", type=Path, default=ROOT / "content/candidates/eu-core.yaml")
    ap.add_argument("--terms", type=Path, default=ROOT / "content/candidates/eu-core-terms.yaml")
    a = ap.parse_args(argv)
    wl = build(load_rules(a.nutrion), load_sources(a.sources), load_targets(a.core, a.terms))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(render(wl, nutrion_commit(a.nutrion)), encoding="utf-8")
    print(f"{a.out}: {len(wl.proposed)} proposed, {len(wl.parnut)} PARNUT, {len(wl.out_of_scope)} out-of-scope acts, "
          f"{len(wl.formats)} format, {len(wl.judgements)} judgement, {len(wl.covered)} dropped as covered")
    return 0


if __name__ == "__main__":
    sys.exit(main())
