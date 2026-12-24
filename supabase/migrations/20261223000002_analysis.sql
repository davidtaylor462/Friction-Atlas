create extension if not exists vector with schema extensions;
grant usage on schema extensions to atlas_app;

-- What the extraction agent said about one record. Kept, so a record is sent only once.
create table atlas.experience_analyses (
    experience_id   uuid primary key,
    organization_id uuid not null,
    project_id      uuid not null,
    summary         text not null,
    severity        integer not null check (severity between 1 and 5),
    journey_stage   text not null,
    is_friction     boolean not null,
    data            jsonb not null,
    embedding       extensions.vector(384) not null,
    model           text not null,
    prompt_version  text not null,
    created_at      timestamptz not null default now(),
    foreign key (experience_id, organization_id)
        references atlas.experiences (id, organization_id) on delete cascade
);
create index on atlas.experience_analyses (project_id);

create table atlas.analysis_runs (
    id              uuid primary key default gen_random_uuid(),
    organization_id uuid not null,
    project_id      uuid not null,
    status          text not null default 'queued'
        check (status in ('queued', 'running', 'completed', 'failed')),
    stage           text not null default '',
    processed       integer not null default 0,
    total           integer not null default 0,
    error           text,
    warnings        jsonb not null default '[]',
    skipped_count   integer not null default 0,
    pattern_count   integer not null default 0,
    input_tokens    bigint not null default 0,
    output_tokens   bigint not null default 0,
    attempts        integer not null default 0,
    started_by      uuid not null,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    foreign key (project_id, organization_id)
        references atlas.projects (id, organization_id) on delete cascade,
    unique (id, organization_id)
);
create index on atlas.analysis_runs (project_id, created_at desc);
create unique index on atlas.analysis_runs (project_id) where status in ('queued', 'running');

-- Every model call, successful or not.
create table atlas.agent_runs (
    id              uuid primary key default gen_random_uuid(),
    organization_id uuid not null,
    project_id      uuid not null,
    run_id          uuid not null,
    agent           text not null,
    model           text not null,
    status          text not null check (status in ('ok', 'failed')),
    input_ids       jsonb not null default '[]',
    output          jsonb,
    request_hash    text not null default '',  -- an identical request is not paid for twice
    error           text,
    input_tokens    integer not null default 0,
    output_tokens   integer not null default 0,
    created_at      timestamptz not null default clock_timestamp(),
    foreign key (run_id, organization_id)
        references atlas.analysis_runs (id, organization_id) on delete cascade
);
create index on atlas.agent_runs (run_id);
create index on atlas.agent_runs (project_id, request_hash) where status = 'ok';

create table atlas.friction_patterns (
    id                     uuid primary key default gen_random_uuid(),
    organization_id        uuid not null,
    project_id             uuid not null,
    title                  text not null,
    description            text not null,
    category               text not null,
    status                 text not null
        check (status in ('recurring', 'independence_unknown', 'emerging')),
    frequency              integer not null,
    independent_submitters integer not null,
    unknown_independence   integer not null,
    severity               real not null,
    scores                 jsonb not null,
    priority               real not null,
    high_priority          boolean not null,
    evidence_strength      text not null check (evidence_strength in ('low', 'moderate', 'high')),
    confidence             text not null check (confidence in ('low', 'moderate', 'high')),
    confidence_reasons     jsonb not null,
    services               jsonb not null,
    journey_stages         jsonb not null,
    created_at             timestamptz not null default now(),
    foreign key (project_id, organization_id)
        references atlas.projects (id, organization_id) on delete cascade,
    unique (id, organization_id)
);
create index on atlas.friction_patterns (project_id);

create table atlas.pattern_experiences (
    pattern_id      uuid not null,
    experience_id   uuid not null,
    organization_id uuid not null,
    similarity      real not null,
    kind            text not null check (kind in ('member', 'duplicate')),
    primary key (pattern_id, experience_id),
    foreign key (pattern_id, organization_id)
        references atlas.friction_patterns (id, organization_id) on delete cascade,
    foreign key (experience_id, organization_id)
        references atlas.experiences (id, organization_id) on delete cascade
);
create index on atlas.pattern_experiences (experience_id);

do $$
declare t text;
begin
    foreach t in array array['experience_analyses', 'analysis_runs', 'agent_runs',
                             'friction_patterns', 'pattern_experiences'] loop
        execute format('alter table atlas.%I enable row level security', t);
        execute format('alter table atlas.%I force row level security', t);
        execute format(
            'create policy tenant on atlas.%I for all to atlas_app'
            ' using (organization_id = atlas.current_org_id())'
            ' with check (organization_id = atlas.current_org_id())', t);
    end loop;
end $$;

grant select, insert, delete on atlas.experience_analyses, atlas.friction_patterns,
    atlas.pattern_experiences to atlas_app;
grant select, insert, update on atlas.analysis_runs to atlas_app;
grant select, insert on atlas.agent_runs to atlas_app;
