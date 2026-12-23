"""Shared pytest fixtures for the Campus AI backend test-suite.

Design notes
------------
* Tests run against a THROWAWAY SQLite database (a temp file), never the real
  Supabase Postgres. We set DATABASE_URL to that SQLite file *before* the app's
  config/db modules are imported, so the app's own engine + SessionLocal point
  at the test DB. The ORM models are dialect-neutral (generic Enum, func.now(),
  no JSONB/ARRAY), so the schema builds cleanly on SQLite via create_all.
* The schema is rebuilt before every test for full isolation.
* Staff/admin users are inserted directly (the public /auth/register endpoint
  deliberately only ever creates students), then we mint a real JWT via
  /auth/login through the API.
* The skill-claim background AI-worker call is monkeypatched to a no-op so the
  suite stays offline and deterministic.
"""

import os
import tempfile

# --- Point the app at a throwaway SQLite DB BEFORE importing its modules -----
# config.Settings requires DATABASE_URL; an env var wins over any local .env, so
# this guarantees tests never touch the real Supabase database.
# One file per pytest-xdist worker (gw0, gw1, ...) so parallel workers never
# share a database; a serial run keeps the historical file name.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "")
_TMP_DB = os.path.join(tempfile.gettempdir(), f"campus_ai_test{'_' + _WORKER if _WORKER else ''}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB}"
os.environ.setdefault("SECRET_KEY", "test-secret-not-for-prod")
os.environ.setdefault("AI_WORKER_TOKEN", "")
os.environ.setdefault("ENVIRONMENT", "test")
# Keep the job queue (and rate-limit/cache) in-process during tests unless a dev
# explicitly exports REDIS_URL: this forces the deterministic, offline fallback.
os.environ.setdefault("REDIS_URL", "")

import bcrypt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event, text  # noqa: E402

# Test-only speed-ups (CA-08 suite optimisation; production code is unchanged):
# * bcrypt cost factor 4 for hashes CREATED during tests (hashing and checking are
#   still real bcrypt; ~0.3 s -> ~1 ms per hash/verify). No test asserts the cost.
_real_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=4, prefix=b"2b": _real_gensalt(rounds=rounds, prefix=prefix)

import app.core.db as db  # noqa: E402
import app.models as models  # noqa: E402  (importing registers every ORM table on db.Base)
import app.routers.skills as skills  # noqa: E402
from main import app  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402


def _reset_rate_limiter() -> None:
    """Clear slowapi's in-memory counters so each test starts with a fresh quota."""
    for attr in ("_storage", "storage"):
        store = getattr(limiter, attr, None)
        if store is not None and hasattr(store, "reset"):
            try:
                store.reset()
            except Exception:
                pass


@event.listens_for(db.engine, "connect")
def _sqlite_no_fsync(dbapi_conn, _record):
    # Throwaway test file: skip fsync (locking / journal semantics are unchanged).
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA synchronous=OFF")
    cur.close()


def _schema_fingerprint() -> str:
    with db.engine.connect() as conn:
        rows = conn.execute(text("SELECT type, name, coalesce(sql, '') FROM sqlite_master ORDER BY type, name")).all()
    return "\n".join("|".join(r) for r in rows)


_CLEAN_SCHEMA: dict[str, str] = {}


def _rebuild_schema() -> None:
    db.Base.metadata.drop_all(bind=db.engine)
    db.Base.metadata.create_all(bind=db.engine)
    _CLEAN_SCHEMA["fp"] = _schema_fingerprint()


def _wipe_rows() -> None:
    """Empty every table and reset AUTOINCREMENT counters (same state as a rebuild)."""
    with db.engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        for table in reversed(db.Base.metadata.sorted_tables):
            conn.execute(table.delete())
        if conn.execute(text("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'")).first():
            conn.execute(text("DELETE FROM sqlite_sequence"))


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch):
    """Give every test an empty database and reset global state.

    The schema is built once and every row is deleted before each test (the
    tables are then exactly as after a rebuild). If anything changed the schema
    itself (sqlite_master differs from the clean build), it is rebuilt in full,
    as every test used to do (~5 s each).
    """
    # Offline, deterministic skill claims (no AI-worker HTTP call in the bg task).
    monkeypatch.setattr(skills, "score_skill", lambda *args, **kwargs: None)
    _reset_rate_limiter()
    # Drop pooled connections first. SQLite answers PRAGMA-based reflection
    # (e.g. inspect().get_indexes) from a connection's cached schema, so an idle
    # pooled connection from an earlier test - more of them since the Phase 7.3
    # usage ledger writes on its own connection during a request - could still
    # describe an earlier schema. Fresh connections see the current one.
    db.engine.dispose()
    if _CLEAN_SCHEMA.get("fp") is None or _schema_fingerprint() != _CLEAN_SCHEMA["fp"]:
        _rebuild_schema()
    else:
        _wipe_rows()
    db.engine.dispose()
    yield
    db.engine.dispose()


