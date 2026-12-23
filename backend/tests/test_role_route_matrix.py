"""UI audit H6: the backend itself refuses the wrong role on the APIs behind
each role-specific dashboard page.

The dashboard hides pages that are not for the signed-in role
(frontend/src/lib/routeAccess.ts). That is only a usability guard; these tests
call the real routes with a real login for every role and prove the 403 comes
from the server. Writes are sent with an empty body, so an allowed role gets a
validation error and nothing is stored.
"""

import pytest

import app.models as models

ALL = {"student", "teacher", "tpo", "admin", "recruiter"}

# (method, path, roles the backend accepts)
MATRIX = [
    # Institute administration
    ("GET", "/admin/users", {"admin"}),
    ("POST", "/admin/users", {"admin"}),
    ("PATCH", "/admin/users/1/role", {"admin"}),
    ("PATCH", "/admin/users/1/status", {"admin"}),
    ("POST", "/admin/departments", {"admin"}),
    ("POST", "/announcements", {"admin"}),
    ("POST", "/calendar", {"admin"}),
    ("GET", "/audit", {"admin"}),
    ("GET", "/institute/dashboard", {"admin"}),
    # Teaching
    ("POST", "/academics/subjects", {"teacher"}),
    ("POST", "/academics/results", {"teacher"}),
    ("GET", "/academics/subjects/1/results", {"teacher"}),
    ("POST", "/attendance/mark", {"teacher", "admin"}),
    ("POST", "/assignments", {"teacher", "admin"}),
    ("POST", "/materials", {"teacher", "admin"}),
    ("POST", "/timetable", {"teacher", "admin"}),
    ("POST", "/face/enroll", {"teacher", "admin"}),
    ("GET", "/analytics/section/1", {"teacher", "tpo", "admin"}),
    # Verification queue
    ("GET", "/skills/queue", {"teacher"}),
    ("GET", "/projects/queue", {"teacher"}),
    ("GET", "/eca/queue", {"teacher", "tpo"}),
    ("GET", "/internships/queue", {"teacher", "tpo"}),
    # Placement office
    ("GET", "/drives", {"tpo", "admin"}),
    ("POST", "/drives", {"tpo"}),
    ("PATCH", "/drives/1/status", {"tpo"}),
    ("GET", "/drives/1/applications", {"tpo"}),
    ("PATCH", "/drives/applications/1/status", {"tpo"}),
    ("GET", "/placement/analytics/overview", {"tpo", "admin"}),
    ("GET", "/recruiters", {"tpo", "admin"}),
    # Recruiters
    ("GET", "/recruiters/me", {"recruiter"}),
    ("GET", "/recruiters/me/candidates", {"recruiter"}),
    ("GET", "/recruiters/me/offers", {"recruiter"}),
    # The student's own records
    ("POST", "/projects", {"student"}),
    ("POST", "/eca", {"student"}),
    ("POST", "/internships", {"student"}),
    ("POST", "/drives/1/apply", {"student"}),
]


@pytest.mark.parametrize("role", sorted(ALL))
def test_backend_enforces_roles_behind_dashboard_pages(role, client, make_user, token_header, session):
    user = make_user(f"{role}@matrix.test.dev", role=models.UserRole(role))
    if role == "recruiter":  # an account without a company is refused on purpose
        company = models.Recruiter(tenant_id=user.tenant_id, company_name="Example Tech (fictitious)")
        session.add(company)
        session.flush()
        session.add(models.RecruiterUser(tenant_id=user.tenant_id, user_id=user.id, recruiter_id=company.id))
        session.commit()
    headers = token_header(f"{role}@matrix.test.dev")
    wrong = []
    for method, path, allowed in MATRIX:
        body = {"json": {}} if method != "GET" else {}
        code = client.request(method, path, headers=headers, **body).status_code
        refused = code == 403
        # 405 / 5xx / 401 would mean the test is not exercising the route.
        if refused != (role not in allowed) or code in (401, 405) or code >= 500:
            wrong.append(f"{method} {path} as {role}: {code}")
    assert wrong == []


@pytest.mark.parametrize("method,path", sorted({(m, p) for m, p, _ in MATRIX}))
def test_backend_requires_sign_in(method, path, client):
    body = {"json": {}} if method != "GET" else {}
    assert client.request(method, path, **body).status_code == 401
