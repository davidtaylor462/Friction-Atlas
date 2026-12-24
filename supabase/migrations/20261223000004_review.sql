alter table atlas.investigations
    add column review_status text check (review_status in ('in_review', 'approved', 'rejected')),
    -- Every record either agent was shown: its notes can repeat words from any of them.
    add column read_ids uuid[] not null default '{}';

-- Every decision a person made. Nothing is overwritten; the latest one per item counts.
create table atlas.reviews (
    id               bigint generated always as identity primary key,
    organization_id  uuid not null,
    investigation_id uuid not null,
    item_key         text,  -- null: the decision on the investigation as a whole
    decision         text not null check (decision in ('approve', 'edit', 'reject')),
    statement        text,
    note             text not null default '',
    user_id          uuid not null,
    created_at       timestamptz not null default now(),
    foreign key (investigation_id, organization_id)
        references atlas.investigations (id, organization_id) on delete cascade
);
create index on atlas.reviews (investigation_id, id);

-- What was approved: statements and decisions, never quotes, so deletion needs no rewrite here.
create table atlas.reports (
    organization_id   uuid not null,
    investigation_id  uuid not null,
    version           integer not null,
    content           jsonb not null,
    approved_by       uuid not null,
    created_at        timestamptz not null default now(),
    primary key (investigation_id, version),
    foreign key (investigation_id, organization_id)
        references atlas.investigations (id, organization_id) on delete cascade
);

do $$
declare t text;
begin
    foreach t in array array['reviews', 'reports'] loop
        execute format('alter table atlas.%I enable row level security', t);
        execute format('alter table atlas.%I force row level security', t);
        execute format(
            'create policy tenant on atlas.%I for all to atlas_app'
            ' using (organization_id = atlas.current_org_id())'
            ' with check (organization_id = atlas.current_org_id())', t);
    end loop;
end $$;

grant select, insert on atlas.reviews, atlas.reports to atlas_app;
