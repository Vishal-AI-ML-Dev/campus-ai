"""CA-01 - catalog-wide PostgreSQL RLS verification (real Postgres, app_user).

``test_rls_postgres.py`` and the per-feature RLS suites check hand-maintained
table lists, so a NEW tenant table shipped without RLS - or a new child table
holding tenant data without a ``tenant_id`` column, or an extra PERMISSIVE
policy that widens a table's visibility - would not fail them. These checks
read the live catalog instead:

1. every public table with a ``tenant_id`` column has ENABLE + FORCE ROW LEVEL
   SECURITY and exactly the standard ``tenant_isolation`` policy (FOR ALL,
   PERMISSIVE, USING and WITH CHECK ``tenant_id = app.current_tenant_id()``),
   unless it is a reviewed exemption below;
2. every table WITHOUT ``tenant_id`` and without RLS is a reviewed exemption;
3. no table carries a policy other than ``tenant_isolation`` unless reviewed
   (permissive policies are OR-ed, so any extra one widens access);
4. every exemption list entry is still accurate (stale entries would hide a
   future regression);
5. the tenant function and the runtime role cannot be used to bypass RLS;
6. with no tenant set, every standard table is default-deny.

Run (disposable cluster only, see ``scripts/ci/pg_suite_setup.sh``):
    RLS_TEST_DATABASE_URL=postgresql+psycopg://app_user:...@<db>/campus_rls_test \
        python -m pytest tests/test_rls_catalog_ca01.py -p no:cacheprovider
Skipped unless ``RLS_TEST_DATABASE_URL`` is a Postgres URL. Read-only: nothing
is written to the database.
"""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

_RLS_URL = os.environ.get("RLS_TEST_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    "postgresql" not in _RLS_URL,
    reason="RLS_TEST_DATABASE_URL not set to a Postgres URL (app_user role).",
)

STANDARD_EXPR = "(tenant_id = app.current_tenant_id())"

# Tables WITH tenant_id that are deliberately not under the standard policy.
# Isolation is enforced elsewhere (noted). Adding a table here needs a security
# review - prefer adding RLS to the table instead.
EXEMPT_TENANT_TABLES = {
    # Login reads a user by email BEFORE any tenant is known; every by-id
    # lookup goes through get_scoped_user (app/core/security.py).
    "users": "pre-auth lookup by email; app-layer get_scoped_user",
    # Refresh happens before the tenant is known: RLS enabled with an open
    # policy, rows are only ever found by the SHA-256 of a secret token.
    "refresh_tokens": "pre-auth lookup by token hash; open policy by design",
    # Accepted by token hash before login; list/revoke filter by the caller's
    # tenant (app/routers/tenants.py).
    "tenant_invites": "pre-auth accept by token hash; app-layer tenant filter",
    # Public contact-form / feedback rows start without a tenant; admin routes
    # filter by the caller's tenant (app/routers/leads.py).
    "leads": "public rows without a tenant; app-layer tenant filter",
    "feedback": "public rows without a tenant; app-layer tenant filter",
}

# Tables WITHOUT tenant_id and WITHOUT RLS. Anything else must carry tenant_id
# + RLS (or RLS of its own, like ai_platform_usage_daily).
EXEMPT_NON_TENANT_TABLES = {
    "alembic_version": "migration bookkeeping; app_user may only SELECT it",
    "tenants": "the tenant registry itself; read before the tenant GUC exists",
    # Keyed by student_id (PK = users.id). Every access first scopes the
    # student to the caller's tenant (face.py get_scoped_user, tenant-filtered
    # rosters in face.py / attendance.py); the embeddings live in Qdrant with a
    # mandatory tenant_id filter (ai-worker/face.py).
    "face_enrollments": "child of users; app-layer scoping via the student",
}

# Policies other than the standard tenant_isolation, by table.
REVIEWED_EXTRA_POLICIES = {
    # Recruiter invite acceptance (pre-login): reveals only the ONE pending
    # invite whose SHA-256 digest is published in app.invite_token_hash.
    ("recruiter_invites", "invite_token_lookup"),
    ("refresh_tokens", "refresh_tokens_open"),
    # Platform-wide AI governance counter (no tenant): only visible while the
    # governance code sets app.ai_platform_counter = 'on'.
    ("ai_platform_usage_daily", "ai_platform_counter"),
    # Milestone 2: institute applications belong to CampusAI, not to a tenant.
    # Visible only while the onboarding service sets app.platform_onboarding.
    ("institute_applications", "platform_onboarding"),
    ("institute_application_events", "platform_onboarding"),
    # Who may review them: the app role can only read; the owner role writes.
    ("platform_operators", "platform_operators_read"),
    ("platform_operators", "platform_operators_owner"),
}

