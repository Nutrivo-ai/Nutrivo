-- T-1128 · Official source kinds beyond EUR-Lex (K06, D-50; #532). A stored national official text (kind
-- national_gazette, with its publisher, notice and licence) backs an accepted rule, term or detector as a stored
-- eurlex text does; an unstored or secondary source never does; a term only from a source in its own language; a
-- national text never backs a rule held in the EU region. Tested per kind, per path (accept_candidate with superseded
-- candidates, claim judgement params and rule-term links; decide_term with term evidence; the D-46 detector guard and
-- decide_detector) and per refusal. K06.fail.3 is tested here for its database part only (a fetch that stored nothing
-- backs nothing); its retries and Sentry reports belong to the fetchers (T-1129, T-1135, T-1143).
-- Everything here is synthetic (TEST.T1128.* rules, test_t1128_* keys, synthetic acts, publishers and notices): no
-- regulatory content, and no real publisher's notice text.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(49);
set local client_min_messages = warning;

-- ─── Staff (Sam) ────────────────────────────────────────────────────────────────────────────────
insert into auth.users (id, email) values ('00000000-0000-4000-8128-0000000000a1','sam@staff.test');
insert into app.people (id, user_id, display_name, email) values
  ('10000000-0000-4000-8128-0000000000a1','00000000-0000-4000-8128-0000000000a1','sam','sam@staff.test');

-- ─── Sources: one per kind, stored and not ──────────────────────────────────────────────────────
-- a1 eurlex (sv) · b1 national en (ogl) · b2 national nb (nlod_2_0) · b3 national de (publv)
-- b4 national, fetch never stored (no sha256, no path) · b5 national, hashed but never stored (no path)
-- c1 guidance · c2 authority_page · c3 register · c4 other (all stored, all secondary)
insert into ref.sources (id, kind, celex, title, url, language, licence, sha256, storage_path, publisher, notice) values
  ('60000000-0000-4000-8128-0000000000a1','eurlex','TEST-T1128','Synthetic EU act (Swedish)',
   'https://example.test/t1128/eu/sv','sv','eu_reuse','aa','eurlex/TEST-T1128/sv/aa.xhtml',null,null),
  ('60000000-0000-4000-8128-0000000000b1','national_gazette',null,'Synthetic national act (English)',
   'https://example.test/t1128/uk','en','ogl','b1','national/TEST-T1128/en/b1.xml','Synthetic publisher UK',
   'Synthetic attribution statement (UK).'),
  ('60000000-0000-4000-8128-0000000000b2','national_gazette',null,'Synthetic national act (Norwegian)',
   'https://example.test/t1128/no','nb','nlod_2_0','b2','national/TEST-T1128/nb/b2.xml','Synthetic publisher NO',
   'Synthetic attribution statement (NO).'),
  ('60000000-0000-4000-8128-0000000000b3','national_gazette',null,'Synthetic national act (German)',
   'https://example.test/t1128/ch/de','de','publv','b3','national/TEST-T1128/de/b3.xml','Synthetic publisher CH',
   'Synthetic notice (CH).'),
  ('60000000-0000-4000-8128-0000000000b4','national_gazette',null,'Synthetic national act, not stored',
   'https://example.test/t1128/uk/failed','en','ogl',null,null,'Synthetic publisher UK',
   'Synthetic attribution statement (UK).'),
  ('60000000-0000-4000-8128-0000000000b5','national_gazette',null,'Synthetic national act, hashed only',
   'https://example.test/t1128/uk/hashed','en','ogl','b5',null,'Synthetic publisher UK',
   'Synthetic attribution statement (UK).'),
  ('60000000-0000-4000-8128-0000000000c1','guidance',null,'Synthetic guidance','https://example.test/t1128/g','en',
   'unknown','c1','other/TEST-T1128/c1.html',null,null),
  ('60000000-0000-4000-8128-0000000000c2','authority_page',null,'Synthetic authority page',
   'https://example.test/t1128/a','en','unknown','c2','other/TEST-T1128/c2.html',null,null),
  ('60000000-0000-4000-8128-0000000000c3','register',null,'Synthetic register','https://example.test/t1128/r','en',
   'eu_reuse','c3','register/TEST-T1128/c3.json',null,null),
  ('60000000-0000-4000-8128-0000000000c4','other',null,'Synthetic other','https://example.test/t1128/o','en',
   'unknown','c4','other/TEST-T1128/c4.html',null,null);

