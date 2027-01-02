"""The GB Register of Feed Additives → ref.feed_additives under UK-GB (T-1136, D-48; docs/12, docs/14).

The FSA and FSS publish it in the "Register of regulated Food and Feed Products for Great Britain"
(data.food.gov.uk/regulated-products, OGL v3) with a JSON API that needs no key. The whole register is pulled in one
answer and stored byte for byte with its sha256, as the EU register is; an answer as long as the limit asked for may be
cut short, so it is refused.

The EU register has one entry per additive holding its authorisations. This one has one entry per authorisation, so one
identification number can be on several entries. They become one row only where nothing has to be guessed: the same
substance (the register's own id for it) in the same functional group, printed the same way. Its species are then those
of every such entry. A number that any entry, whatever its status, gives to another substance or group is skipped, as
the EU importer does: a formula line holds only the number, so it may mean the revoked one.

An entry counts only while the register says it is authorised in England, Scotland and Wales alike ("Authorised", or
"Authorised - Article 10" for an existing product whose re-evaluation is pending). Revoked, under review, urgent,
transitional, not yet in force and nation-specific entries are skipped with a reason and stay in the stored pull (D-48:
where the nations differ the answer is withheld). The entries carry no expiry date and no maximum content: `expiry` is
null, and `max_content`, `conditions` and `category` are never written. With no expiry date to end it, a row the newest
pull no longer supports loses its species, so a revoked additive is withheld and never stays authorised."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from ..additive_numbers import number_key
from .http import PoliteClient, SourceError
from .imports import Outcome, failed
from .register import AdditiveRow, AdditiveTable, Pull, _date, _load, _shape, _text, fetch_json, write
from .store import Meta, PullStore

JURISDICTION = "UK-GB"
REGISTER = "gb-feed-additives"
HOST = "data.food.gov.uk"
NAME = "authorisations"
LIMIT = 5000                    # the register held 1,633 entries on 2 Jan 2027
URL = f"https://{HOST}/regulated-products/id/feed-additives/authorisation?_limit={LIMIT}"
META = Meta("GB Register of Feed Additives · authorisation entries (Food Standards Agency and Food Standards Scotland)",
            licence="ogl", publisher="Food Standards Agency",
            notice="Contains public sector information licensed under the Open Government Licence v3.0 "
                   "(https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/). "
                   "Source: Register of regulated Food and Feed Products for Great Britain.")

NATIONS = frozenset({"GB-ENG", "GB-SCT", "GB-WLS"})
AUTHORISED = frozenset({"Authorised", "Authorised - Article 10"})
# Every other status the register uses, with the reason its entries are skipped. One outside both lists is skipped as
# `unknown_status`, so a new kind of status is never read as authorised.
NOT_AUTHORISED = {"Revoked": "revoked", "Subject to review": "subject_to_review",
                  "Urgent authorisation": "urgent_authorisation"}


@dataclass(frozen=True)
class GbEntry:
    gb_id: str                                  # feedadd-1351
    status: str
    notes: tuple[str, ...]
    transitional: bool                          # it carries a transitional provision, in force or ended
    numbers: tuple[str, ...]                    # the EU identification numbers it carries: none or one
    substance: str                              # the register's own id for the additive
    name: str | None
    group: str                                  # '4b'
    group_label: str | None
    species: str | None                         # as served, unsplit
    nations: frozenset[str]
    in_force_from: date | None                  # the latest of the nations' dates
    acts: tuple[str, ...]


def _list(value: Any, what: str) -> list[Any]:
    if not isinstance(value, list):
        raise _shape(f"GB register: {what} is not a list")
    return value


def _dict(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _shape(f"GB register: {what} is not an object")
    return value


def _single(value: Any, what: str) -> Any:
    if len(_list(value, what)) != 1:
        raise _shape(f"GB register: {len(value)} values for {what}, expected one")
    return value[0]


def _tail(node: Any, what: str) -> str:
    ident = _dict(node, what).get("@id")
    if not isinstance(ident, str) or not ident.rsplit("/", 1)[-1]:
        raise _shape(f"GB register: {what} without an @id")
    return ident.rsplit("/", 1)[-1]


def parse(pull: Pull) -> list[GbEntry]:
    data = _dict(_load(pull), "the answer")
    items = _list(data.get("items"), "items")
    if not items:
        raise _shape("GB register: no entries")
    if _dict(data.get("meta"), "meta").get("limit") != LIMIT or len(items) >= LIMIT:
        raise _shape(f"GB register: {len(items)} entries against a limit of {LIMIT}: the answer may be cut short")
    entries = [_entry(_dict(i, "an entry")) for i in items]
    if len({e.gb_id for e in entries}) != len(entries):
        raise _shape("GB register: an entry is served twice")
    return entries


def _entry(item: dict[str, Any]) -> GbEntry:
    gb_id = _tail(item, "an entry")
    phase = _dict(item.get("phase"), f"{gb_id} phase")
    substance = _dict(_single(item.get("regulatedSubstance"), f"{gb_id} substance"), f"{gb_id} substance")
    category = _dict(_single(item.get("regulatedUseCategory"), f"{gb_id} category"), f"{gb_id} category")
    numbers = [_text(_dict(c, f"{gb_id} number").get("code")) for c in _list(substance.get("idCode", []), "idCode")]
    species = _text(item.get("speciesDescription"))
    nations: set[str] = set()
    dates: list[date] = []
    acts: set[str] = set()
    for detail in _list(item.get("jurisdictionDetail"), f"{gb_id} jurisdictions"):
        detail = _dict(detail, f"{gb_id} jurisdiction")
        nations |= {_tail(n, f"{gb_id} nation") for n in _list(detail.get("jurisdiction"), f"{gb_id} nations")}
        start = _date(detail.get("dateOfRegulation"))
        if start:
            dates.append(start)
        for act in _list(detail.get("sourceLegislation", []), f"{gb_id} legislation"):
            label = _text(_dict(act, f"{gb_id} act").get("prefLabel"))
            if label:
                acts.add(label)
    return GbEntry(
        gb_id, _text(_single(phase.get("prefLabel"), f"{gb_id} status")) or "",
        tuple(filter(None, (_text(n) for n in _list(phase.get("phaseNotes", []), f"{gb_id} notes")))),
        bool(item.get("transitionalProvision")), tuple(n for n in numbers if n), _tail(substance, f"{gb_id} substance"),
        _name(_text(_single(item.get("description"), f"{gb_id} description")), species),
        str(category.get("notation") or _tail(category, f"{gb_id} category")),
        _text(_single(category.get("prefLabel"), f"{gb_id} category label")), species, frozenset(nations),
        max(dates, default=None), tuple(sorted(acts)))


def _name(description: str | None, species: str | None) -> str | None:
    """The description ends with the species in brackets; the row holds them in their own column."""
    if description and species and description.endswith(f"[{species}]"):
        return description[: -len(species) - 2].strip() or None
    return description


def _refusal(e: GbEntry, today: date) -> str | None:
    """Why the entry does not count as authorised across Great Britain today, or None."""
    if e.status not in AUTHORISED:
        return NOT_AUTHORISED.get(e.status, "unknown_status")
    if e.nations != NATIONS:
        return "nations_differ"
    if e.transitional or any("transitional" in n.casefold() for n in e.notes):
        return "transitional_measures"
    if e.in_force_from and e.in_force_from > today:
        return "not_yet_in_force"
    if not any(ch.isalnum() for n in e.numbers for ch in n):
        return "no_identification_number"
    return "no_name" if not e.name else None


def _order(gb_id: str) -> tuple[int, str]:
    digits = re.search(r"\d+$", gb_id)
    return (int(digits.group()) if digits else 0, gb_id)


def plan(entries: list[GbEntry], today: date) -> tuple[list[tuple[tuple[str, ...], AdditiveRow]], list[Outcome]]:
    """Rows to write, each with the entries it was read from, and a skipped outcome for every other entry."""
    skipped: list[Outcome] = []
    by_number: dict[str, list[GbEntry]] = defaultdict(list)
    meanings: dict[str, set[tuple[str, str, str]]] = defaultdict(set)      # over every entry, whatever its status
    for e in entries:
        for n in e.numbers:
            meanings[number_key(n)].add((n, e.substance, e.group))
    for e in entries:
        reason = _refusal(e, today)
        if reason is None and len(e.numbers) > 1:
            reason = "ambiguous_identification_number"
        if reason:
            skipped.append(Outcome("additive", e.gb_id, "skipped", id=e.numbers[0] if e.numbers else None,
                                   reason=reason))
        else:
            by_number[number_key(e.numbers[0])].append(e)
    rows = []
    for key, group in by_number.items():
        group.sort(key=lambda e: _order(e.gb_id))
        if len(meanings[key]) > 1:
            skipped += [Outcome("additive", e.gb_id, "skipped", id=e.numbers[0],
                                reason="ambiguous_identification_number",
                                note="the register gives this number to different substances or groups, or spells it "
                                     "in different ways") for e in group]
            continue
        first = group[0]
        rows.append((tuple(e.gb_id for e in group), AdditiveRow(
            id=first.numbers[0], name=first.name or "", functional_group=first.group_label,
            species=list(dict.fromkeys(e.species for e in group if e.species)),
            authorising_act="; ".join(sorted({a for e in group for a in e.acts})) or None, expiry=None)))
    return rows, skipped


def run(client: PoliteClient, store: PullStore | None, table: AdditiveTable | None, *,
        transaction: Callable[[], AbstractContextManager[Any]] = nullcontext,
        now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> list[Outcome]:
    """Pull, store and import, as register.run: a pull or shape failure writes no rows at all. Refused, before any request, until the
    contract step of T-1136 has run."""
    if table is not None and (why := table.closed()):
        return [failed("pull", NAME, SourceError(why, "contract_step_pending"), register=REGISTER, url=URL)]
    try:
        pull = fetch_json(client, REGISTER, NAME, URL, "en")
    except Exception as exc:  # noqa: BLE001  visible, and the import stops before writing anything
        return [failed("pull", NAME, exc, register=REGISTER, url=URL)]
    try:
        rows, skipped = plan(parse(pull), now().date())
    except Exception as exc:  # noqa: BLE001
        return [failed("pull", NAME, exc, register=REGISTER, sha256=pull.sha256)]
    return write({NAME: pull}, NAME, rows, skipped, store, table, {NAME: META}, register=REGISTER,
                 transaction=transaction, now=now, withhold_stale=True)