_TABLES_SQL = text(
    """
    SELECT c.relname,
           EXISTS (SELECT 1 FROM pg_attribute a
                   WHERE a.attrelid = c.oid AND a.attname = 'tenant_id'
                     AND a.attnum > 0 AND NOT a.attisdropped) AS has_tenant,
           c.relrowsecurity AS rls, c.relforcerowsecurity AS forced
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
    ORDER BY c.relname
    """
)

_POLICIES_SQL = text(
    """
    SELECT c.relname AS table_name, p.polname, p.polcmd::text AS cmd, p.polpermissive,
           pg_get_expr(p.polqual, p.polrelid) AS using_expr,
           pg_get_expr(p.polwithcheck, p.polrelid) AS check_expr,
           array(SELECT r.rolname FROM pg_roles r WHERE r.oid = ANY (p.polroles))
             AS roles, 0 = ANY (p.polroles) AS to_public
    FROM pg_policy p JOIN pg_class c ON c.oid = p.polrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
    """
)


@pytest.fixture(scope="module")
def catalog():
    eng = create_engine(_RLS_URL, poolclass=NullPool, future=True)
    try:
        with eng.connect() as conn:
            tables = {r.relname: r for r in conn.execute(_TABLES_SQL)}
            policies: dict[str, list] = {}
            for p in conn.execute(_POLICIES_SQL).mappings():
                policies.setdefault(p["table_name"], []).append(dict(p))
            role = conn.execute(text(
                "SELECT current_user, r.rolsuper, r.rolbypassrls, r.rolcreaterole, r.rolcreatedb "
                "FROM pg_roles r WHERE r.rolname = current_user"
            )).one()
        yield {"tables": tables, "policies": policies, "role": role, "engine": eng}
    finally:
        eng.dispose()


def _standard_problems(table, row, policies):
    problems = []
    if not row.rls:
        problems.append("RLS not enabled")
    if not row.forced:
        problems.append("RLS not FORCED (the table owner would bypass it)")
    std = [p for p in policies.get(table, []) if p["polname"] == "tenant_isolation"]
    if not std:
        return problems + ["no tenant_isolation policy"]
    p = std[0]
    if p["cmd"] != "*":
        problems.append(f"policy is not FOR ALL (cmd={p['cmd']!r})")
    if not p["polpermissive"]:
        problems.append("policy is not PERMISSIVE")
    if not p["to_public"]:
        problems.append(f"policy applies only to {p['roles']}, not PUBLIC")
    if p["using_expr"] != STANDARD_EXPR:
        problems.append(f"USING is {p['using_expr']!r}")
    if p["check_expr"] != STANDARD_EXPR:
        problems.append(f"WITH CHECK is {p['check_expr']!r}")
    return problems


def _standard_tables(catalog):
    return sorted(
        name for name, row in catalog["tables"].items()
        if row.has_tenant and name not in EXEMPT_TENANT_TABLES
    )


def test_runtime_role_cannot_bypass_rls(catalog):
    who, superuser, bypass, createrole, createdb = catalog["role"]
    assert not superuser and not bypass, f"{who} bypasses RLS"
    assert not createrole and not createdb, f"{who} has CREATEROLE/CREATEDB"
    with catalog["engine"].connect() as conn:
        owned = conn.execute(text(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname IN ('public', 'app') AND c.relowner = "
            "(SELECT oid FROM pg_roles WHERE rolname = current_user)"
        )).scalar()
        create_public = conn.execute(text("SELECT has_schema_privilege('public', 'CREATE')")).scalar()
        create_app = conn.execute(text("SELECT has_schema_privilege('app', 'CREATE')")).scalar()
    # An owner is exempt from non-forced RLS and can ALTER/DISABLE it.
    assert owned == 0, f"{who} owns {owned} relations"
    # CREATE on the schema would let the role shadow tables/functions.
    assert not create_public and not create_app