-- ─── K06.must.4: publisher, notice and licence ──────────────────────────────────────────────────
select results_eq(
  $$select publisher, notice, licence from ref.sources where id in ('60000000-0000-4000-8128-0000000000b1',
      '60000000-0000-4000-8128-0000000000b2','60000000-0000-4000-8128-0000000000b3') order by id$$,
  $$values ('Synthetic publisher UK'::text, 'Synthetic attribution statement (UK).'::text, 'ogl'::text),
           ('Synthetic publisher NO', 'Synthetic attribution statement (NO).', 'nlod_2_0'),
           ('Synthetic publisher CH', 'Synthetic notice (CH).', 'publv')$$,
  '[K06.must.4] each stored national text keeps its publisher, its notice and its licence (OGL v3, NLOD 2.0, PublV)');
select throws_ok($$insert into ref.sources (kind, title, url, language, licence, sha256, storage_path, notice)
                   values ('national_gazette','Synthetic','https://example.test/x','en','ogl','x','national/x','N.')$$,
                 '23514', null, '[K06.must.4] a national text without its publisher is refused');
select throws_ok($$insert into ref.sources (kind, title, url, language, licence, sha256, storage_path, publisher)
                   values ('national_gazette','Synthetic','https://example.test/x','en','ogl','x','national/x','P')$$,
                 '23514', null, '[K06.must.4] a national text without its notice is refused');
select throws_ok($$insert into ref.sources (kind, title, url, language, licence, sha256, storage_path, publisher, notice)
                   values ('national_gazette','Synthetic','https://example.test/x','en','eu_reuse','x','national/x',
                           'P','N.')$$,
                 '23514', null, '[K06.must.4] a national text is under OGL v3, NLOD 2.0 or PublV, never another licence');
select throws_ok($$insert into ref.sources (kind, title, url, language, licence)
                   values ('other','Synthetic','https://example.test/x','en','synthetic_licence')$$,
                 '23514', null, '[T-1128] the licence stays a closed set');
select is((select count(*)::int from ref.sources where id = '60000000-0000-4000-8128-0000000000a1'
           and publisher is null and notice is null), 1,
          '[T-1128] expand only: an eurlex row needs neither publisher nor notice, as before');

-- ─── The helper, per kind ───────────────────────────────────────────────────────────────────────
select ok(not has_function_privilege('authenticated', 'private.stored_official_source(uuid,text)', 'execute')
          and not has_function_privilege('anon', 'private.stored_official_source(uuid,text)', 'execute'),
          '[T-1128] the source helper is never granted to clients');
select results_eq(
  $$select private.stored_official_source(id) from ref.sources where id::text like '60000000-0000-4000-8128-%' order by id$$,
  $$values (true), (true), (true), (true), (false), (false), (false), (false), (false), (false)$$,
  '[K06.must.1] [K06.fail.1] official per kind: eurlex and stored national_gazette; unstored and secondary sources never');
select results_eq(
  $$select private.stored_official_source('60000000-0000-4000-8128-0000000000b2', l) from unnest(array['nb','sv']) l$$,
  $$values (true), (false)$$,
  '[K06.must.2] a national text is official only in the language it is stored in');

-- ─── Candidates ─────────────────────────────────────────────────────────────────────────────────
create function pg_temp.val(p_params jsonb, p_supersedes text default null) returns jsonb language sql as $$
  select jsonb_build_object('extraction', jsonb_build_object('found', true, 'params', p_params,
                              'article_ref', 'Synthetic Act s. 1', 'excerpt', 'Synthetic excerpt.'),
                            'verified', true, 'prompt_version', 'test.v1')
         || case when p_supersedes is null then '{}'::jsonb else jsonb_build_object('supersedes', p_supersedes) end
