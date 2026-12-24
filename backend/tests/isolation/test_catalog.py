"""Properties every table and privileged function must keep, including ones added later."""


def rows(admin, query):
    return admin.execute(query).fetchall()


def test_every_table_forces_row_level_security(admin):
    tables = rows(
        admin,
        "select relname, relrowsecurity and relforcerowsecurity from pg_class"
        " where relnamespace = 'atlas'::regnamespace and relkind in ('r', 'p')",
    )
    assert len(tables) > 10
    assert [name for name, forced in tables if not forced] == []


def test_the_application_role_cannot_get_around_it(admin):
    assert rows(
        admin, "select rolsuper, rolbypassrls from pg_roles where rolname = 'atlas_app'"
    ) == [(False, False)]
    owned = "select relname from pg_class where relowner = 'atlas_app'::regrole"
    assert rows(admin, owned) == []


def test_privileged_functions_are_pinned_and_not_public(admin):
    functions = rows(
        admin,
        "select proname, coalesce(array_to_string(proconfig, ','), '') like '%search_path=%',"
        " has_function_privilege('anon', oid, 'execute')"
        " or has_function_privilege('authenticated', oid, 'execute')"
        " from pg_proc where pronamespace = 'atlas'::regnamespace and prosecdef",
    )
    assert functions
    assert [name for name, pinned, public in functions if public or not pinned] == []


def test_supabase_roles_cannot_reach_our_schema(admin):
    for role in ("anon", "authenticated"):
        assert rows(admin, f"select has_schema_privilege('{role}', 'atlas', 'usage')") == [(False,)]


def test_the_upload_bucket_is_private_and_has_no_policies(admin):
    assert rows(admin, "select public from storage.buckets where id = 'sources'") == [(False,)]
    assert rows(admin, "select policyname from pg_policies where schemaname = 'storage'") == []