def test_tenant_function_cannot_be_hijacked(catalog):
    with catalog["engine"].connect() as conn:
        fn = conn.execute(text(
            "SELECT p.prosecdef, pg_get_userbyid(p.proowner) = current_user AS mine, "
            "pg_get_functiondef(p.oid) AS src "
            "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'app' AND p.proname = 'current_tenant_id'"
        )).one()
        # No tenant set / empty string -> NULL -> `tenant_id = NULL` matches nothing.
        unset = conn.execute(text(
            "SELECT set_config('app.current_tenant_id', '', true), app.current_tenant_id()"
        )).one()[1]
    assert fn.prosecdef is False, "app.current_tenant_id must not be SECURITY DEFINER"
    assert fn.mine is False, "the runtime role must not own (and so cannot replace) the function"
    assert "current_setting('app.current_tenant_id', true)" in fn.src
    assert unset is None


def test_every_tenant_table_has_forced_rls_and_standard_policy(catalog):
    standard = _standard_tables(catalog)
    # Guard against a catalog query that silently matches nothing.
    assert len(standard) >= 80, f"only {len(standard)} tenant tables found"
    failures = {
        t: probs for t in standard
        if (probs := _standard_problems(t, catalog["tables"][t], catalog["policies"]))
    }
    assert failures == {}, (
        "Tenant tables without the standard FORCE RLS protection (add RLS in a "
        f"migration, or review and document an exemption): {failures}"
    )


def test_tables_without_tenant_id_are_reviewed(catalog):
    unreviewed = sorted(
        name for name, row in catalog["tables"].items()
        if not row.has_tenant and not row.rls and name not in EXEMPT_NON_TENANT_TABLES
    )
    assert unreviewed == [], (
        "Tables with neither tenant_id nor RLS (tenant data here would be "
        f"visible to every institute): {unreviewed}"
    )


def test_no_unreviewed_extra_policies(catalog):
    extra = sorted(
        (t, p["polname"]) for t, plist in catalog["policies"].items() for p in plist
        if p["polname"] != "tenant_isolation"
    )
    unreviewed = [e for e in extra if e not in REVIEWED_EXTRA_POLICIES]
    assert unreviewed == [], (
        "Policies besides tenant_isolation widen access (permissive policies "
        f"are OR-ed) and need a security review: {unreviewed}"
    )


def test_exemptions_are_current(catalog):
    tables, policies = catalog["tables"], catalog["policies"]
    stale = {}
    for name in EXEMPT_TENANT_TABLES:
        row = tables.get(name)
        if row is None or not row.has_tenant:
            stale[name] = "table missing or has no tenant_id column"
        elif not _standard_problems(name, row, policies):
            stale[name] = "already has the standard policy - remove the exemption"
    for name in EXEMPT_NON_TENANT_TABLES:
        row = tables.get(name)
        if row is None:
            stale[name] = "table missing"
        elif row.has_tenant or row.rls:
            stale[name] = "now has tenant_id or RLS - move or remove the exemption"
    for table, pol in REVIEWED_EXTRA_POLICIES:
        if pol not in {p["polname"] for p in policies.get(table, [])}:
            stale[f"{table}.{pol}"] = "policy no longer exists"
    assert stale == {}, f"Stale RLS exemptions: {stale}"


def test_recruiter_invite_lookup_policy_is_read_only_and_narrow(catalog):
    """The one extra policy on a tenant table must stay SELECT-only and bound to
    a pending invite plus the published token digest."""
    p = next(p for p in catalog["policies"]["recruiter_invites"] if p["polname"] == "invite_token_lookup")
    assert p["cmd"] == "r", "invite_token_lookup must be FOR SELECT only"
    assert "status = 'pending'" in p["using_expr"]
    assert "current_setting('app.invite_token_hash'" in p["using_expr"]


def test_every_standard_table_is_default_deny(catalog):
    """With no tenant in scope, no standard tenant table returns a row."""
    leaks = {}
    with catalog["engine"].connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SELECT set_config('app.current_tenant_id', '', true)"))
            for t in _standard_tables(catalog):
                n = conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar()
                if n:
                    leaks[t] = n
        finally:
            trans.rollback()
    assert leaks == {}, f"Rows visible with no tenant set: {leaks}"