$$;
create function pg_temp.cand(p_id text, p_source text, p_key text, p_params jsonb default '{"particular":"synthetic","conditions":[]}',
                             p_supersedes text default null, p_at timestamptz default now()) returns void
language sql as $$
  insert into ref.rule_candidates (id, source_id, article, proposed_rule_key, first_value, second_value, agree,
                                   decision, created_at)
  values (('70000000-0000-4000-8128-' || p_id)::uuid, ('60000000-0000-4000-8128-' || p_source)::uuid, 's. 1', p_key,
          pg_temp.val(p_params, p_supersedes), pg_temp.val(p_params), true, 'needs_review', p_at)
$$;
select pg_temp.cand('0000000000a1', '0000000000a1', 'TEST.T1128.EU_HELD');
select pg_temp.cand('0000000000b1', '0000000000b1', 'TEST.T1128.MAIN');
select pg_temp.cand('0000000000b2', '0000000000b2', 'TEST.T1128.NO_MAIN');
select pg_temp.cand('0000000000b3', '0000000000b3', 'TEST.T1128.CH_MAIN');
select pg_temp.cand('0000000000b4', '0000000000b4', 'TEST.T1128.UNSTORED');
select pg_temp.cand('0000000000b5', '0000000000b5', 'TEST.T1128.HASHED');
select pg_temp.cand('0000000000c1', '0000000000c1', 'TEST.T1128.GUIDANCE');
select pg_temp.cand('0000000000c2', '0000000000c2', 'TEST.T1128.AUTHORITY');
select pg_temp.cand('0000000000c3', '0000000000c3', 'TEST.T1128.REGISTER');
select pg_temp.cand('0000000000c4', '0000000000c4', 'TEST.T1128.OTHER');
select pg_temp.cand('0000000000d1', '0000000000b1', 'TEST.T1128.EU_HELD');         -- would inherit the EU rule
select pg_temp.cand('0000000000d2', '0000000000b1', 'TEST.T1128.NEW_ON_EU');
select pg_temp.cand('0000000000e1', '0000000000b1', 'TEST.T1128.SUPER', '{"particular":"synthetic","conditions":[]}', null,
                    now() - interval '1 day');
select pg_temp.cand('0000000000e2', '0000000000b1', 'TEST.T1128.SUPER', '{"particular":"synthetic","conditions":[]}',
                    '70000000-0000-4000-8128-0000000000e1');
select pg_temp.cand('0000000000f1', '0000000000b1', 'TEST.T1128.CLAIM',
                    '{"question":"Synthetic question?","criteria":["synthetic criterion"]}');
select pg_temp.cand('0000000000f2', '0000000000b1', 'TEST.T1128.LINKED');

create function pg_temp.accept(p_id text, p_node text default 'UK-GB', p_links jsonb default null,
                               p_shape text default 'mandatory_particular', p_judgement jsonb default null)
returns jsonb language sql as $$
  select app.accept_candidate(('70000000-0000-4000-8128-' || p_id)::uuid, 'first', 'Synthetic', p_shape,
                              case p_shape when 'claim_judgement' then 'claims_wording' else 'mandatory_particulars' end,
                              p_node, '{"all": []}', 'new_obligation', null, null, p_links, p_judgement)
$$;

-- ─── Terms (with located evidence unless said) and detectors ────────────────────────────────────
create function pg_temp.term(p_id text, p_key text, p_lang text, p_term text, p_source text, p_evidence boolean default true,
                              p_node text default 'EU')
returns void language plpgsql as $$
begin
  insert into ref.term_entries (id, term_key, language, term, kind, article_ref, source_id, jurisdiction)
  values (('80000000-0000-4000-8128-' || p_id)::uuid, p_key, p_lang, p_term, 'heading', 'Synthetic Act s. 2',
          ('60000000-0000-4000-8128-' || p_source)::uuid, p_node);
  if p_evidence then
    insert into ref.term_evidence (term_entry_id, source_id, unit_label, passage, located_by)
    values (('80000000-0000-4000-8128-' || p_id)::uuid, ('60000000-0000-4000-8128-' || p_source)::uuid, 's. 2',
            'A synthetic passage printing ' || p_term || '.', 'extraction');
  end if;
