-- Deletion and retention.
alter table atlas.organizations add column retention_days integer check (retention_days > 0);

grant update on atlas.friction_patterns to atlas_app;
grant delete on atlas.data_sources, atlas.projects, atlas.investigations to atlas_app;
grant update on atlas.agent_runs to atlas_app;
grant update (name, industry, retention_days) on atlas.organizations to atlas_app;
create policy org_update on atlas.organizations for update to atlas_app
    using (id = atlas.current_org_id()) with check (id = atlas.current_org_id());

-- The hourly retention task has no user and no organization, so it cannot see any rows. This
-- returns only identifiers; the deletion itself then runs inside each organization's context.
create function atlas.expired_sources()
returns table (organization_id uuid, source_id uuid, admin_id uuid)
language sql security definer set search_path = '' as $$
    select s.organization_id, s.id,
        (select u.id from atlas.users u
          where u.organization_id = o.id and u.role = 'admin' order by u.created_at limit 1)
      from atlas.data_sources s join atlas.organizations o on o.id = s.organization_id
     where s.created_at < now() - make_interval(days => o.retention_days)
$$;
revoke all on function atlas.expired_sources() from public;
grant execute on function atlas.expired_sources() to atlas_app;

-- Members and invitations. Only an admin changes them, here as well as in the API.
create table atlas.invitations (
    id              uuid primary key default gen_random_uuid(),
    organization_id uuid not null references atlas.organizations (id) on delete cascade,
    email           text not null check (email = lower(email)),
    role            text not null check (role in ('admin', 'analyst', 'viewer')),
    invited_by      uuid not null,
    created_at      timestamptz not null default now(),
    unique (organization_id, email)
);
create index on atlas.invitations (email);
alter table atlas.invitations enable row level security;
alter table atlas.invitations force row level security;
create policy tenant_admin on atlas.invitations for all to atlas_app
    using (organization_id = atlas.current_org_id() and atlas.current_role_name() = 'admin')
    with check (organization_id = atlas.current_org_id() and atlas.current_role_name() = 'admin');
grant select, insert, delete on atlas.invitations to atlas_app;

create policy user_update on atlas.users for update to atlas_app
    using (organization_id = atlas.current_org_id() and atlas.current_role_name() = 'admin')
    with check (organization_id = atlas.current_org_id());
create policy user_delete on atlas.users for delete to atlas_app
    using (organization_id = atlas.current_org_id() and atlas.current_role_name() = 'admin');
grant update (role), delete on atlas.users to atlas_app;

-- The invited person has no organization yet, so row-level security cannot express these.
-- The email is the one in their verified token, passed by the API.
create function atlas.my_invitations(email text)
returns table (id uuid, organization_name text, role text)
language sql security definer set search_path = '' as $$
    select i.id, o.name, i.role from atlas.invitations i
      join atlas.organizations o on o.id = i.organization_id
     where i.email = lower(my_invitations.email) order by i.created_at
$$;

create function atlas.accept_invitation(invitation uuid, email text, name text)
returns uuid language plpgsql security definer set search_path = '' as $$
declare
    uid uuid := atlas.current_user_id();
    found atlas.invitations;
begin
    select * into found from atlas.invitations i
     where i.id = invitation and i.email = lower(accept_invitation.email) for update;
    if uid is null or found.id is null then
        return null;
    end if;
    -- The primary key on users.id refuses someone who already belongs to an organization.
    insert into atlas.users (id, organization_id, name, email, role)
        values (uid, found.organization_id, btrim(accept_invitation.name),
                accept_invitation.email, found.role);
    delete from atlas.invitations i where i.id = found.id;
    insert into atlas.audit_logs (organization_id, user_id, action, resource_type, resource_id)
        values (found.organization_id, uid, 'member.joined', 'user', uid);
    return found.organization_id;
end $$;

revoke all on function atlas.my_invitations(text), atlas.accept_invitation(uuid, text, text)
    from public;
grant execute on function atlas.my_invitations(text), atlas.accept_invitation(uuid, text, text)
    to atlas_app;

-- Proposed interventions for approved investigations, and the job that writes them.
alter table atlas.investigations
    add column opportunity_status text
        check (opportunity_status in ('queued', 'running', 'completed', 'failed')),
    add column opportunity_error text,
    add column opportunity_attempts integer not null default 0,
    add column opportunity_updated_at timestamptz;

create table atlas.opportunities (
    id               uuid primary key default gen_random_uuid(),
    organization_id  uuid not null,
    investigation_id uuid not null,
    report_version   integer not null,  -- the approval these were proposed from
    data             jsonb not null,
    score            real not null,
    status           text not null default 'proposed'
        check (status in ('proposed', 'accepted', 'dismissed')),
    decided_by       uuid,
    created_at       timestamptz not null default now(),
    foreign key (investigation_id, organization_id)
        references atlas.investigations (id, organization_id) on delete cascade
);
create index on atlas.opportunities (investigation_id);
alter table atlas.opportunities enable row level security;
alter table atlas.opportunities force row level security;
create policy tenant on atlas.opportunities for all to atlas_app
    using (organization_id = atlas.current_org_id())
    with check (organization_id = atlas.current_org_id());
grant select, insert, update, delete on atlas.opportunities to atlas_app;
