-- Audit finding 4 (founder decision on #38, 8 Dec 2026): releasing a ruleset snapshots the accepted term register it
-- reads, so a term accepted after the release can no longer change what a released ruleset matches. Two checks pinned
-- to the same ruleset_version then always read the same terms (non-negotiable 5). Follows #197, which did the same
-- for coverage. Additive only (expand).
--
-- ref.ruleset_term_snapshots marks a ruleset whose terms were snapshotted at its release; ref.ruleset_terms lists the
-- term entries in that snapshot: every accepted entry pinned to no ruleset at that moment (what a draft reads, and
-- what its fixture run judged). Both are insert-only. A released ruleset with a snapshot reads its own pinned entries,
-- else its snapshot, never the live register (worker: fixtures_runner.accepted_terms). Drafts keep reading the live
-- accepted entries pinned to none. A ruleset released before this migration has no snapshot and reads as before.
--
-- The snapshot is taken by a trigger on ref.ruleset_versions, in the release's own transaction, whenever a ruleset is
-- inserted (every row there is a released ruleset; drafts live in ref.ruleset_drafts): app.release_ruleset is
-- unchanged.

create table ref.ruleset_term_snapshots (         -- insert-only: one row per released ruleset with a term snapshot
  ruleset_version text primary key references ref.ruleset_versions(id),
  taken_at        timestamptz not null default now(),
  entries         int not null check (entries >= 0)
);

create table ref.ruleset_terms (                  -- insert-only: the term entries a released ruleset reads
  ruleset_version text not null references ref.ruleset_term_snapshots(ruleset_version) deferrable initially deferred,
  term_entry_id   uuid not null references ref.term_entries(id),
  primary key (ruleset_version, term_entry_id)
);

alter table ref.ruleset_term_snapshots enable row level security;
alter table ref.ruleset_terms enable row level security;
create policy ruleset_term_snapshots_read on ref.ruleset_term_snapshots for select to authenticated using (true);
create policy ruleset_terms_read on ref.ruleset_terms for select to authenticated using (true);
revoke all on ref.ruleset_term_snapshots, ref.ruleset_terms from public, anon;
grant select on ref.ruleset_term_snapshots, ref.ruleset_terms to authenticated;
-- Written only by the release's security-definer trigger, as the owner (as ref.ruleset_seals): no role may insert, so
-- nobody can add terms to a released ruleset or a snapshot to one released before this migration.
revoke all on ref.ruleset_term_snapshots, ref.ruleset_terms from service_role;
grant select on ref.ruleset_term_snapshots, ref.ruleset_terms to service_role;

do $$
declare t text;
begin
  foreach t in array array['ref.ruleset_term_snapshots','ref.ruleset_terms'] loop
    execute format('revoke update, delete, truncate on %s from authenticated, service_role, anon', t);
    execute format('create trigger insert_only_row before update or delete on %s for each row execute function private.reject_mutation()', t);
    execute format('create trigger insert_only_truncate before truncate on %s for each statement execute function private.reject_mutation()', t);
  end loop;
end $$;

create function private.snapshot_ruleset_terms() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  -- One statement reads the register once, so the marker's count is exactly the rows written even if a term decision
  -- commits during the release (the foreign key to the marker is checked at commit).
  with taken as (
    insert into ref.ruleset_terms (ruleset_version, term_entry_id)
    select new.id, e.id from ref.term_entries e where e.status = 'accepted' and e.ruleset_version is null
    returning 1)
  insert into ref.ruleset_term_snapshots (ruleset_version, entries) select new.id, count(*)::int from taken;
  return new;
end $$;
revoke all on function private.snapshot_ruleset_terms() from public, anon, authenticated;

create trigger ruleset_terms_snapshot after insert on ref.ruleset_versions
  for each row execute function private.snapshot_ruleset_terms();
