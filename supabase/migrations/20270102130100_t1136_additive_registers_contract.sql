-- T-1136 (#601) · The register of feed additives by jurisdiction, contract step: (jurisdiction, id) becomes the key, so
-- the GB register can hold a number the EU register holds too. Every reader and writer moved in 20270102130000 (expand).
-- No row is written here. Until someone imports the GB register every row is EU, so a worker still on the previous
-- release reads the same rows; its importer would fail on the missing single-column key and write nothing.
-- That release must no longer be a rollback target when the GB register is first imported (docs/12): it looks a number up
-- in every register.

alter table app.formula_lines drop constraint formula_lines_additive_ref_fkey;
alter table ref.feed_additives drop constraint feed_additives_pkey;
alter table ref.feed_additives drop constraint feed_additives_jurisdiction_id_key;
alter table ref.feed_additives add constraint feed_additives_pkey primary key (jurisdiction, id);
-- The worker looks a formula line's number up in every register at once.
create index feed_additives_number on ref.feed_additives(id);

-- A line names a whole register row or none: both columns or neither.
alter table app.formula_lines add constraint formula_lines_additive_whole
  check ((additive_ref is null) = (additive_jurisdiction is null));
alter table app.formula_lines add constraint formula_lines_additive_fkey
  foreign key (additive_jurisdiction, additive_ref) references ref.feed_additives(jurisdiction, id);

-- An import names its jurisdiction; no later insert can silently become EU.
alter table ref.feed_additives alter column jurisdiction drop default;