end $$;
-- T-1154: the term is keyed to the node it is accepted for (UK-GB here), its source recorded separately.
select pg_temp.term('0000000000b1', 'test_t1128_term', 'en', 'synthetic heading', '0000000000b1', true, 'UK-GB');
select pg_temp.term('0000000000b2', 'test_t1128_term', 'nb', 'syntetisk overskrift', '0000000000b2');
select pg_temp.term('0000000000b3', 'test_t1128_term', 'de', 'synthetische Überschrift', '0000000000b3');
select pg_temp.term('0000000000a1', 'test_t1128_term', 'sv', 'syntetisk rubrik', '0000000000a1');
select pg_temp.term('0000000000d1', 'test_t1128_lang', 'sv', 'syntetisk overskrift', '0000000000b2');  -- sv from an nb text
select pg_temp.term('0000000000d2', 'test_t1128_from_eu', 'nb', 'syntetisk rubrik', '0000000000a1');   -- nb from the EU sv text
select pg_temp.term('0000000000d3', 'test_t1128_from_en', 'nb', 'synthetic heading', '0000000000b1');  -- nb from an en text
select pg_temp.term('0000000000b4', 'test_t1128_unstored', 'en', 'unstored heading', '0000000000b4');
select pg_temp.term('0000000000b5', 'test_t1128_hashed', 'en', 'hashed heading', '0000000000b5');
select pg_temp.term('0000000000c1', 'test_t1128_guidance', 'en', 'guidance heading', '0000000000c1');
select pg_temp.term('0000000000c2', 'test_t1128_authority', 'en', 'authority heading', '0000000000c2');
select pg_temp.term('0000000000e1', 'test_t1128_no_evidence', 'en', 'unlocated heading', '0000000000b1', false);

create function pg_temp.det(p_source text, p_lang text, p_key text default 'test_t1128_det', p_node text default 'EU')
returns void
language sql as $$
  insert into ref.particular_detectors (detector_key, kind, params, language, source_id, article_ref, excerpt,
                                        extraction_a, extraction_b, jurisdiction)
  values (p_key, 'presence_of_code', '{"prefixes":["SYN"]}', p_lang, ('60000000-0000-4000-8128-' || p_source)::uuid,
          'Synthetic Act s. 3', 'Synthetic excerpt.',
          '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}',
          '{"kind":"presence_of_code","params":{"prefixes":["SYN"]}}', p_node)
$$;

-- ─── D-46 detectors: written from a stored official text only ───────────────────────────────────
select lives_ok($$select pg_temp.det('0000000000b1', 'en', 'test_t1128_det', 'UK-GB')$$,
                '[K06.must.1] [T-1128] a detector candidate is written from a stored national text (OGL v3)');
select lives_ok($$select pg_temp.det('0000000000b3', 'de', 'test_t1128_det_ch')$$,
                '[T-1128] a detector candidate is written from a stored national text (PublV)');
select lives_ok($$select pg_temp.det('0000000000a1', 'sv', 'test_t1128_det_eu')$$,
                '[T-1128] a detector candidate is still written from a stored eurlex text');
select throws_ok($$select pg_temp.det('0000000000c1', 'en', 'test_t1128_det_guid')$$, '22023',
                 'D-46: a detector comes only from a stored official text',
                 '[K06.fail.1] a detector from a secondary source (guidance) is refused');
select throws_ok($$select pg_temp.det('0000000000c3', null, 'test_t1128_det_reg')$$, '22023',
                 'D-46: a detector comes only from a stored official text',
                 '[K06.fail.1] a detector from a secondary source (register) is refused, even language-neutral');
