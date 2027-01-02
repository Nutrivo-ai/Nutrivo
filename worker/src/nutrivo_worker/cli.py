"""Command line entry point. Subcommands are added as their milestone lands (docs/11-milestones.md).

  nutrivo work     the job loop: every registered handler, the Sentry heartbeat, the reaper every 5 minutes
  nutrivo reap     one reaper pass: stale running jobs requeued, lost queued jobs re-sent (#667)
  nutrivo sources fetch   official texts (EUR-Lex, legislation.gov.uk, Lovdata) from content/sources.yaml into the 'sources' bucket and ref.sources
  nutrivo sources import  the EU and GB Feed Additives Registers → ref.feed_additives; the Catalogue → ref.feed_materials
  nutrivo sources watch   new documents linked to those acts, triaged by the model into a report for a person (J01)
  nutrivo horizon record  a person records a horizon item from a watch report, with the stage and dates they give
  nutrivo content extract  K01/K02: candidates from content/candidates/eu-core.yaml over the stored sources
  nutrivo content terms    K01/K02 for terms: candidate term entries from content/candidates/eu-core-terms.yaml
  nutrivo content terms-evidence  T-317: no-model backfill of each candidate term's located passage (evidence only)
  nutrivo content detectors  K01/K02 for structured detectors (D-46): candidates from content/candidates/eu-core-detectors.yaml
  nutrivo evals claims --rule-key <key> | --synthetic --lang xx
                   the claims evaluation harness as a Langfuse dataset run (exit 0 threshold met, 1 not, 2 error)
  nutrivo report rerender <ref> [--out file.pdf]
                   re-render an issued label report from its stored model and compare it with the issued PDF (BE-26;
                   exit 0 identical, 1 not, 2 unknown reference)
  nutrivo config   the resolved settings, secrets masked
  nutrivo demo-snapshot [--ruleset <id>] [--out file]
                   the engine's answer on the synthetic demo pack (fixtures/synth/demo_pack.json), for the public
                   site's hero (T-1116); read only, written to apps/web/src/content/demo-snapshot.json
  nutrivo fixtures run --ruleset <id> | --draft <id>
                   rule fixtures (and golden labels from 30) against a released ruleset, read only, or a draft, whose
                   run is recorded in ref.fixture_runs for the release gate (exit 0 passed, 1 not, 2 error; D-32)
  nutrivo fixtures draft [--rule <key>] [--dry-run]
                   proposed passed, failed and withheld fixtures for accepted rule versions, built from their own
                   params and linked accepted terms and checked by the engine first; a person confirms them in
                   /admin/rules (#360; exit 0 when nothing failed, 1 when a version failed)
  nutrivo staff grant|revoke --email <address> [--dry-run] | staff list
                   staff access (app_metadata.nutrivo_staff) through the Auth admin API, for exactly one user by
                   email; before and after on stdout (exit 0 done or unchanged, 2 error, 3 refused; docs/12)"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import uuid
from pathlib import Path

from . import models, observability
from .config import WORKER_ROOT, ConfigError, Settings
from .logs import get_logger, kv, setup_logging

log = get_logger("nutrivo")


# Only the job loop samples its Langfuse traces (LANGFUSE_SAMPLE_RATE, docs/17). Content operations, the source watch,
# evaluations and fixtures run against staging too, and every one of their traces is kept: a person's acceptance is
# stored as a score on the extraction generation, so it must exist.
SAMPLED_COMMANDS = frozenset({"work"})


def _start(settings: Settings, log_stream: object = None, command: str | None = None) -> None:
    setup_logging(settings.release, stream=log_stream)
    observability.init_sentry(settings)
    if command not in SAMPLED_COMMANDS:
        settings = settings.model_copy(update={"langfuse_sample_rate": 1.0})
    observability.init_langfuse(settings)
    models.configure(settings)


def cmd_work(settings: Settings) -> int:
    from . import handlers  # noqa: F401  registers the handlers that exist at this milestone
    from .db import WORK_APPLICATION_NAME, PgStore
    from .jobs import Worker, registry

    dsn = settings.require_database()
    worker = Worker(settings, registry, lambda: PgStore.from_dsn(dsn, WORK_APPLICATION_NAME))
    worker.install_signal_handlers()
    try:
        worker.run()
    finally:
        observability.flush()
    return 0


def cmd_reap(settings: Settings) -> int:
    from .db import PgStore
    from .jobs import reap, sweep_lost

    try:
        store = PgStore.from_dsn(settings.require_database())
        reaped = reap(store, settings)
        resent = sweep_lost(store, settings)
    finally:
        observability.flush()
    print(json.dumps({"reaped": [r.__dict__ for r in reaped], "resent": [r.__dict__ for r in resent]}))
    return 0


def cmd_report_rerender(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when the re-rendered document hashes to app.reports.pdf_sha256 and its check events still match."""
    from .db import connect
    from .logs import log_context
    from .reporting.service import ReportNotFound, rerender
    from .reporting.store import PgReportStore
    from .sources.store import StorageClient

    storage = StorageClient(*settings.require_storage())
    with connect(settings.require_database()) as conn, log_context(request_id=str(uuid.uuid4())), \
            observability.transaction("report", "report:rerender"):
        try:
            result = rerender(PgReportStore(conn), storage, args.ref)
        except ReportNotFound:
            print(json.dumps({"ref": args.ref, "found": False}))
            return 2
    if args.out:
        Path(args.out).write_bytes(result.pdf)
    print(json.dumps({"ref": result.ref, "found": True, "identical": result.identical,
                      "pinned_match": result.pinned_match, "sha256": result.sha256,
                      "expected_sha256": result.expected_sha256}))
    return 0 if result.identical and result.pinned_match else 1


