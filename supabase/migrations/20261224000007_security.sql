-- From the security review.

-- An invitation is claimed with a code the admin passes on, not by knowing the address alone,
-- and only for a week. gen_random_uuid() is cryptographically random: these are 48 bits of it.
alter table atlas.invitations
    add column code text not null
        default substr(replace(gen_random_uuid()::text, '-', ''), 1, 12),
    add column expires_at timestamptz not null default now() + interval '7 days';

create or replace function atlas.my_invitations(email text)
returns table (id uuid, organization_name text, role text)
language sql security definer set search_path = '' as $$
    select i.id, o.name, i.role from atlas.invitations i
      join atlas.organizations o on o.id = i.organization_id
     where i.email = lower(my_invitations.email) and i.expires_at > now()
     order by i.created_at
$$;

drop function atlas.accept_invitation(uuid, text, text);
create function atlas.accept_invitation(invitation uuid, email text, name text, code text)
returns uuid language plpgsql security definer set search_path = '' as $$
declare
    uid uuid := atlas.current_user_id();
    found atlas.invitations;
begin
    select * into found from atlas.invitations i
     where i.id = invitation and i.email = lower(accept_invitation.email)
       and i.code = lower(btrim(accept_invitation.code)) and i.expires_at > now() for update;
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
revoke all on function atlas.accept_invitation(uuid, text, text, text) from public;
grant execute on function atlas.accept_invitation(uuid, text, text, text) to atlas_app;

-- What each organization has spent on AI. Kept apart from agent_runs so that deleting a project
-- does not give the daily allowance back. Added to, never changed.
create table atlas.ai_usage (
    organization_id uuid not null references atlas.organizations (id) on delete cascade,
    tokens          bigint not null,
    created_at      timestamptz not null default now()
);
create index on atlas.ai_usage (organization_id, created_at);
alter table atlas.ai_usage enable row level security;
alter table atlas.ai_usage force row level security;
create policy tenant on atlas.ai_usage for all to atlas_app
    using (organization_id = atlas.current_org_id())
    with check (organization_id = atlas.current_org_id());
grant select, insert on atlas.ai_usage to atlas_app;

create function atlas.count_ai_usage() returns trigger
language plpgsql set search_path = '' as $$
begin
    insert into atlas.ai_usage (organization_id, tokens)
        values (new.organization_id, new.input_tokens + new.output_tokens);
    return new;
end $$;
create trigger count_usage after insert on atlas.agent_runs
    for each row when (new.input_tokens + new.output_tokens > 0)
    execute function atlas.count_ai_usage();
