-- D-48: a rule is never held on the region UK, where Northern Ireland would inherit it. Synthetic rules only.
begin;
create extension if not exists pgtap with schema extensions;
set local search_path = extensions, public;
select plan(8);

select is_empty($$select rule_key from ref.rules where node_id = 'UK'$$, '[D-48] no stored rule is held on the region UK');
select throws_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                   values ('TEST.D48.ON_UK', 'mandatory_particular', 'mandatory_particulars', 'UK', 'Synthetic')$$,
                 'P0060', 'D-48: rules for the UK are held on UK-GB or UK-NI, never on the region UK',
                 '[D-48] no rule is held on the region UK');
select lives_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                  values ('TEST.D48.ON_GB', 'mandatory_particular', 'mandatory_particulars', 'UK-GB', 'Synthetic GB')$$,
                '[D-48] a rule is held on UK-GB');
select lives_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                  values ('TEST.D48.ON_NI', 'mandatory_particular', 'mandatory_particulars', 'UK-NI', 'Synthetic')$$,
                '[D-48] a rule is held on UK-NI');
select throws_ok($$update ref.rules set node_id = 'UK' where title = 'Synthetic GB'$$, 'P0060', null,
                 '[D-48] a rule is never moved onto the region UK');
select lives_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                  values ('TEST.D48.ON_EU', 'mandatory_particular', 'mandatory_particulars', 'EU', 'Synthetic')$$,
                '[D-48] EU core rules are still held on the region EU');
select throws_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                   values ('TEST.D48.ON_NO', 'mandatory_particular', 'mandatory_particulars', 'NO', 'Synthetic')$$,
                 'P0060', null, '[D-49] the region NO is still refused');
select throws_ok($$insert into ref.rules (rule_key, shape, domain, node_id, title)
                   values ('TEST.D48.ON_CH', 'mandatory_particular', 'mandatory_particulars', 'CH', 'Synthetic')$$,
                 'P0060', null, '[D-49] the region CH is still refused');

select * from finish();
rollback;
