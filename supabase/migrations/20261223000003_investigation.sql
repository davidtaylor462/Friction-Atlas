alter table atlas.document_chunks add constraint document_chunks_project unique (id, project_id);

create table atlas.chunk_embeddings (
    chunk_id        uuid primary key,
    organization_id uuid not null,
    project_id      uuid not null,
    embedding       extensions.vector(384) not null,
    foreign key (chunk_id, organization_id)
        references atlas.document_chunks (id, organization_id) on delete cascade
);
create index on atlas.chunk_embeddings (project_id);

create table atlas.investigations (
    id                  uuid primary key default gen_random_uuid(),
    organization_id     uuid not null,
    project_id          uuid not null,
    pattern_id          uuid,  -- cleared when a later analysis replaces the pattern
    pattern_title       text not null,
    pattern_description text not null,
    experience_ids      uuid[] not null,
    status              text not null default 'queued'
        check (status in ('queued', 'running', 'completed', 'failed')),
    stage               text not null default '',
    error               text,
    outcome             text check (outcome in ('needs_review', 'rejected')),
    report              jsonb,
    warnings            jsonb not null default '[]',
    input_tokens        bigint not null default 0,
    output_tokens       bigint not null default 0,
    attempts            integer not null default 0,
    started_by          uuid not null,
    created_at          timestamptz not null default now(),
    updated_at          timestamptz not null default now(),
    foreign key (project_id, organization_id)
        references atlas.projects (id, organization_id) on delete cascade,
    foreign key (pattern_id, organization_id)
        references atlas.friction_patterns (id, organization_id) on delete set null (pattern_id),
    unique (id, organization_id)
);
create index on atlas.investigations (project_id, created_at desc);
create unique index on atlas.investigations (pattern_id) where status in ('queued', 'running');

-- Every citation, including those that did not check out.
create table atlas.evidence_records (
    id               uuid primary key default gen_random_uuid(),
    organization_id  uuid not null,
    investigation_id uuid not null,
    position         integer not null,
    item_key         text not null,
    stance           text not null check (stance in ('supports', 'contradicts')),
    experience_id    uuid,
    chunk_id         uuid,
    cited_id         text not null,
    quote            text not null,
    valid            boolean not null,
    problem          text not null,
    foreign key (investigation_id, organization_id)
        references atlas.investigations (id, organization_id) on delete cascade,
    foreign key (experience_id, organization_id)
        references atlas.experiences (id, organization_id) on delete set null (experience_id),
    foreign key (chunk_id, organization_id)
        references atlas.document_chunks (id, organization_id) on delete set null (chunk_id)
);
create index on atlas.evidence_records (investigation_id, position);

-- Deleting a source removes its words here too, and leaves a mark that the support is gone.
create function atlas.forget_quote() returns trigger language plpgsql as $$
begin
    if (old.experience_id is not null and new.experience_id is null)
        or (old.chunk_id is not null and new.chunk_id is null) then
        new.quote := '';
        new.valid := false;
        new.problem := 'The source was deleted.';
    end if;
    return new;
end $$;
create trigger forget_quote before update on atlas.evidence_records
    for each row execute function atlas.forget_quote();

alter table atlas.agent_runs
    alter column run_id drop not null,
    add column investigation_id uuid,
    add foreign key (investigation_id, organization_id)
        references atlas.investigations (id, organization_id) on delete cascade,
    add constraint agent_runs_one_job check (num_nonnulls(run_id, investigation_id) = 1);

do $$
declare t text;
begin
    foreach t in array array['chunk_embeddings', 'investigations', 'evidence_records'] loop
        execute format('alter table atlas.%I enable row level security', t);
        execute format('alter table atlas.%I force row level security', t);
        execute format(
            'create policy tenant on atlas.%I for all to atlas_app'
            ' using (organization_id = atlas.current_org_id())'
            ' with check (organization_id = atlas.current_org_id())', t);
    end loop;
end $$;

grant select, insert on atlas.chunk_embeddings to atlas_app;
grant select, insert, update on atlas.investigations to atlas_app;
grant select, insert, delete on atlas.evidence_records to atlas_app;
