-- T-1154 (2/2), contract step: ref.term_entries.jurisdiction becomes not null and the pinned-entry unique key includes
-- the node, so an entry pinned to a ruleset for EU and one pinned to the same ruleset for CH-CH (or UK-NI) coexist.
-- Every reader and writer moved to the node in 20261221211904 (expand); nothing here writes a row.

-- The expand step's check already refuses null, so the column holds no null and this scan cannot fail.
alter table ref.term_entries alter column jurisdiction set not null;
alter table ref.term_entries drop constraint term_entries_jurisdiction_required;

-- Was unique (term_key, language, ruleset_version) (20261008000002): one pinned entry per ruleset whatever the node.
alter table ref.term_entries drop constraint term_entries_term_key_language_ruleset_version_key;
alter table ref.term_entries
  add constraint term_entries_key_language_ruleset_node_key unique (term_key, language, ruleset_version, jurisdiction);

comment on column ref.term_entries.jurisdiction is
  'T-1154: the node a person accepts this entry for, written at extraction (never inherited); its backing source_id is '
  'recorded separately and may be EUR-Lex. A panel reads its node and that node''s region only, never another tree.';
