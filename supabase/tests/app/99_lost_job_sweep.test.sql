-- Incident #667 · a job 'queued' with no pgmq message. First the three candidate causes, each tested deterministically
-- against the enqueue paths; then private.resend_lost_jobs, which re-sends such a job a bounded number of times and
-- then fails it with the reason code job_lost (docs/18).
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(42);
set local client_min_messages = warning;

insert into auth.users (id, email) values ('00000000-0000-4000-8667-0000000000a1','alice@a.test');
insert into app.people (id, user_id, display_name, email)
values ('10000000-0000-4000-8667-0000000000a1','00000000-0000-4000-8667-0000000000a1','alice','alice@a.test');
insert into app.workspaces (id, name, plan, status) values ('20000000-0000-4000-8667-00000000000a','Workspace A','basic','active');
insert into app.families (id, workspace_id, name)
values ('30000000-0000-4000-8667-00000000000a','20000000-0000-4000-8667-00000000000a','Family A');
insert into app.memberships (workspace_id, person_id, role)
values ('20000000-0000-4000-8667-00000000000a','10000000-0000-4000-8667-0000000000a1','editor');
insert into app.products (id, workspace_id, family_id, name)
values ('40000000-0000-4000-8667-00000000000a','20000000-0000-4000-8667-00000000000a','30000000-0000-4000-8667-00000000000a','Product A');

create temp table t_ids (name text primary key, id uuid);
grant all on t_ids to authenticated;
create function pg_temp.as_alice() returns void language sql as $$
  select set_config('request.jwt.claims',
                    json_build_object('sub', '00000000-0000-4000-8667-0000000000a1', 'role', 'authenticated')::text, true)
$$;
create function pg_temp.register(p_sha text) returns uuid language sql as $$
  select app.register_artwork('40000000-0000-4000-8667-00000000000a',
    '20000000-0000-4000-8667-00000000000a/40000000-0000-4000-8667-00000000000a/' || p_sha || '.pdf', p_sha, 'label.pdf',
    'application/pdf')
$$;
create function pg_temp.job(p_name text) returns app.jobs language sql as $$
  select j from app.jobs j where j.id = (select id from t_ids where name = p_name)
$$;
-- Messages for a job in its queue, visible or hidden.
create function pg_temp.msgs(p_name text) returns bigint language sql as $$
  select count(*) from pgmq.q_extract q where q.message ->> 'job_id' = (select id from t_ids where name = p_name)::text
$$;
create function pg_temp.archived(p_name text) returns bigint language sql as $$
  select count(*) from pgmq.a_extract a where a.message ->> 'job_id' = (select id from t_ids where name = p_name)::text
$$;
create function pg_temp.age(p_name text) returns void language sql as $$
  update app.jobs set updated_at = now() - interval '10 minutes' where id = (select id from t_ids where name = p_name)
$$;
create function pg_temp.sweep() returns table (job_id uuid, status text, resends int) language sql as $$
  select s.job_id, s.status, s.resends::int from private.resend_lost_jobs(300, 3) s
$$;

-- ═══ Root cause: the three candidates on #667 ═══════════════════════════════════════════════════════════════════

-- Every new artwork's extract job is created with exactly one message, in the same transaction.
select pg_temp.as_alice();
set local role authenticated;
insert into t_ids values ('av1', pg_temp.register(repeat('1', 64)));
reset role;
select set_config('request.jwt.claims', '', true);
insert into t_ids select 'job1', j.id from app.jobs j, t_ids t
where t.name = 'av1' and j.idempotency_key = 'extract:' || t.id::text;
select is(pg_temp.msgs('job1'), 1::bigint, '[#667] register_artwork queues its extract job with exactly one message');

-- Candidate 2: the ON CONFLICT branch. The same bytes return the same artwork before private.enqueue is reached, and a
-- new artwork's key extract:<new id> can never conflict, so register_artwork never takes that branch.
select pg_temp.as_alice();
set local role authenticated;
select is(pg_temp.register(repeat('1', 64)), (select id from t_ids where name = 'av1'),
          '[#667][candidate 2] registering the same bytes again returns the same artwork');