select throws_ok($$select pg_temp.det('0000000000b4', 'en', 'test_t1128_det_unst')$$, '22023',
                 'D-46: a detector comes only from a stored official text',
                 '[K06.fail.1] [K06.fail.3] (database part) a detector from a national text whose fetch stored nothing is refused');
select throws_ok($$select pg_temp.det('0000000000b2', 'de', 'test_t1128_det_lang')$$, '22023',
                 'BE-11: a de detector comes only from the stored official de text',
                 '[K06.fail.2] a de detector from the nb national text is refused');

-- ─── Staff at aal2 ──────────────────────────────────────────────────────────────────────────────
select set_config('request.jwt.claims',
  '{"sub":"00000000-0000-4000-8128-0000000000a1","role":"authenticated","aal":"aal2","app_metadata":{"nutrivo_staff":true}}', true);
set local role authenticated;

-- decide_term (term evidence path)
select lives_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000b1', 'accept', 'UK-GB')$$,
                '[K06.main] [K06.must.1] an en term with located evidence is accepted from the stored national en text');
select lives_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000b2', 'accept', 'EU')$$,
                '[K06.must.2] an nb term is accepted from the stored national nb text, in its own language (NLOD 2.0)');
select lives_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000b3', 'accept', 'EU')$$,
                '[K06.must.2] a de term is accepted from the stored national de text, in its own language (PublV)');
select lives_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000a1', 'accept', 'EU')$$,
                '[T-1128] an sv term is still accepted from the stored eurlex sv text');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000d1', 'accept', 'EU')$$, '22023',
                 'BE-11: a sv term is accepted only from the stored official sv text',
                 '[K06.fail.2] a term in a language its national source is not in is refused');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000d2', 'accept', 'EU')$$, '22023',
                 'BE-11: a nb term is accepted only from the stored official nb text',
                 '[K06.must.2] [K06.fail.2] an nb term is never accepted from the EU text in another language');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000d3', 'accept', 'EU')$$, '22023',
                 'BE-11: a nb term is accepted only from the stored official nb text',
                 '[K06.must.2] an nb term is never accepted from another national language version');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000b4', 'accept', 'EU')$$, '22023',
                 'BE-11: a en term is accepted only from the stored official en text',
                 '[K06.fail.1] [K06.fail.3] (database part) a term from a national text whose fetch stored nothing is refused');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000b5', 'accept', 'EU')$$, '22023',
                 'BE-11: a en term is accepted only from the stored official en text',
                 '[K06.fail.1] a term from a national text with no stored file is refused');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000c1', 'accept', 'EU')$$, '22023',
                 'BE-11: a en term is accepted only from the stored official en text',
                 '[K06.fail.1] a term from a secondary source (guidance) is refused');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000c2', 'accept', 'EU')$$, '22023',
                 'BE-11: a en term is accepted only from the stored official en text',
                 '[K06.fail.1] a term from a secondary source (authority page) is refused');
select throws_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000e1', 'accept', 'EU')$$, 'P0058', null,
                 '[T-1128] a national term without located evidence is refused (P0058), as an eurlex one is');
select lives_ok($$select app.decide_term('80000000-0000-4000-8128-0000000000c1', 'reject', 'EU')$$,
                '[T-1128] a term from a secondary source can still be rejected');

-- decide_detector
select lives_ok($$select app.decide_detector((select id from ref.particular_detectors where detector_key = 'test_t1128_det'),
                                             'accept', 'UK-GB')$$,
                '[K06.must.1] [T-1128] a detector from a stored national text is accepted');

-- accept_candidate: per kind
select is(pg_temp.accept('0000000000a1', 'EU') ->> 'rule_key', 'TEST.T1128.EU_HELD',
          '[T-1128] an eurlex candidate is still accepted');
select is(pg_temp.accept('0000000000b1') ->> 'rule_key', 'TEST.T1128.MAIN',
          '[K06.main] a candidate from a stored national text (OGL v3) is accepted for its national node');
