"""Read-only check of a database's schema, runtime role and tenant isolation.

    uv run python -m scripts.check_database

Uses the configured DATABASE_URL (the restricted app role) inside a READ ONLY
transaction. Prints counts, names and yes/no only: never a URL, a password or
a row. Exit 0 = safe, 1 = problems found or not reachable.
"""

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

import app.models  # noqa: F401  (registers every table)
from app.core.config import settings
from app.core.db import Base
from app.observability.health import _known_revisions

CATALOG = text(
    "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity, "
    "EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid) AS has_policy, "
    "EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped) AS tenant "
    "FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
)
ROLE = text(
    "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, "
    "(SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user) AS owns "
    "FROM pg_roles WHERE rolname = current_user"
)
# Read before a tenant is known (sign-in, invitations, website forms); isolated in code.
NOT_ROW_SECURED = {"users", "tenant_invites", "refresh_tokens", "leads", "feedback"}


def inspect(conn) -> tuple[list[str], list[str]]:
    """(facts, problems)."""
    facts, bad = [], []
    tables = {r.relname: r for r in conn.execute(CATALOG)}
    facts.append(f"tables: {len(tables)}")
    role = conn.execute(ROLE).one()
    for label, value in (("superuser", role.rolsuper), ("bypasses row security", role.rolbypassrls),
                         ("can create roles", role.rolcreaterole), ("can create databases", role.rolcreatedb),
                         ("owns tables", role.owns > 0)):
        facts.append(f"runtime role {label}: {'yes' if value else 'no'}")
        if value:
            bad.append(f"the runtime role {label}")
    if "alembic_version" not in tables:
        return facts, [*bad, "no migrations have been applied"]
    current = set(conn.scalars(text("SELECT version_num FROM alembic_version")))
    facts.append(f"migration: {', '.join(sorted(current)) or 'none'}")
    head = _known_revisions()[0]
    if head not in current:
        bad.append(f"the migration is not this code's version ({head})")
    if missing := sorted(set(Base.metadata.tables) - set(tables)):
        bad.append(f"missing tables: {', '.join(missing)}")
    open_ = sorted(n for n, t in tables.items() if t.tenant and n not in NOT_ROW_SECURED
                   and not (t.relrowsecurity and t.relforcerowsecurity and t.has_policy))
    facts.append(f"tenant tables with forced row security: {sum(t.relforcerowsecurity and t.has_policy for t in tables.values())}")
    if open_:
        bad.append(f"tenant tables without forced row security: {', '.join(open_)}")
    return facts, bad


def main() -> int:
    if not settings.DATABASE_URL.startswith("postgresql"):
        print("DATABASE_URL is not a PostgreSQL database.")
        return 1
    engine = create_engine(settings.DATABASE_URL, connect_args={"connect_timeout": 15})
    try:
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            facts, bad = inspect(conn)
            conn.rollback()
    except SQLAlchemyError as exc:
        # The driver's message can contain the host and user name.
        print(f"Could not check the database ({type(exc).__name__}).")
        return 1
    print("\n".join(facts))
    for b in bad:
        print(f"PROBLEM: {b}")
    print("OK" if not bad else f"{len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