reset role;
select set_config('request.jwt.claims', '', true);
select is(pg_temp.msgs('job1'), 1::bigint,
          '[#667][candidate 2] ... and sends nothing, so it neither loses nor doubles the message');
-- The branch itself returns the existing job without sending: harmless while that job still has its message, and a
-- job whose message was lost is the sweep's (below).
select is(private.enqueue('extract', '20000000-0000-4000-8667-00000000000a',
                          'extract:' || (select id from t_ids where name = 'av1')::text, '{}'),
          (select id from t_ids where name = 'job1'),
          '[#667][candidate 2] private.enqueue on an existing key returns that job');
select is(pg_temp.msgs('job1'), 1::bigint, '[#667][candidate 2] ... and sends no second message');

-- Candidate 1: app.retry_extraction sends its own message, but only for a failed job, in the same transaction that
-- sets it back to queued; for a queued job it changes nothing.
select pg_temp.as_alice();
set local role authenticated;
select is(app.retry_extraction((select id from t_ids where name = 'av1')), (select id from t_ids where name = 'job1'),
          '[#667][candidate 1] retrying a queued extraction returns its job');
reset role;
select set_config('request.jwt.claims', '', true);
select is(pg_temp.msgs('job1'), 1::bigint, '[#667][candidate 1] ... and sends nothing');
delete from pgmq.q_extract where message ->> 'job_id' = (select id from t_ids where name = 'job1')::text;
update app.jobs set status = 'failed', attempts = 5, last_error = 'x' where id = (select id from t_ids where name = 'job1');
select pg_temp.as_alice();
set local role authenticated;
select app.retry_extraction((select id from t_ids where name = 'av1'));
reset role;
select set_config('request.jwt.claims', '', true);
select is(((pg_temp.job('job1')).status, pg_temp.msgs('job1')), ('queued'::text, 1::bigint),
          '[#667][candidate 1] retrying a failed extraction queues it with exactly one message');

-- Candidate 3: something else removes the message. A non-claiming read leaves it in the queue (hidden only); only a
-- purge, delete or pop removes it without a claim (attempts stays 0) and without an archive row: the incident's exact
-- signature. In the repository that is the worker tests' pgmq.purge_queue on a database a running worker shares.
select is((select count(*) from pgmq.read('extract', 30, 100) r where r.message ->> 'job_id' = (select id from t_ids where name = 'job1')::text),
          1::bigint, '[#667][candidate 3] a reader that only reads gets the message ...');
select is(pg_temp.msgs('job1'), 1::bigint, '[#667][candidate 3] ... and leaves it in the queue (hidden), so reading alone never loses it');
select pgmq.purge_queue('extract');
select is(((pg_temp.job('job1')).status, (pg_temp.job('job1')).attempts, pg_temp.msgs('job1'), pg_temp.archived('job1')),
          ('queued'::text, 0, 0::bigint, 0::bigint),
          '[#667][candidate 3] a purge leaves the job queued with attempts 0, no message and no archive row (the incident)');

-- ═══ The sweep ══════════════════════════════════════════════════════════════════════════════════════════════════
select ok(not has_function_privilege('authenticated', 'private.resend_lost_jobs(int, int, int)', 'execute')
          and not has_function_privilege('anon', 'private.resend_lost_jobs(int, int, int)', 'execute'),
          '[#667] no client may run the sweep');
select pg_temp.as_alice();
set local role service_role;
select set_config('request.jwt.claims', '{"role":"authenticated"}', true);
select throws_ok($$select * from private.resend_lost_jobs(300, 3)$$, '42501', null,
                 '[#667] the sweep refuses a caller that is not the service');
reset role;
select set_config('request.jwt.claims', '', true);
select throws_ok($$select * from private.resend_lost_jobs(30, 3)$$, '22023', null,
                 '[#667] the sweep refuses a threshold under a minute');
select throws_ok($$select * from private.resend_lost_jobs(300, 0)$$, '22023', null,
                 '[#667] the sweep refuses zero re-sends');

-- A job queued just now with no message is left alone: it may still be committing elsewhere.
select is((select count(*) from pg_temp.sweep() s), 0::bigint,
          '[#667] a job queued for under the threshold is not touched');