def cmd_sources_fetch(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every document is stored, unchanged, paused or (dry run) fetched; 1 when any failed."""
    from .logs import log_context
    from .sources import fetch, legislation, lovdata
    from .sources.http import PoliteClient, RecordingTransport, ReplayTransport, Transport, UrllibTransport

    acts, languages, licence = fetch.load_sources(Path(args.sources))
    uk = legislation.load_channels(Path(args.sources))
    no = lovdata.load_channels(Path(args.sources))
    national_ids = {t.id for c in uk for t in c.texts} | {t.id for c in no for t in c.texts}
    # --celex narrows to EUR-Lex acts and --national to national texts; with neither, everything is fetched.
    only: set[str] | None = None
    if args.celex or args.national:
        acts = [a for a in acts if a.celex in set(args.celex or [])]
        if len(acts) != len(set(args.celex or [])):
            print("nutrivo: --celex names an act that is not in the sources file", file=sys.stderr)
            return 2
        if not set(args.national or []) <= national_ids:
            print("nutrivo: --national names a text that is not in the sources file", file=sys.stderr)
            return 2
        only = set(args.national or [])
    if args.lang:
        languages = [lang for lang in languages if lang in set(args.lang)]
        uk = [dataclasses.replace(c, texts=tuple(t for t in c.texts if t.language in set(args.lang))) for c in uk]
    transport: Transport = ReplayTransport(Path(args.replay)) if args.replay else UrllibTransport()
    if args.record:
        transport = RecordingTransport(transport, Path(args.record))
    client = PoliteClient(transport, min_interval_s=0.0 if args.replay else args.min_interval)
    # legislation.gov.uk keeps its own rules (D-48 User-Agent, robots.txt Crawl-delay, 1,500 requests per 5 minutes).
    uk_client = legislation.client_for(transport, 0.0 if args.replay else args.min_interval)

    store = None
    if not args.dry_run:
        from .db import connect
        from .sources.store import PgSourceStore, StorageClient

        storage = StorageClient(*settings.require_storage())
        store = PgSourceStore(connect(settings.require_database()), storage)
    with log_context(request_id=str(uuid.uuid4())), \
            observability.transaction("content", "sources:fetch"):
        results = fetch.run(acts, languages, client, store, licence=licence)
        results += legislation.run(uk, uk_client, store, only=only)
        results += lovdata.run(no, client, store, only=only, languages=set(args.lang) if args.lang else None)
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    print(json.dumps({"summary": counts, "requests": client.requests_sent + uk_client.requests_sent}))
    observability.flush()
    return 1 if counts.get("failed") else 0


def cmd_sources_import(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every pull is stored, unchanged or (dry run) fetched; 1 when any failed. Skipped and stale entries
    are reported, not failures: they are the register as it stands (docs/12)."""
    from contextlib import nullcontext

    from .logs import log_context
    from .sources import catalogue, fetch, gb_register, register, register_review
    from .sources.http import PoliteClient, RecordingTransport, ReplayTransport, Transport, UrllibTransport
    from .sources.imports import summary

    acts, languages, licence = fetch.load_sources(Path(args.sources))
    transport: Transport = ReplayTransport(Path(args.replay)) if args.replay else UrllibTransport()
    if args.record:
        transport = RecordingTransport(transport, Path(args.record))
    client = PoliteClient(transport, min_interval_s=0.0 if args.replay else args.min_interval,
                          https_hosts=("publications.europa.eu", "eur-lex.europa.eu", "ec.europa.eu", gb_register.HOST))

    conn = store = None
    if not args.dry_run:
        from .db import connect
        from .sources.store import PgSourceStore, StorageClient

        storage = StorageClient(*settings.require_storage())
        conn = connect(settings.require_database())
        store = PgSourceStore(conn, storage)
    transaction = conn.transaction if conn is not None else nullcontext
    review: list[dict] | None = None
    with log_context(request_id=str(uuid.uuid4())), \
            observability.transaction("content", f"sources:import:{args.what}"):
        if args.what in ("additives", "gb-additives"):
            node = gb_register.JURISDICTION if args.what == "gb-additives" else register.JURISDICTION
            table = register.PgAdditiveTable(conn, node) if conn is not None else None
            before = register_review.read_rows(conn, node) if conn is not None else None
            outcomes = (gb_register.run(client, store, table, transaction=transaction) if args.what == "gb-additives"
                        else register.run(client, store, table, licence=licence, transaction=transaction))
            if before is not None and not any(o.status == "failed" for o in outcomes):
                review = _register_review(conn, node, before, outcomes)
        else:
            act = next((a for a in acts if a.celex == catalogue.ACT), None)
            if act is None:
                print(f"nutrivo: {catalogue.ACT} is not in the sources file", file=sys.stderr)
                return 2
            mtable = catalogue.PgMaterialTable(conn, catalogue.JURISDICTION) if conn is not None else None
            outcomes = catalogue.run(client, store, mtable, languages, title=act.title, licence=licence,
                                     transaction=transaction)
    for o in outcomes:
        print(json.dumps(o.as_dict(), ensure_ascii=False))
    for line in review or []:
        print(json.dumps(line, ensure_ascii=False))
    print(json.dumps({"summary": summary(outcomes), "requests": client.requests_sent}))
    observability.flush()
    failed_review = any(line.get("status") == "failed" for line in review or [])
    return 1 if failed_review or any(o.status == "failed" for o in outcomes) else 0


def _register_review(conn, node, before, outcomes) -> list[dict]:  # type: ignore[no-untyped-def]
    """T-216 (#426 Q4): after a register pull that wrote, the accepted additive rules whose register rows changed,
    one line per rule and a closing line with the count. Read only. A failure is a visible line and exit 1, never a
    silent drop: the import itself has committed."""
    import sentry_sdk

    from .sources import register_review

    try:
        stale = [o.id for o in outcomes if o.status == "stale" and o.id]
        rules = register_review.read_accepted_rules(conn, node)
        found = register_review.report(rules, before, register_review.read_rows(conn, node), stale)
    except Exception as exc:  # noqa: BLE001  visible, reported
        sentry_sdk.capture_exception(exc)
        log.error("register review report failed", extra=kv(reason=type(exc).__name__))
        return [{"report": register_review.REPORT, "status": "failed", "reason": f"error:{type(exc).__name__}"}]
    return [r.as_dict() for r in found] + [{"report": register_review.REPORT, "status": "done",
                                            "accepted_rules": len(rules), "rules_with_changed_rows": len(found)}]
def cmd_sources_watch(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every act was queried (withheld items are not failures); 1 when any act failed."""
    from datetime import UTC, datetime, timedelta

    from .logs import log_context
    from .sources import fetch, legislation, watch
    from .sources.http import PoliteClient, RecordingTransport, ReplayTransport, Transport, UrllibTransport

    acts, _, _ = fetch.load_sources(Path(args.sources))
    uk = [] if args.celex else legislation.load_channels(Path(args.sources))
    if args.celex:
        acts = [a for a in acts if a.celex in set(args.celex)]
        if len(acts) != len(set(args.celex)):
            print("nutrivo: --celex names an act that is not in the sources file", file=sys.stderr)
            return 2
    today = datetime.fromisoformat(args.today).date() if args.today else datetime.now(UTC).date()
    since = (datetime.fromisoformat(args.since).date() if args.since
             else today - timedelta(days=watch.DEFAULT_LOOKBACK_DAYS))
    transport: Transport = ReplayTransport(Path(args.replay)) if args.replay else UrllibTransport()
    if args.record:
        transport = RecordingTransport(transport, Path(args.record))
    client = PoliteClient(transport, min_interval_s=0.0 if args.replay else args.min_interval)

    conn, store, known = None, None, set()
    if settings.database_url:   # model calls are recorded and items already recorded are skipped
        from .db import PgStore, connect
        from .sources.horizon import PgHorizonStore

        conn = connect(settings.require_database())
        store, known = PgStore(conn), PgHorizonStore(conn).known_celex()

    def emit(report: watch.Report) -> None:
        body = report.to_json()
        if args.out:
            Path(args.out).write_text(body, encoding="utf-8")
            print(json.dumps({"summary": report.counts(), "out": args.out}))
        else:
            print(body, end="")

    run_id = str(uuid.uuid4())
    try:
        with log_context(request_id=run_id), \
                observability.cron_checkin(observability.SOURCE_WATCH_MONITOR), \
                observability.transaction("content", "sources:watch"), \
                observability.content_observation(f"sources:watch:{run_id}", {"request_id": run_id}):
            uk_client = legislation.client_for(transport, 0.0 if args.replay else args.min_interval)
            national = legislation.watch(uk, uk_client, since) if uk else None
            report = watch.run(acts, client, models.configure(settings), run_id=run_id, since=since, today=today,
                               known_celex=known, store=store, max_items=args.max_items, national=national)
            emit(report)                 # the report is written even when an act failed
            if report.failures:          # and the check-in reports the run as an error
                feeds = set(report.national_feeds)
                failed_feeds = sum(1 for f in report.failures if f.act in feeds)
                raise watch.WatchFailed(f"{len(report.failures) - failed_feeds} of {len(acts)} acts and "
                                        f"{failed_feeds} of {len(feeds)} feeds failed")
    except watch.WatchFailed as exc:
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 1
    finally:
        if conn is not None:
            conn.close()
        observability.flush()
    return 0


def cmd_horizon_record(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 recorded or unchanged; 3 refused, including a conflict with an existing row (reason code on stderr)."""
    from datetime import date

    from .db import connect
    from .sources import horizon

    def day(value: str | None) -> date | None:
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            raise horizon.RecordRefused(f"{value[:20]!r} is not a date (YYYY-MM-DD)", "bad_date") from None

    try:
        item = horizon.report_item(Path(args.report), args.celex)
        rec = horizon.recording(item, args.stage, expected_date=day(args.expected_date),
                                effective_from=day(args.effective_from), notes=args.notes)
    except horizon.RecordRefused as exc:
        print(f"nutrivo: refused ({exc.reason}): {exc}", file=sys.stderr)
        return 3
    conn = connect(settings.require_database())
    try:
        status, item_id = horizon.PgHorizonStore(conn).record(rec)
    except horizon.RecordRefused as exc:
        print(f"nutrivo: refused ({exc.reason}): {exc}", file=sys.stderr)
        return 3
    finally:
        conn.close()
    log.info("horizon item " + status, extra=kv(celex=rec.celex, stage=rec.stage, horizon_item_id=item_id))
    print(json.dumps({"status": status, "id": item_id, "celex": rec.celex, "stage": rec.stage}))
    return 0


def cmd_content_extract(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every pair is stored, updated, unchanged, extracted (dry run), skipped or withheld; 1 when any
    failed. Withheld and skipped are visible states with a reason, not failures: a person reads them in the output."""
    from .content import extract, targets
    from .content.store import PgCandidateStore, PgRegisterReader, PgSourceReader
    from .db import connect
    from .logs import log_context
    from .sources import fetch
    from .sources.store import StorageClient

    acts, languages, _ = fetch.load_sources(Path(args.sources))
    chosen = targets.load_targets(Path(args.targets), {a.celex for a in acts})
    if args.target:
        chosen = [t for t in chosen if t.key in set(args.target)]
        if len(chosen) != len(set(args.target)):
            print("nutrivo: --target names a key that is not in the targets file", file=sys.stderr)
            return 2
    if args.lang:
        languages = [lang for lang in languages if lang in set(args.lang)]
    conn = connect(settings.require_database())
    try:
        reader = PgSourceReader(conn, StorageClient(*settings.require_storage()))
        store = None if args.dry_run else PgCandidateStore(conn)
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "content:extract"):
            results = extract.run(chosen, reader, store, models.configure(settings), languages=languages,
                                  register=PgRegisterReader(conn, "EU"))   # the targets are EU acts
    finally:
        conn.close()
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    print(json.dumps({"summary": counts}))
    observability.flush()
    return 1 if counts.get("failed") else 0


def cmd_content_nutrion_hints(settings: Settings, args: argparse.Namespace) -> int:
    """T-224 (D-45): write the Nutrion reviewer hint sheet. Reads the Nutrion checkout, T-222's worklist, the targets
    and Nutrivo's stored English texts (read only); writes only the JSON file, never the database."""
    from .content import hints, targets
    from .content.store import PgSourceReader
    from .db import connect
    from .logs import log_context
    from .sources import fetch
    from .sources.store import StorageClient

    acts, _, _ = fetch.load_sources(Path(args.sources))
    chosen = targets.load_targets(Path(args.targets), {a.celex for a in acts})
    conn = connect(settings.require_database())
    try:
        reader = PgSourceReader(conn, StorageClient(*settings.require_storage()))
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "content:nutrion-hints"):
            sheet = hints.build(Path(args.nutrion), Path(args.worklist).read_text(encoding="utf-8"), chosen, reader)
    except hints.HintError as exc:
        print(f"nutrivo: refused: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()
    hints.write(sheet, Path(args.out))
    counts: dict[str, int] = {}
    for t in sheet["targets"].values():
        for h in t["hints"]:
            counts[h["quote"]["status"]] = counts.get(h["quote"]["status"], 0) + 1
    print(json.dumps({"targets": len(sheet["targets"]), "quotes": counts, "out": args.out}))
    observability.flush()
    return 0


def cmd_content_detectors(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every detector is stored, unchanged, extracted (dry run), skipped or withheld; 1 when any failed.
    Writes candidate ref.particular_detectors only; a person accepts or rejects each one (app.decide_detector, D-46)."""
    from .content import detectors
    from .content.store import PgDetectorStore, PgSourceReader
    from .db import connect
    from .logs import log_context
    from .sources import fetch
    from .sources.store import StorageClient

    acts, languages, _ = fetch.load_sources(Path(args.sources))
    chosen = detectors.load_targets(Path(args.targets), {a.celex for a in acts})
    if args.detector:
        chosen = [t for t in chosen if t.key in set(args.detector)]
        if len(chosen) != len(set(args.detector)):
            print("nutrivo: --detector names a key that is not in the detector targets file", file=sys.stderr)
            return 2
    requested = [lang for lang in languages if lang in set(args.lang)] if args.lang else None
    conn = connect(settings.require_database())
    try:
        reader = PgSourceReader(conn, StorageClient(*settings.require_storage()))
        store = None if args.dry_run else PgDetectorStore(conn)
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "content:detectors"):
            results = detectors.run(chosen, reader, store, models.configure(settings), node=args.node,
                                    languages=requested or languages)
    finally:
        conn.close()
    counts: dict[str, int] = {}
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
        counts[r.status] = counts.get(r.status, 0) + 1
    print(json.dumps({"summary": counts}))
    observability.flush()
    return 1 if counts.get("failed") else 0


def cmd_content_terms(settings: Settings, args: argparse.Namespace) -> int:
    """Exit 0 when every term is stored, unchanged, extracted (dry run), skipped or withheld; 1 when any failed.
    Writes candidate ref.term_entries only; a person accepts each language in /admin/terms (K03)."""
    from .content import terms
    from .content.store import PgSourceReader, PgTermStore
    from .db import connect
    from .logs import log_context
    from .sources import fetch
    from .sources.store import StorageClient

    acts, languages, _ = fetch.load_sources(Path(args.sources))
    chosen = terms.load_groups(Path(args.groups), {a.celex for a in acts})
    if args.group:
        chosen = [g for g in chosen if g.group in set(args.group)]
        if len(chosen) != len(set(args.group)):
            print("nutrivo: --group names a group that is not in the term groups file", file=sys.stderr)
            return 2
    if args.lang:
        languages = [lang for lang in languages if lang in set(args.lang)]
    conn = connect(settings.require_database())
    try:
        reader = PgSourceReader(conn, StorageClient(*settings.require_storage()))
        store = None if args.dry_run else PgTermStore(conn)
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "content:terms"):
            results = terms.run(chosen, reader, store, models.configure(settings), node=args.node,
                                languages=languages)
    finally:
        conn.close()
    counts: dict[str, int] = {}
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
        counts[r.status] = counts.get(r.status, 0) + 1
    print(json.dumps({"summary": counts}))
    observability.flush()
    return 1 if counts.get("failed") else 0


def cmd_content_terms_evidence(settings: Settings, args: argparse.Namespace) -> int:
    """T-317, no model. Exit 0 when every candidate is located, unchanged or reported not_located; 1 when any failed.
    Writes ref.term_evidence rows only, never a term, a status or a decision."""
    from .content import terms, terms_evidence
    from .content.store import PgSourceReader, PgTermStore
    from .db import connect
    from .logs import log_context
    from .sources import fetch
    from .sources.store import StorageClient

    acts, _, _ = fetch.load_sources(Path(args.sources))
    groups = terms.load_groups(Path(args.groups), {a.celex for a in acts})
    conn = connect(settings.require_database())
    try:
        reader = PgSourceReader(conn, StorageClient(*settings.require_storage()))
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "content:terms-evidence"):
            results = terms_evidence.backfill(groups, reader, PgTermStore(conn), dry_run=args.dry_run)
    finally:
        conn.close()
    counts: dict[str, int] = {}
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
        counts[r.status] = counts.get(r.status, 0) + 1
    print(json.dumps({"summary": counts}))
    observability.flush()
    return 1 if counts.get("failed") else 0


def cmd_evals_claims(settings: Settings, args: argparse.Namespace) -> int:
    """Read only. Exit 0 when every language meets the threshold (a synthetic run: when every case ran and was
    recorded), 1 when not, 2 when the set or the rule cannot be read. stdout carries the report alone."""
    from .evals import claims
    from .logs import log_context

    languages = sorted(set(args.lang))
    try:
        if args.synthetic:
            spec = claims.load_synthetic_rule(Path(args.evals) / "synthetic")
            cases = claims.load_sets(Path(args.evals) / "synthetic", languages, synthetic=True)
        else:
            from .db import connect

            conn = connect(settings.require_database())
            try:
                conn.execute("set session characteristics as transaction read only")
                found = claims.PgRuleReader(conn).claim_rule(args.rule_key, args.rule_version)
            finally:
                conn.close()
            if found is None:
                print(f"nutrivo: no claim_judgement rule version for {args.rule_key}", file=sys.stderr)
                return 2
            spec = found
            cases = claims.load_sets(Path(args.evals), languages, synthetic=False)
    except (claims.EvalSetInvalid, claims.RuleSpecInvalid) as exc:
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 2
    recorder = claims.LangfuseRecorder(observability.langfuse(), send=settings.langfuse_enabled)
    try:
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("eval", "evals:claims") as txn:
            txn.set_attribute("rule_key", spec.rule_key)
            report = claims.run(models.configure(settings), spec, cases, recorder,
                                prompt_version=args.prompt_version)
            txn.set_attribute("passed", report.passed)
    except claims.EvalSetInvalid as exc:
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 2
    finally:
        observability.flush()
    body = json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str)
    if args.out:
        Path(args.out).write_text(body + "\n", encoding="utf-8")
    print(body)
    if not report.complete:
        return 1
    return 0 if report.synthetic or report.passed else 1


def cmd_config(settings: Settings) -> int:
    print(settings.model_dump_json(indent=2))
    return 0


def cmd_fixtures_run(settings: Settings, args: argparse.Namespace) -> int:
    """Everything is read in one repeatable-read, read-only transaction. A draft's run is then recorded in its own
    short transaction, with the digest read in that same snapshot; a released ruleset's run writes nothing. stdout
    carries the report alone, so --format json stays machine-readable."""
    from . import engine  # noqa: F401  registers the evaluators in fixtures_runner.EVALUATORS
    from . import fixtures_runner as fr
    from .db import connect

    dsn = settings.require_database()
    target = args.draft or args.ruleset
    try:
        with observability.transaction("cli", "fixtures.run") as txn:
            txn.set_attribute("ruleset_version", target)
            txn.set_attribute("draft", bool(args.draft))
            conn = connect(dsn)
            try:
                conn.execute("set session characteristics as transaction isolation level repeatable read, read only")
                with conn.transaction():
                    if args.draft:
                        store = fr.DraftFixtureStore(conn)
                        digest = store.digest(args.draft)
                    else:
                        store = fr.PgFixtureStore(conn)
                    report = fr.run(store, target, Path(args.golden))
                if args.draft:
                    conn.execute("set session characteristics as transaction read write")
                    with conn.transaction():
                        run_id = fr.record_run(conn, args.draft, digest, report)
                    log.info("fixture run recorded", extra=kv(draft=args.draft, run_id=run_id, passed=report.passed))
            finally:
                conn.close()
            txn.set_attribute("passed", report.passed)
    except fr.UnknownRuleset as exc:
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 2
    finally:
        observability.flush()
    body = json.dumps(report.to_dict(), indent=2, default=str)
    if args.out:
        Path(args.out).write_text(body + "\n", encoding="utf-8")
    if args.junit:
        Path(args.junit).write_text(fr.to_junit(report) + "\n", encoding="utf-8")
    print(body if args.format == "json" else fr.format_text(report))
    return 0 if report.passed else 1


def cmd_fixtures_draft(settings: Settings, args: argparse.Namespace) -> int:
    """Each version is its own transaction (lock, reads, inserts). stdout carries one JSON line per fixture and the
    summary alone; logs go to stderr."""
    from . import fixtures_draft as fd
    from .db import connect
    from .logs import log_context

    conn = connect(settings.require_database())
    try:
        with log_context(request_id=str(uuid.uuid4())), \
                observability.transaction("content", "fixtures:draft") as txn:
            txn.set_attribute("dry_run", bool(args.dry_run))
            results = fd.run(fd.PgDraftStore(conn), args.rule, dry_run=args.dry_run, transaction=conn.transaction)
    finally:
        conn.close()
        observability.flush()
    for r in results:
        print(json.dumps(r.as_dict(), ensure_ascii=False))
    counts = fd.summary(results)
    print(json.dumps({"summary": counts}))
    return 1 if counts.get("failed") else 0


def cmd_demo_snapshot(settings: Settings, args: argparse.Namespace) -> int:
    """The public site's hero: the engine's answer on the synthetic demo pack, read in one read-only snapshot."""
    from . import demo_snapshot as ds
    from .db import connect

    conn = connect(settings.require_database())
    try:
        with observability.transaction("cli", "demo.snapshot") as txn:
            conn.execute("set session characteristics as transaction isolation level repeatable read, read only")
            with conn.transaction():
                snap = ds.snapshot(conn, ruleset_version=args.ruleset)
            txn.set_attribute("ruleset_version", snap["ruleset_version"])
    finally:
        conn.close()
        observability.flush()
    Path(args.out).write_text(ds.dumps(snap), encoding="utf-8")
    log.info("demo snapshot written", extra=kv(ruleset_version=snap["ruleset_version"], out=args.out))
    return 0


def cmd_staff(settings: Settings, args: argparse.Namespace) -> int:
    """stdout carries one JSON line: the result, or the refusal with its reason. Logs carry the user id only."""
    import sentry_sdk

    from . import staff

    url, key = settings.require_auth_admin()
    admin = staff.AuthAdmin(url, key)
    try:
        with observability.transaction("cli.staff", f"staff {args.staff_command}"):
            out = _staff_run(staff, admin, args)
    except staff.StaffRefused as exc:
        print(json.dumps({"action": args.staff_command, "status": "refused", "reason": exc.reason, "rows": 0}))
        print(f"nutrivo: refused ({exc.reason}): {exc}", file=sys.stderr)
        return 3
    except staff.UnexpectedChange as exc:
        sentry_sdk.capture_exception(exc)
        print(json.dumps(exc.result, ensure_ascii=False))
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 2
    except staff.AdminApiError as exc:
        sentry_sdk.capture_exception(exc)
        print(f"nutrivo: {exc}", file=sys.stderr)
        return 2
    finally:
        observability.flush()
    print(json.dumps(out, ensure_ascii=False))
    return 0


def _staff_run(staff, admin, args: argparse.Namespace) -> dict:  # type: ignore[no-untyped-def]
    if args.staff_command == "list":
        return staff.listing(admin)  # type: ignore[no-any-return]
    out = staff.change(admin, args.staff_command, args.email, dry_run=args.dry_run)
    log.info("staff access " + out["status"], extra=kv(action=out["action"], user_id=out["user_id"],
                                                     dry_run=out["dry_run"]))
    return out  # type: ignore[no-any-return]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nutrivo", description="Nutrivo worker commands")
    sub = parser.add_subparsers(dest="command", metavar="command")
    sub.add_parser("work", help="run the job loop")
    sub.add_parser("reap", help="requeue jobs running past their lease, once")
    sub.add_parser("config", help="print the resolved settings with secrets masked")
    sources = sub.add_parser("sources", help="official source texts (docs/12)")
    sources_sub = sources.add_subparsers(dest="sources_command", metavar="command", required=True)
    f = sources_sub.add_parser("fetch", help="fetch the latest consolidated texts and store them with sha256")
    f.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    f.add_argument("--celex", action="append", help="only this act (repeatable)")
    f.add_argument("--national", action="append", metavar="ID",
                   help="only this national text, e.g. eur/2009/767 or FOR-2011-04-02-360 (repeatable)")
    f.add_argument("--lang", action="append", help="only this language (repeatable)")
    f.add_argument("--dry-run", action="store_true", help="fetch and hash only; write nothing")
    f.add_argument("--min-interval", type=float, default=2.0, help="seconds between requests (default 2)")
    f.add_argument("--record", metavar="DIR", help="also write every exchange to DIR (test recordings)")
    f.add_argument("--replay", metavar="DIR", help="serve recorded exchanges from DIR instead of the network")
    imp = sources_sub.add_parser("import", help="import the Feed Additives Register or the Catalogue of feed materials")
    imp.add_argument("what", choices=("additives", "gb-additives", "materials"),
                     help="additives: the EU register; gb-additives: the GB one; materials: the Catalogue")
    imp.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    imp.add_argument("--dry-run", action="store_true", help="fetch, hash and plan only; write nothing")
    imp.add_argument("--min-interval", type=float, default=2.0, help="seconds between requests (default 2)")
    imp.add_argument("--record", metavar="DIR", help="also write every exchange to DIR (test recordings)")
    imp.add_argument("--replay", metavar="DIR", help="serve recorded exchanges from DIR instead of the network")
    w = sources_sub.add_parser("watch", help="list new documents linked to the followed acts, triaged for a person")
    w.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    w.add_argument("--celex", action="append", help="only this act (repeatable)")
    w.add_argument("--since", help="documents dated on or after this day (default: 14 days before --today)")
    w.add_argument("--today", help="the run date, YYYY-MM-DD (default: today, UTC)")
    w.add_argument("--max-items", type=int, default=60, help="model calls per run at most (default 60)")
    w.add_argument("--out", help="write the JSON report to this file instead of stdout")
    w.add_argument("--min-interval", type=float, default=2.0, help="seconds between requests (default 2)")
    w.add_argument("--record", metavar="DIR", help="also write every exchange to DIR (test recordings)")
    w.add_argument("--replay", metavar="DIR", help="serve recorded exchanges from DIR instead of the network")
    hz = sub.add_parser("horizon", help="horizon items (J01)").add_subparsers(dest="horizon_command",
                                                                           metavar="command", required=True)
    rec = hz.add_parser("record", help="a person records a horizon item from a source-watch report")
    rec.add_argument("--report", required=True, help="the JSON report written by `nutrivo sources watch`")
    rec.add_argument("--celex", required=True, help="the item's CELEX id, as the report lists it")
    rec.add_argument("--stage", required=True, help="proposal, draft, consultation, adopted, published or in_force")
    rec.add_argument("--expected-date", help="YYYY-MM-DD, as the person reads it in the official text")
    rec.add_argument("--effective-from", help="YYYY-MM-DD; only for adopted, published or in_force (BE-37)")
    rec.add_argument("--notes", help="the person's own note")
    report = sub.add_parser("report", help="label report PDFs (I01)").add_subparsers(dest="report_command",
                                                                                metavar="command", required=True)
    rr = report.add_parser("rerender", help="re-render an issued report by its reference and compare (BE-26)")
    rr.add_argument("ref", help="the report's reference, as printed on it")
    rr.add_argument("--out", help="also write the re-rendered PDF to this file")
    content = sub.add_parser("content", help="content operations over stored sources (docs/12)")
    content_sub = content.add_subparsers(dest="content_command", metavar="command", required=True)
    x = content_sub.add_parser("extract", help="K01/K02: two independent extractions per target into candidates")
    x.add_argument("--targets", default=str(WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml"))
    x.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    x.add_argument("--target", action="append", help="only this rule key (repeatable)")
    x.add_argument("--lang", action="append", help="only this language (repeatable)")
    x.add_argument("--dry-run", action="store_true", help="extract and compare; write no candidate")
    tm = content_sub.add_parser("terms", help="K01/K02 for terms: candidate term entries, per language, verbatim")
    tm.add_argument("--groups", default=str(WORKER_ROOT.parent / "content" / "candidates" / "eu-core-terms.yaml"))
    tm.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    tm.add_argument("--group", action="append", help="only this term group (repeatable)")
    tm.add_argument("--lang", action="append", help="only this language (repeatable)")
    tm.add_argument("--node", required=True,
                    help="T-1154: the jurisdiction node these candidates are extracted for (EU, UK-GB, UK-NI, NO-NO, CH-CH); every candidate is held for it, whatever its source's own jurisdiction")
    tm.add_argument("--dry-run", action="store_true", help="extract and compare; write no term entry")
    te = content_sub.add_parser("terms-evidence",
                                help="T-317: locate each candidate term in its own stored source, no model (evidence only)")
    te.add_argument("--groups", default=str(WORKER_ROOT.parent / "content" / "candidates" / "eu-core-terms.yaml"))
    te.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    te.add_argument("--dry-run", action="store_true", help="locate and report; write no evidence")
    nh = content_sub.add_parser("nutrion-hints", help="T-224: the Nutrion reviewer hint sheet (D-45; never content)")
    nh.add_argument("--nutrion", required=True, help="a checkout of Retzlik/nutrion (read only)")
    nh.add_argument("--worklist", default=str(WORKER_ROOT.parent / "content" / "candidates" / "research" / "nutrion-targets.md"))
    nh.add_argument("--targets", default=str(WORKER_ROOT.parent / "content" / "candidates" / "eu-core.yaml"))
    nh.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    nh.add_argument("--out", default=str(WORKER_ROOT.parent / "content" / "candidates" / "research" / "nutrion-hints.json"))
    dt = content_sub.add_parser("detectors", help="K01/K02 for structured detectors (D-46): candidates, verbatim")
    dt.add_argument("--targets",
                    default=str(WORKER_ROOT.parent / "content" / "candidates" / "eu-core-detectors.yaml"))
    dt.add_argument("--sources", default=str(WORKER_ROOT.parent / "content" / "sources.yaml"))
    dt.add_argument("--detector", action="append", help="only this detector key (repeatable)")
    dt.add_argument("--lang", action="append", help="only this language (repeatable)")
    dt.add_argument("--node", required=True,
                    help="T-1154: the jurisdiction node these candidates are extracted for (EU, UK-GB, UK-NI, NO-NO, CH-CH); every candidate is held for it, whatever its source's own jurisdiction")
    dt.add_argument("--dry-run", action="store_true", help="extract and compare; write no detector")
    evals = sub.add_parser("evals", help="model evaluation harnesses (docs/07)")
    evals_sub = evals.add_subparsers(dest="evals_command", metavar="command", required=True)
    ev = evals_sub.add_parser("claims", help="judge a claim rule's evaluation sets; a Langfuse dataset run")
    which = ev.add_mutually_exclusive_group(required=True)
    which.add_argument("--rule-key", help="the claim_judgement rule to evaluate (its params come from ref)")
    which.add_argument("--synthetic", action="store_true", help="the harness's own synthetic rule and cases")
    ev.add_argument("--rule-version", type=int, help="this rule version (default: the latest not rejected)")
    ev.add_argument("--lang", action="append", required=True, help="a language set to run (repeatable)")
    ev.add_argument("--evals", default=str(WORKER_ROOT / "evals" / "claims"), help="the evaluation sets")
    ev.add_argument("--prompt-version", default="v1", help="claim_judgement prompt version (default v1)")
    ev.add_argument("--out", help="also write the JSON report to this file")
    demo = sub.add_parser("demo-snapshot", help="the public site's hero: the engine's answer on the demo pack (T-1116)")
    demo.add_argument("--ruleset", help="a released ruleset version (default: the latest released)")
    demo_out = WORKER_ROOT.parent / "apps" / "web" / "src" / "content" / "demo-snapshot.json"
    demo.add_argument("--out", default=str(demo_out), help="default apps/web/src/content/demo-snapshot.json")
    from .fixtures_runner import GOLDEN_DIR
    fixtures = sub.add_parser("fixtures", help="fixture commands").add_subparsers(dest="fixtures_command",
                                                                                    metavar="subcommand")
    fx_run = fixtures.add_parser("run", help="run the fixtures against a ruleset and compare with the ground truth")
    target = fx_run.add_mutually_exclusive_group(required=True)
    target.add_argument("--ruleset", help="a released ruleset version id, e.g. 2026.11-a (read only)")
    target.add_argument("--draft", help="a ruleset draft id; the run is recorded for the release gate (K05)")
    fx_run.add_argument("--format", choices=("text", "json"), default="text", help="stdout format")
    fx_run.add_argument("--out", help="also write the JSON report to this file")
    fx_run.add_argument("--junit", help="also write a JUnit XML report to this file")
    fx_run.add_argument("--golden", default=str(GOLDEN_DIR), help="golden labels, read only (default fixtures/golden)")
    fx_draft = fixtures.add_parser("draft", help="propose passed, failed and withheld fixtures for accepted versions")
    fx_draft.add_argument("--rule", help="only this rule key")
    fx_draft.add_argument("--dry-run", action="store_true", help="build and check against the engine; write nothing")
    st = sub.add_parser("staff", help="staff access (app_metadata.nutrivo_staff) via the Auth admin API (docs/12)")
    st_sub = st.add_subparsers(dest="staff_command", metavar="command", required=True)
    for action, text in (("grant", "set nutrivo_staff: true for exactly one user"),
                         ("revoke", "remove nutrivo_staff from exactly one user")):
        sp = st_sub.add_parser(action, help=text)
        sp.add_argument("--email", required=True, help="the user's email (matched case-insensitively, exactly once)")
        sp.add_argument("--dry-run", action="store_true", help="show what would change; change nothing")
    st_sub.add_parser("list", help="the emails that hold the flag")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command or (args.command == "fixtures" and not args.fixtures_command):
        parser.print_help()
        return 0
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"nutrivo: configuration error: {exc}", file=sys.stderr)
        return 2
    if args.command == "fixtures":
        _start(settings, log_stream=sys.stderr, command=args.command)   # stdout carries the report only
        try:
            if args.fixtures_command == "draft":
                return cmd_fixtures_draft(settings, args)
            return cmd_fixtures_run(settings, args)
        except ConfigError as exc:
            print(f"nutrivo: configuration error: {exc}", file=sys.stderr)
            return 2
    if args.command != "config":   # the watch's and the harness's stdout carry their reports alone
        watching = ((args.command == "sources" and args.sources_command == "watch")
                    or args.command in ("evals", "staff"))
        _start(settings, log_stream=sys.stderr if watching else None, command=args.command)
    try:
        if args.command == "sources":
            if args.sources_command == "watch":
                return cmd_sources_watch(settings, args)
            if args.sources_command == "import":
                return cmd_sources_import(settings, args)
            return cmd_sources_fetch(settings, args)
        if args.command == "horizon":
            return cmd_horizon_record(settings, args)
        if args.command == "content":
            if args.content_command == "terms":
                return cmd_content_terms(settings, args)
            if args.content_command == "terms-evidence":
                return cmd_content_terms_evidence(settings, args)
            if args.content_command == "nutrion-hints":
                return cmd_content_nutrion_hints(settings, args)
            if args.content_command == "detectors":
                return cmd_content_detectors(settings, args)
            return cmd_content_extract(settings, args)
        if args.command == "report":
            return cmd_report_rerender(settings, args)
        if args.command == "evals":
            return cmd_evals_claims(settings, args)
        if args.command == "staff":
            return cmd_staff(settings, args)
        if args.command == "demo-snapshot":
            return cmd_demo_snapshot(settings, args)
        return {"work": cmd_work, "reap": cmd_reap, "config": cmd_config}[args.command](settings)
    except ConfigError as exc:
        print(f"nutrivo: configuration error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
