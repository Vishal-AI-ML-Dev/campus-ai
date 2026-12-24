"""Seed synthetic accounts for the CA-08 browser workflows (LOCAL throwaway stack only).

Uses only the public API of a running backend: signs up institutes A, B and C
(on a FRESH database they get ids 1, 2, 3 - list 1,2 in
AI_CAREER_INTELLIGENCE_TENANT_IDS and leave C out), invites a TPO and students,
and gives student A a few skills / a project, partly verified by a teacher.

    E2E_PASSWORD=<throwaway> API_URL=http://localhost:8000 python scripts/seed_ca08_e2e.py

Prints the E2E_* variables for e2e/career-intelligence.spec.ts (never the
password). Refuses any API_URL that is not localhost.
"""

from __future__ import annotations

import os
import sys
import time
from urllib.parse import urlparse

import httpx

API = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
PW = os.environ.get("E2E_PASSWORD", "")
RUN = str(int(time.time()))[-6:]
DOMAIN = "ca08-e2e.example.com"


def die(msg: str) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(2)


def login(email: str) -> httpx.Client:
    c = httpx.Client(base_url=f"{API}/v1", headers={"Origin": "http://localhost:3000"}, timeout=60)
    r = c.post("/auth/login", data={"username": email, "password": PW})
    if r.status_code != 200:
        die(f"login {email}: {r.status_code}")
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def institute(key: str) -> dict:
    admin = f"admin-{key}-{RUN}@{DOMAIN}"
    r = httpx.post(f"{API}/v1/tenants/signup", json={
        "institution_name": f"CA08 E2E Institute {key.upper()} {RUN}", "institution_slug": f"ca08-e2e-{key}-{RUN}",
        "admin_full_name": f"Admin {key.upper()}", "admin_email": admin, "admin_password": PW,
    }, headers={"Origin": "http://localhost:3000"}, timeout=60)
    if r.status_code != 201:
        die(f"signup {key}: {r.status_code} {r.text[:200]}")
    return {"admin": admin, "client": login(admin)}


def invite(admin: httpx.Client, role: str, label: str, name: str) -> str:
    email = f"{label}-{RUN}@{DOMAIN}"
    r = admin.post("/tenants/invites", json={"email": email, "role": role})
    if r.status_code != 201:
        die(f"invite {label}: {r.status_code} {r.text[:200]}")
    acc = httpx.post(f"{API}/v1/tenants/accept-invite", json={"token": r.json()["token"], "full_name": name, "password": PW},
                     headers={"Origin": "http://localhost:3000"}, timeout=60)
    if acc.status_code != 200:
        die(f"accept {label}: {acc.status_code}")
    return email


def main() -> None:
    if urlparse(API).hostname not in ("localhost", "127.0.0.1"):
        die("refusing: API_URL must be a local throwaway stack")
    if len(PW) < 12:
        die("set E2E_PASSWORD (>= 12 characters, throwaway)")
    a, b, c = institute("a"), institute("b"), institute("c")
    out = {
        "E2E_ADMIN_A_EMAIL": a["admin"],
        "E2E_TPO_A_EMAIL": invite(a["client"], "tpo", "tpo-a", "Tara TPO"),
        "E2E_TEACHER_A_EMAIL": invite(a["client"], "teacher", "teacher-a", "Tej Teacher"),
        "E2E_STUDENT_A_EMAIL": invite(a["client"], "student", "student-a", "Asha Kumar"),
        "E2E_STUDENT_A2_EMAIL": invite(a["client"], "student", "student-a2", "Ravi Shah"),
        "E2E_TPO_B_EMAIL": invite(b["client"], "tpo", "tpo-b", "Bina TPO"),
        "E2E_STUDENT_C_EMAIL": invite(c["client"], "student", "student-c", "Chen Li"),
    }
    s = login(out["E2E_STUDENT_A_EMAIL"])
    mentor = login(out["E2E_TEACHER_A_EMAIL"])  # skills / contributions are verified by teachers
    skill_ids = {}
    for name in ("Python", "SQL", "Docker"):
        r = s.post("/skills", json={"name": name, "evidence_url": "https://github.com/example/proof"})
        if r.status_code != 201:
            die(f"skill {name}: {r.status_code}")
        skill_ids[name] = r.json()["id"]
    for name in ("Python", "SQL"):
        r = mentor.patch(f"/skills/{skill_ids[name]}/decision", json={"status": "verified"})
        if r.status_code != 200:
            die(f"verify {name}: {r.status_code} {r.text[:200]}")
    r = s.post("/projects", json={"title": "Library API", "description": "A REST API for a college library with search.",
                                  "tech_stack": "Python, FastAPI, PostgreSQL", "repo_url": "https://github.com/example/library"})
    if r.status_code != 201:
        die(f"project: {r.status_code} {r.text[:200]}")
    member = next((m for m in r.json().get("members", []) if m.get("student_id")), None)
    if member:
        mentor.patch(f"/projects/members/{member['id']}/decision", json={"status": "verified"})
    for k, v in out.items():
        print(f"{k}={v}")


if __name__ == "__main__":
    main()
