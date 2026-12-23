"""Incident #715: the content-staging import of the EU Register of Feed Additives stopped with `unexpected_shape`
("register policy-items is not JSON") on a 200 `application/json` answer.

Read-only GETs of the same URL on 23 Dec 2026, after the failed run, served 200 `application/json` (chunked, no
content encoding, no redirect): 20,207,627 bytes that parse as the register's usual value tree (2,044 entries), the
same answer three times. So the API had not changed or moved and no consent page was served; that one answer was a
well-framed JSON reply whose body was not JSON. The importer now asks again (at most `register.JSON_ATTEMPTS` in all)
and otherwise fails `not_json` with sizes and positions in the note, writing nothing.

Every body below is the recorded real register (tests/recordings/register) or derived from it by bytes alone (a
prefix, its gzip, a markup page): nothing here is register content written by hand."""
import gzip
import json
from pathlib import Path

from test_source_imports import FakePullStore, FakeTable, recorded

from nutrivo_worker.sources import register
from nutrivo_worker.sources.http import PoliteClient, ReplayTransport, Response

REC = Path(__file__).parent / "recordings" / "register"
URL = register.ENDPOINTS["policy-items"][0]
REAL = gzip.decompress(next(p.with_suffix("").with_suffix(".body.gz") for p in REC.glob("*.json")
                            if json.loads(p.read_text())["url"] == URL).read_bytes())


class FirstAnswers:
    """The recorded register, but the policy-items request is first answered with `bad` bodies, in order."""

    def __init__(self, *bad: bytes):
        self.inner, self.bad, self.asked = ReplayTransport(REC), list(bad), 0

    def send(self, method, url, headers, body=None, **kw):
        if url == URL:
            self.asked += 1
            if self.bad:
                return Response(200, {"content-type": "application/json"}, self.bad.pop(0), url)
        return self.inner.send(method, url, headers, body, **kw)


def run(transport, sleeps=None):
    client = PoliteClient(transport, min_interval_s=0.0, backoff_base_s=5,
                          sleep=(sleeps.append if sleeps is not None else lambda s: None))
    store, table = FakePullStore(), FakeTable()
    return register.run(client, store, table), store, table


def test_715_recorded_register_is_json_of_the_shape_the_importer_reads():
    assert register.json_problem(REAL) is None
    pull = register.Pull(register.REGISTER, "policy-items", URL, None, "application/json", REAL, "x")
    assert len(register.parse_entries(pull)) == 2026


def test_715_a_cut_answer_is_asked_again_and_the_whole_register_is_imported():
    sleeps = []
    t = FirstAnswers(REAL[: len(REAL) // 2])
    outcomes, _, table = run(t, sleeps)
    pulls = {o.item: o for o in outcomes if o.kind == "pull"}
    assert t.asked == 2 and sleeps == [5]
    assert pulls["policy-items"].status == "stored"
    assert pulls["policy-items"].sha256 == recorded(REC)[URL]          # the whole answer, never the cut one
    assert sum(o.status == "imported" for o in outcomes) == len(table.rows) > 0


def test_715_an_answer_that_stays_not_json_fails_not_json_and_writes_nothing():
    cut = REAL[:-37]
    t = FirstAnswers(cut, cut, cut)
    outcomes, store, table = run(t)
    failed = [o for o in outcomes if o.status == "failed"]
    assert [(o.item, o.reason) for o in failed] == [("policy-items", "not_json")]
    assert t.asked == register.JSON_ATTEMPTS
    assert f"truncated: {len(cut)} bytes" in failed[0].note and "nothing written" in failed[0].note
    assert store.rows == {} and table.rows == {}


def test_715_the_note_says_what_came_instead_without_quoting_it():
    page = b"<!DOCTYPE html><html><body>Service temporarily unavailable</body></html>"
    assert register.json_problem(page).startswith("markup: ")
    assert register.json_problem(gzip.compress(REAL, mtime=0)).startswith(("gzip: ", "undecodable: "))
    assert register.json_problem(REAL[:1000]).startswith("truncated: 1000 bytes")
    assert register.json_problem(b'[{"value": nul}]').startswith("invalid: ")
    outcomes, _, _ = run(FirstAnswers(page, page, page))
    note = next(o.note for o in outcomes if o.status == "failed")
    assert "markup" in note and "Service" not in note