-- Lost for over the threshold: re-sent with one message, counted, its clock restarted, audited.
select pg_temp.age('job1');
select is((select (s.status, s.resends)::text from pg_temp.sweep() s
           where s.job_id = (select id from t_ids where name = 'job1')), '(queued,1)',
          '[#667] a lost job is re-sent: still queued, re-send 1');
select is(pg_temp.msgs('job1'), 1::bigint, '[#667] ... with exactly one fresh message');
select is(((pg_temp.job('job1')).resends, (pg_temp.job('job1')).updated_at = now()), (1::smallint, true),
          '[#667] ... counted on the job, with its clock restarted');
select is((select count(*) from app.audit_events e where e.kind = 'job.resent'
           and e.object_id = (select id from t_ids where name = 'job1')::text), 1::bigint,
          '[#667] ... and audited job.resent');

-- Idempotent: a second pass finds the message and sends nothing more, even once the job is old again.
select is((select count(*) from pg_temp.sweep() s), 0::bigint,
          '[#667] a second pass right away does nothing');
select pg_temp.age('job1');
select is((select count(*) from pg_temp.sweep() s), 0::bigint,
          '[#667] a job whose message is present is never re-sent, however old');
select is(pg_temp.msgs('job1'), 1::bigint, '[#667] ... so it never holds two messages from the sweep');

-- A hidden message (read, or backing off after a failed attempt) counts as present.
select pgmq.set_vt('extract', (select q.msg_id from pgmq.q_extract q
                                where q.message ->> 'job_id' = (select id from t_ids where name = 'job1')::text), 900);
select is((select count(*) from pg_temp.sweep() s), 0::bigint,
          '[#667] a job whose message is hidden (retrying) is not re-sent');

-- Bounded: three re-sends, then the job fails visibly with job_lost and gets no fourth message.
select pgmq.purge_queue('extract'); select pg_temp.age('job1'); select pg_temp.sweep();
select pgmq.purge_queue('extract'); select pg_temp.age('job1'); select pg_temp.sweep();
select is((pg_temp.job('job1')).resends, 3::smallint, '[#667] the job has been re-sent three times');
select pgmq.purge_queue('extract'); select pg_temp.age('job1');
select is((select (s.status, s.resends)::text from pg_temp.sweep() s),
          '(failed,3)', '[#667] lost a fourth time, the job is failed instead');
select is(((pg_temp.job('job1')).status, (pg_temp.job('job1')).last_error),
          ('failed'::text, 'job_lost: queued with no queue message after 3 re-sends'::text),
          '[#667] ... with the reason code job_lost in last_error');
select is(pg_temp.msgs('job1'), 0::bigint, '[#667] ... and no further message');
select is((select count(*) from app.audit_events e where e.kind = 'job.lost'
           and e.object_id = (select id from t_ids where name = 'job1')::text), 1::bigint,
          '[#667] ... audited job.lost');
select is((select count(*) from pg_temp.sweep() s), 0::bigint,
          '[#667] a failed job is never swept again');

-- A person's retry is a new request: the job is queued with one message and its re-sends start again.
select pg_temp.as_alice();
set local role authenticated;
select app.retry_extraction((select id from t_ids where name = 'av1'));
reset role;
select set_config('request.jwt.claims', '', true);
select is(((pg_temp.job('job1')).status, (pg_temp.job('job1')).resends, pg_temp.msgs('job1')),
          ('queued'::text, 0::smallint, 1::bigint), '[#667] retrying a lost job queues it again with its re-sends reset');

-- The reaper's running -> queued requeue is not a new request: the count is kept.
update app.jobs set resends = 2 where id = (select id from t_ids where name = 'job1');
update app.jobs set status = 'running' where id = (select id from t_ids where name = 'job1');
update app.jobs set status = 'queued' where id = (select id from t_ids where name = 'job1');
select is((pg_temp.job('job1')).resends, 2::smallint, '[#667] a requeue from running keeps the re-send count');