select is((select source_id::text || '|' || source_excerpt from ref.rule_versions
           where rule_key = 'TEST.T1128.MAIN' and status = 'accepted'),
          '60000000-0000-4000-8128-0000000000b1|Synthetic excerpt.',
          '[K06.main] [K06.must.1] the accepted version cites the stored national text and its excerpt');
select is(pg_temp.accept('0000000000b2') ->> 'version', '1',
          '[K06.must.1] a candidate from a stored national text (NLOD 2.0) is accepted');
select is(pg_temp.accept('0000000000b3') ->> 'version', '1',
          '[K06.must.1] a candidate from a stored national text (PublV) is accepted');

-- accept_candidate: refusals per kind
select throws_ok($$select pg_temp.accept('0000000000b4')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] [K06.fail.3] (database part) a candidate from a national text whose fetch stored nothing is refused');
select throws_ok($$select pg_temp.accept('0000000000b5')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] a candidate from a national text with no stored file is refused');
select throws_ok($$select pg_temp.accept('0000000000c1')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] a candidate from a secondary source (guidance) is refused');
select throws_ok($$select pg_temp.accept('0000000000c2')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] a candidate from a secondary source (authority page) is refused');
select throws_ok($$select pg_temp.accept('0000000000c3')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] a candidate from a secondary source (register) is refused');
select throws_ok($$select pg_temp.accept('0000000000c4')$$, '22023',
                 'the candidate''s source is not a stored official text',
                 '[K06.fail.1] a candidate from a secondary source (other) is refused');

-- accept_candidate: K06.must.3
select throws_ok($$select pg_temp.accept('0000000000d1', null)$$, '22023',
                 'K06: a national text never backs the EU rule TEST.T1128.EU_HELD; accept it from the stored EUR-Lex text (K02)',
                 '[K06.must.3] a national candidate never adds a version to a rule held on the EU node');
select throws_ok($$select pg_temp.accept('0000000000d2', 'EU')$$, '22023',
                 'K06: a national text never backs the EU rule TEST.T1128.NEW_ON_EU; accept it from the stored EUR-Lex text (K02)',
                 '[K06.must.3] a national candidate never founds a rule on the EU core node');
select is((select count(*)::int from ref.rules where rule_key = 'TEST.T1128.NEW_ON_EU')
          + (select count(*)::int from ref.rule_versions where rule_key = 'TEST.T1128.EU_HELD'), 1,
          '[K06.must.3] a refused national candidate leaves no rule behind and the EU rule keeps its one version');

-- accept_candidate: superseded candidates (20261206175514)
select throws_ok($$select pg_temp.accept('0000000000e1')$$, 'P0052', null,
                 '[T-1128] a superseded candidate from a national text is refused (P0052), as an eurlex one is');
select is(pg_temp.accept('0000000000e2') ->> 'rule_key', 'TEST.T1128.SUPER',
          '[T-1128] the newest candidate from a national text is accepted');

-- accept_candidate: claim judgement params (20261207220400)
select is(pg_temp.accept('0000000000f1', 'UK-GB', null, 'claim_judgement',
                         '{"min_confidence":0.8,"examples":[{"lang":"en","text":"Synthetic claim","label":"permitted"}]}')
          ->> 'rule_key', 'TEST.T1128.CLAIM',
          '[T-1128] a claim_judgement candidate from a national text is accepted with the person''s judgement params');

-- accept_candidate: rule-term links (20261107163305) and detector links (20261215091753)
select is(pg_temp.accept('0000000000f2', 'UK-GB',
                         '{"detect":{"term_keys":["test_t1128_term"],"detector_keys":["test_t1128_det"]}}') ->> 'rule_key',
          'TEST.T1128.LINKED',
          '[T-1128] a national candidate links the term and detector accepted from national texts');
select is((select params -> 'detect' from ref.rule_versions where rule_key = 'TEST.T1128.LINKED'),
          '{"term_keys":["test_t1128_term"],"detector_keys":["test_t1128_det"]}'::jsonb,
          '[T-1128] the accepted national version holds the person''s links');

select * from finish();
rollback;
