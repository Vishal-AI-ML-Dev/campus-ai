"""CA-01: cross-tenant section ids through the real API (Postgres, app_user).

Ported from the deferred tenant-hardening work (``fix/tenant-section-hardening``).

Every route below looks a section up by an id the caller supplies. Each case:
a caller from institute A passes institute B's section id -> 404 "Section not
found" (B's section is not confirmed) and no row referencing B's section is
created; plus an own-tenant control with the same request shape that must
succeed, so the 404 is not just a broken request.

These routes now use app.core.security.get_scoped_section (an app-layer tenant
check) in addition to Postgres RLS on ``sections``. Section assignment and
assignment creation are covered in test_cross_tenant_parent_ids.py.
"""

NOT_FOUND = "Section not found"


def _is_section_404(r):
    return r.status_code == 404 and r.json().get("detail") == NOT_FOUND


def test_material_create_rejects_other_tenant_section(client, auth, world, count_both):
    """materials.create_material."""
    body = {"title": "zz material", "content": "notes"}
    before = count_both("materials", "section_id = :s", {"s": world.b.section})
    r = client.post("/v1/materials", json={**body, "section_id": world.b.section},
                    headers=auth(world.a.teacher))
    assert _is_section_404(r), r.text
    assert count_both("materials", "section_id = :s", {"s": world.b.section}) == before
    ok = client.post("/v1/materials", json={**body, "section_id": world.a.section},
                     headers=auth(world.a.teacher))
    assert ok.status_code == 201, ok.text


def test_doubt_create_rejects_other_tenant_section(client, auth, world, count_both):
    """doubts.create_doubt (staff may post in any section of their institute)."""
    body = {"title": "zz doubt", "body": "why?"}
    before = count_both("doubts", "section_id = :s", {"s": world.b.section})
    r = client.post("/v1/doubts", json={**body, "section_id": world.b.section},
                    headers=auth(world.a.teacher))
    assert _is_section_404(r), r.text
    assert count_both("doubts", "section_id = :s", {"s": world.b.section}) == before
    ok = client.post("/v1/doubts", json={**body, "section_id": world.a.section},
                     headers=auth(world.a.teacher))
    assert ok.status_code == 201, ok.text


def test_people_roster_filter_rejects_other_tenant_section(client, auth, world):
    """people.list_students ?section_id= (teacher and TPO)."""
    for actor in (world.a.teacher, world.a.tpo):
        r = client.get("/v1/people/students", params={"section_id": world.b.section},
                       headers=auth(actor))
        assert _is_section_404(r), r.text
        ok = client.get("/v1/people/students", params={"section_id": world.a.section},
                        headers=auth(actor))
        assert ok.status_code == 200, ok.text
        ids = {u["id"] for u in ok.json()}
        assert world.a.student in ids and world.b.student not in ids


def test_face_roster_filter_rejects_other_tenant_section(client, auth, world):
    """face.list_enrollments ?section_id= (no worker call on this route)."""
    r = client.get("/v1/face/enrollments", params={"section_id": world.b.section},
                   headers=auth(world.a.teacher))
    assert _is_section_404(r), r.text
    ok = client.get("/v1/face/enrollments", params={"section_id": world.a.section},
                    headers=auth(world.a.teacher))
    assert ok.status_code == 200, ok.text
    ids = {row["student_id"] for row in ok.json()}
    assert world.a.student in ids and world.b.student not in ids


def test_section_attendance_view_rejects_other_tenant_section(client, auth, world):
    """attendance.section_attendance GET /attendance/section/{id}."""
    r = client.get(f"/v1/attendance/section/{world.b.section}", headers=auth(world.a.teacher))
    assert _is_section_404(r), r.text
    ok = client.get(f"/v1/attendance/section/{world.a.section}", headers=auth(world.a.teacher))
    assert ok.status_code == 200, ok.text


def test_photo_attendance_rejects_other_tenant_section_before_any_upload(client, auth, world):
    """attendance.match_class_photo: the section check runs before the image is
    validated or sent to the worker, so B's section is refused outright. The
    own-tenant control is only expected to get PAST the section check (the
    placeholder image is then rejected by upload validation)."""
    body = {"image_base64": "aGVsbG8="}
    r = client.post("/v1/attendance/photo", json={**body, "section_id": world.b.section},
                    headers=auth(world.a.teacher))
    assert _is_section_404(r), r.text
    own = client.post("/v1/attendance/photo", json={**body, "section_id": world.a.section},
                      headers=auth(world.a.teacher))
    assert not _is_section_404(own), own.text