@pytest.fixture(autouse=True, scope="session")
def _drop_schema_at_end():
    yield
    db.engine.dispose()
    db.Base.metadata.drop_all(bind=db.engine)


@pytest.fixture
def client() -> TestClient:
    """A FastAPI test client backed by the throwaway SQLite database."""
    # Origin = the API's own origin: this client behaves like a browser
    # session (cookie jar), so its writes must carry browser provenance
    # (see app/core/csrf.py).
    with TestClient(app, headers={"Origin": "http://testserver"}) as test_client:
        yield test_client


@pytest.fixture
def session():
    """A direct DB session for seeding rows the public API cannot create."""
    db_session = db.SessionLocal()
    try:
        yield db_session
    finally:
        db_session.close()


@pytest.fixture
def allow_ai(session):
    """Record a user's AI consent (mentor, resume, ATS, proof scoring need it)."""
    from app.services import career_intelligence as ci

    def _allow(user, *, profile=True):
        ci.set_consent(session, user, True, profile, ci.NOTICE_VERSION)
        return user

    return _allow


@pytest.fixture
def make_user(session):
    """Factory that inserts a user with any role (staff can't be self-registered).

    Multi-tenancy: every user MUST belong to a tenant (users.tenant_id is NOT
    NULL). Callers may pass an explicit ``tenant``; otherwise we get-or-create a
    shared "default" institute so existing single-tenant tests keep working
    unchanged - mirroring how real code paths always set a tenant.
    """

    def _make(
        email,
        *,
        password="secret123",
        role=models.UserRole.student,
        full_name="Test User",
        is_active=True,
        tenant=None,
    ):
        if tenant is None:
            tenant = session.query(models.Tenant).filter_by(slug="default").first()
            if tenant is None:
                tenant = models.Tenant(
                    name="Default Institute", slug="default", is_active=True
                )
                session.add(tenant)
                session.commit()
                session.refresh(tenant)
        user = models.User(
            email=email,
            full_name=full_name,
            hashed_password=hash_password(password),
            role=role,
            is_active=is_active,
            tenant_id=tenant.id,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user

    return _make


@pytest.fixture
def make_tenant(session):
    """Factory that inserts a tenant (institute) for tenant-scoped signup tests."""

    def _make(slug="acme", *, name="Acme Institute", is_active=True):
        tenant = models.Tenant(name=name, slug=slug, is_active=is_active)
        session.add(tenant)
        session.commit()
        session.refresh(tenant)
        return tenant

    return _make


@pytest.fixture
def token_header(client):
    """Factory that logs a user in and returns an Authorization header."""

    def _header(email, password="secret123"):
        resp = client.post(
            "/auth/login", data={"username": email, "password": password}
        )
        assert resp.status_code == 200, resp.text
        return {"Authorization": f"Bearer {resp.json()['access_token']}"}

    return _header