-- Only queued jobs: a running or finished job with no message is never re-sent or failed by the sweep.
select pg_temp.as_alice();
set local role authenticated;
insert into t_ids values ('av2', pg_temp.register(repeat('2', 64)));
insert into t_ids values ('av3', pg_temp.register(repeat('3', 64)));
reset role;
select set_config('request.jwt.claims', '', true);
insert into t_ids select 'job2', j.id from app.jobs j, t_ids t where t.name = 'av2' and j.idempotency_key = 'extract:' || t.id::text;
insert into t_ids select 'job3', j.id from app.jobs j, t_ids t where t.name = 'av3' and j.idempotency_key = 'extract:' || t.id::text;
select pgmq.purge_queue('extract');
update app.jobs set status = 'running' where id = (select id from t_ids where name = 'job2');
update app.jobs set status = 'succeeded' where id = (select id from t_ids where name = 'job3');
update app.jobs set updated_at = now() - interval '1 hour', status = 'queued', resends = 0
where id = (select id from t_ids where name = 'job1');
select pg_temp.age('job2'); select pg_temp.age('job3');
select is((select array_agg(s.job_id) from pg_temp.sweep() s),
          array[(select id from t_ids where name = 'job1')], '[#667] the sweep touches queued jobs only');
select is(((pg_temp.job('job2')).status, (pg_temp.job('job3')).status, pg_temp.msgs('job2'), pg_temp.msgs('job3')),
          ('running'::text, 'succeeded'::text, 0::bigint, 0::bigint), '[#667] ... running and succeeded jobs are unchanged');

-- Bounded per pass: p_limit jobs, oldest first.
select pgmq.purge_queue('extract');
update app.jobs set status = 'queued', resends = 0, updated_at = now() - interval '2 hours'
where id = (select id from t_ids where name = 'job2');
update app.jobs set updated_at = now() - interval '1 hour', resends = 0 where id = (select id from t_ids where name = 'job1');
select is((select array_agg(s.job_id) from private.resend_lost_jobs(300, 3, 1) s),
          array[(select id from t_ids where name = 'job2')], '[#667] one pass sweeps at most p_limit jobs, oldest first');
select is((select array_agg(s.job_id) from private.resend_lost_jobs(300, 3, 1) s),
          array[(select id from t_ids where name = 'job1')], '[#667] ... and the next pass takes the rest');

-- A backlog of healthy queued jobs never hides a lost one: the "no message" test comes before the limit.
select pgmq.purge_queue('extract');
update app.jobs set status = 'queued', resends = 0, updated_at = now() - interval '3 hours'
where id = (select id from t_ids where name = 'job3');
select pgmq.send('extract', jsonb_build_object('job_id', (select id from t_ids where name = 'job3')));
update app.jobs set status = 'queued', resends = 0, updated_at = now() - interval '2 hours'
where id = (select id from t_ids where name = 'job2');
select pgmq.send('extract', jsonb_build_object('job_id', (select id from t_ids where name = 'job2')));
update app.jobs set status = 'queued', resends = 0, updated_at = now() - interval '10 minutes'
where id = (select id from t_ids where name = 'job1');
select is((select array_agg(s.job_id) from private.resend_lost_jobs(300, 3, 1) s),
          array[(select id from t_ids where name = 'job1')],
          '[#667] with limit 1 and two older healthy queued jobs, the newer lost job is still found');
select is((pg_temp.msgs('job2'), pg_temp.msgs('job3')), (1::bigint, 1::bigint),
          '[#667] ... and the healthy jobs keep their single message');

-- A job written without any message at all (no enqueue path) is found the same way.
insert into app.jobs (id, kind, workspace_id, idempotency_key, updated_at)
values ('60000000-0000-4000-8667-000000000001', 'extract', '20000000-0000-4000-8667-00000000000a', 'test:667:noqueue',
        now() - interval '1 hour');
select is((select count(*) from private.resend_lost_jobs(300, 3) s where s.job_id = '60000000-0000-4000-8667-000000000001'),
          1::bigint, '[#667] a job inserted without a message is found and re-sent');

-- Schema: the new column is readable like the rest of the job, and no client writes it.
select has_column('app', 'jobs', 'resends', '[#667] app.jobs.resends exists');
select col_default_is('app', 'jobs', 'resends', '0', '[#667] ... defaulting to 0, so older writers need no change');
select ok(not has_table_privilege('authenticated', 'app.jobs', 'update'), '[#667] authenticated still cannot update app.jobs');

select * from finish();
rollback;
