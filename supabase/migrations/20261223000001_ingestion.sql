create function atlas.current_role_name() returns text language sql stable
    as $$ select coalesce(current_setting('app.role', true), '') $$;

create table atlas.data_sources (
    id                uuid primary key default gen_random_uuid(),
    organization_id   uuid not null,
    project_id        uuid not null,
    kind              text not null check (kind in ('experiences', 'document')),
    source_type       text not null check (source_type in ('csv', 'txt', 'pdf', 'docx', 'manual')),
    source_name       text not null,
    sha256            text,
    storage_path      text,
    text_column       text,
    permission_status text not null default 'attested' check (permission_status = 'attested'),
    attested_by       uuid not null,
    processing_status text not null default 'queued'
        check (processing_status in ('queued', 'processing', 'ready', 'failed')),
    error             text,
    attempts          integer not null default 0,
    processed         integer not null default 0,
    total             integer not null default 0,
    skipped_count     integer not null default 0,
    ignored_columns   jsonb not null default '[]',
    warnings          jsonb not null default '[]',
    redactions        jsonb not null default '{}',
    created_at        timestamptz not null default now(),
    updated_at        timestamptz not null default now(),
    foreign key (project_id, organization_id)
        references atlas.projects (id, organization_id) on delete cascade,
    unique (id, project_id, organization_id)
);
create index on atlas.data_sources (project_id, created_at desc);
-- The same file cannot be added to a project twice.
create unique index on atlas.data_sources (project_id, sha256) where sha256 is not null;

create table atlas.experiences (
    id                 uuid primary key default gen_random_uuid(),
    organization_id    uuid not null,
    project_id         uuid not null,
    data_source_id     uuid not null,
    position           integer not null,
    sanitized_text     text not null,
    affected_service   text,
    source_reference   text not null,  -- row, line or page in the source
    external_reference text,
    submitter_key      text,           -- keyed hash; null means independence is unknown
    occurred_on        date,
    created_at         timestamptz not null default now(),
    foreign key (data_source_id, project_id, organization_id)
        references atlas.data_sources (id, project_id, organization_id) on delete cascade,
    unique (data_source_id, position),
    unique (id, organization_id)
);
create index on atlas.experiences (project_id);

create table atlas.experience_originals (
    experience_id   uuid primary key,
    organization_id uuid not null,
    text            text not null,
    foreign key (experience_id, organization_id)
        references atlas.experiences (id, organization_id) on delete cascade
);

create table atlas.document_chunks (
    id              uuid primary key default gen_random_uuid(),
    organization_id uuid not null,
    project_id      uuid not null,
    data_source_id  uuid not null,
    position        integer not null,
    sanitized_text  text not null,
    location        text not null,
    created_at      timestamptz not null default now(),
    foreign key (data_source_id, project_id, organization_id)
        references atlas.data_sources (id, project_id, organization_id) on delete cascade,
    unique (data_source_id, position),
    unique (id, organization_id)
);

create table atlas.chunk_originals (
    chunk_id        uuid primary key,
    organization_id uuid not null,
    text            text not null,
    foreign key (chunk_id, organization_id)
        references atlas.document_chunks (id, organization_id) on delete cascade
);

do $$
declare t text;
begin
    foreach t in array array['data_sources', 'experiences', 'experience_originals',
                             'document_chunks', 'chunk_originals'] loop
        execute format('alter table atlas.%I enable row level security', t);
        execute format('alter table atlas.%I force row level security', t);
    end loop;
    foreach t in array array['data_sources', 'experiences', 'document_chunks'] loop
        execute format(
            'create policy tenant on atlas.%I for all to atlas_app'
            ' using (organization_id = atlas.current_org_id())'
            ' with check (organization_id = atlas.current_org_id())', t);
    end loop;
    -- Unredacted text: anyone in the organization may add it, only admins may read it.
    foreach t in array array['experience_originals', 'chunk_originals'] loop
        execute format(
            'create policy admin_read on atlas.%I for select to atlas_app using'
            ' (organization_id = atlas.current_org_id() and atlas.current_role_name() = ''admin'')', t);
        execute format(
            'create policy tenant_insert on atlas.%I for insert to atlas_app'
            ' with check (organization_id = atlas.current_org_id())', t);
    end loop;
end $$;

grant select, insert, update on atlas.data_sources to atlas_app;
grant select, insert, delete on atlas.experiences, atlas.document_chunks to atlas_app;
grant select, insert on atlas.experience_originals, atlas.chunk_originals to atlas_app;
