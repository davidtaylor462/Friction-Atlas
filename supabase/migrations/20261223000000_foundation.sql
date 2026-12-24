-- Tables live in `atlas`, which Supabase's public Data API does not expose:
-- the browser reaches data only through the FastAPI backend.
create schema atlas;

-- The only role the application connects as. Login and password are set per environment.
create role atlas_app nologin nosuperuser nobypassrls nocreatedb nocreaterole;

create table atlas.organizations (
    id          uuid primary key default gen_random_uuid(),
    name        text not null check (btrim(name) <> ''),
    industry    text not null check (btrim(industry) <> ''),
    description text not null default '',
    created_at  timestamptz not null default now()
);

create table atlas.users (
    id              uuid primary key references auth.users (id) on delete cascade,
    organization_id uuid not null references atlas.organizations (id) on delete cascade,
    name            text not null check (btrim(name) <> ''),
    email           text not null,
    role            text not null check (role in ('admin', 'analyst', 'viewer')),
    created_at      timestamptz not null default now()
);
create index on atlas.users (organization_id);

create table atlas.projects (
    id               uuid primary key default gen_random_uuid(),
    organization_id  uuid not null references atlas.organizations (id) on delete cascade,
    name             text not null check (btrim(name) <> ''),
    description      text not null default '',
    industry         text not null default '',
    project_settings jsonb not null default '{}'::jsonb,
    status           text not null default 'active' check (status in ('active', 'archived')),
    created_at       timestamptz not null default now(),
    unique (id, organization_id)  -- target for composite foreign keys from child tables
);
create index on atlas.projects (organization_id, created_at desc);

create table atlas.audit_logs (
    id              uuid primary key default gen_random_uuid(),
    organization_id uuid not null references atlas.organizations (id) on delete cascade,
    user_id         uuid not null,
    action          text not null,
    resource_type   text not null,
    resource_id     uuid not null,
    created_at      timestamptz not null default now()
);
create index on atlas.audit_logs (organization_id, created_at desc);

-- Request context, set by the backend with set_config(..., true) in each transaction.
create function atlas.current_user_id() returns uuid language sql stable
    as $$ select nullif(current_setting('app.user_id', true), '')::uuid $$;
create function atlas.current_org_id() returns uuid language sql stable
    as $$ select nullif(current_setting('app.org_id', true), '')::uuid $$;

alter table atlas.organizations enable row level security;
alter table atlas.organizations force row level security;
alter table atlas.users enable row level security;
alter table atlas.users force row level security;
alter table atlas.projects enable row level security;
alter table atlas.projects force row level security;
alter table atlas.audit_logs enable row level security;
alter table atlas.audit_logs force row level security;

create policy org_select on atlas.organizations for select to atlas_app
    using (id = atlas.current_org_id());

-- A user can always read their own row: that is how the backend finds their organization.
create policy user_select on atlas.users for select to atlas_app
    using (organization_id = atlas.current_org_id() or id = atlas.current_user_id());

create policy project_all on atlas.projects for all to atlas_app
    using (organization_id = atlas.current_org_id())
    with check (organization_id = atlas.current_org_id());

create policy audit_select on atlas.audit_logs for select to atlas_app
    using (organization_id = atlas.current_org_id());
create policy audit_insert on atlas.audit_logs for insert to atlas_app
    with check (organization_id = atlas.current_org_id() and user_id = atlas.current_user_id());

-- Creating an organization happens before the caller has one, so RLS cannot express it.
-- Runs as the migration owner and acts only for the request's own user.
create function atlas.register_organization(
    email text, name text, org_name text, industry text
) returns uuid language plpgsql security definer set search_path = '' as $$
declare
    uid uuid := atlas.current_user_id();
    org uuid;
begin
    if uid is null then
        raise exception 'no user in request context' using errcode = 'insufficient_privilege';
    end if;
    insert into atlas.organizations (name, industry)
        values (btrim(org_name), btrim(register_organization.industry)) returning id into org;
    -- The primary key on users.id rejects a second registration and rolls back the organization.
    insert into atlas.users (id, organization_id, name, email, role)
        values (uid, org, btrim(register_organization.name), register_organization.email, 'admin');
    insert into atlas.audit_logs (organization_id, user_id, action, resource_type, resource_id)
        values (org, uid, 'organization.created', 'organization', org);
    return org;
end $$;

revoke all on function atlas.register_organization(text, text, text, text) from public;

grant usage on schema atlas to atlas_app;
grant select on atlas.organizations, atlas.users to atlas_app;
grant select, insert, update on atlas.projects to atlas_app;
grant select, insert on atlas.audit_logs to atlas_app;
grant execute on function atlas.register_organization(text, text, text, text) to atlas_app;
