"""CA-05.7 submission attachments against a REAL Supabase Storage server (opt-in).

Skipped unless all three are set (never committed):
    STORAGE_LIVE_TEST_URL           e.g. http://127.0.0.1:54321  (gateway exposing /storage/v1)
    STORAGE_LIVE_TEST_SERVICE_KEY   service_role JWT of that throwaway storage
    STORAGE_LIVE_TEST_BUCKET        a private, disposable bucket
Fail-closed: the URL must point at localhost / 127.0.0.1 (a disposable local
Supabase Storage stack); anything else aborts, so this file can never touch a
staging or production project. All data is synthetic.

Verified end to end through the API: real upload (bytes + sha256 in storage),
authorized download through a real signed URL, unauthorized / cross-user /
cross-institute refusal, signed-URL tampering refused by storage, MIME and
content-signature rejection with nothing stored, server-side size limit,
orphan cleanup when the DB write fails, no overwrite of an existing object,
and that the bucket is not publicly readable.
"""

import hashlib
import os
from urllib.parse import urlparse

import httpx
import pytest

import app.models as models
import storage
from app.core.config import settings
from tests.test_classroom import C, PDF, _assignment, on, world  # noqa: F401  (fixtures)

URL = os.environ.get("STORAGE_LIVE_TEST_URL", "").rstrip("/")
KEY = os.environ.get("STORAGE_LIVE_TEST_SERVICE_KEY", "")
BUCKET = os.environ.get("STORAGE_LIVE_TEST_BUCKET", "")

pytestmark = pytest.mark.skipif(
    not (URL and KEY and BUCKET), reason="STORAGE_LIVE_TEST_* not set: live storage verification is opt-in"
)


@pytest.fixture
def live(monkeypatch):
    host = urlparse(URL).hostname
    assert host in ("127.0.0.1", "localhost"), "refusing: live storage tests run only against a local disposable stack"
    monkeypatch.setattr(settings, "SUPABASE_URL", URL)
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", KEY)
    monkeypatch.setattr(settings, "SUPABASE_STORAGE_BUCKET", BUCKET)
    assert storage.storage_enabled()
    return {"Authorization": f"Bearer {KEY}", "apikey": KEY}


def _list(svc_headers, prefix):
    r = httpx.post(f"{URL}/storage/v1/object/list/{BUCKET}", headers=svc_headers, json={"prefix": prefix, "limit": 1000})
    assert r.status_code == 200, r.text
    return [o["name"] for o in r.json() if o.get("id")]


def _get_object(svc_headers, path):
    return httpx.get(f"{URL}/storage/v1/object/{BUCKET}/{path}", headers=svc_headers)


def test_live_upload_download_and_authorization(client, world, on, live, session):
    w = world
    a = _assignment(client, w.h["ta"], w)
    body = PDF + os.urandom(64)
    r = client.post(f"{C}/my/assignments/{a['id']}/submit", files={"file": ("Lab Report.pdf", body, "application/pdf")}, headers=w.h["s1"])
    assert r.status_code == 200, r.text
    att = r.json()["attachment"]
    session.expire_all()
    row = session.get(models.SubmissionAttachment, att["id"])
    # Real upload: the object exists in storage with exactly these bytes.
    obj = _get_object(live, row.object_path)
    assert obj.status_code == 200 and obj.content == body
    assert hashlib.sha256(obj.content).hexdigest() == row.sha256 and row.size_bytes == len(body)
    assert row.object_path.startswith(f"{w.a.id}/submission/{w.s1.id}/")

    # Authorized download through a real signed URL.
    for who in ("s1", "ta", "admin"):
        d = client.post(f"{C}/attachments/{att['id']}/download", headers=w.h[who])
        assert d.status_code == 200, (who, d.text)
        got = httpx.get(d.json()["download_url"])
        assert got.status_code == 200 and got.content == body, who

    # Unauthorized: other student, other teacher, unassigned teacher, other institute.
    for who in ("s2", "tb", "tu", "tbx", "sb", "admin_b"):
        assert client.post(f"{C}/attachments/{att['id']}/download", headers=w.h[who]).status_code == 404, who
    # The legacy signing route cannot be used to bypass it.
    for who in ("s2", "tb", "s1"):
        assert client.post("/v1/files/sign-download", json={"path": row.object_path}, headers=w.h[who]).status_code == 403

    # A signed URL is bound to its object: re-pointing it at another path is refused by storage.
    other = client.post(f"{C}/my/assignments/{a['id']}/submit", files={"file": ("mine.png", b"\x89PNG\r\n\x1a\n" + os.urandom(32), "image/png")}, headers=w.h["s2"])
    assert other.status_code == 200
    s2_path = session.get(models.SubmissionAttachment, other.json()["attachment"]["id"]).object_path
    signed = client.post(f"{C}/attachments/{att['id']}/download", headers=w.h["s1"]).json()["download_url"]
    tampered = signed.replace(row.object_path, s2_path)
    assert tampered != signed and httpx.get(tampered).status_code in (400, 401, 403)

    # Private bucket: no anonymous / public access.
    assert httpx.get(f"{URL}/storage/v1/object/public/{BUCKET}/{row.object_path}").status_code in (400, 401, 403, 404)
    assert httpx.get(f"{URL}/storage/v1/object/{BUCKET}/{row.object_path}").status_code in (400, 401, 403)

    # Existing objects are never overwritten.
    with pytest.raises(storage.StorageError):
        storage.upload_object(row.object_path, b"%PDF-overwrite", "application/pdf")
    assert _get_object(live, row.object_path).content == body


def test_live_validation_size_limit_and_cleanup(client, world, on, live, monkeypatch):
    w = world
    a = _assignment(client, w.h["ta"], w)
    url = f"{C}/my/assignments/{a['id']}/submit"
    prefix = f"{w.a.id}/submission/{w.s1.id}"
    before = _list(live, prefix)
    # MIME / extension / content-signature rejections store nothing.
    for name, data, ctype in (
        ("run.exe", b"MZ\x90\x00", "application/octet-stream"),
        ("fake.pdf", b"MZ\x90\x00 not a pdf", "application/pdf"),
        ("a.pdf", PDF, "image/png"),
        ("notes.txt", b"bin\x00ary", "text/plain"),
    ):
        assert client.post(url, files={"file": (name, data, ctype)}, headers=w.h["s1"]).status_code == 415, name
    # Server-side size limit.
    monkeypatch.setattr(settings, "CLASSROOM_ATTACHMENT_MAX_BYTES", 1024)
    assert client.post(url, files={"file": ("big.pdf", PDF + b"0" * 2048, "application/pdf")}, headers=w.h["s1"]).status_code == 413
    assert _list(live, prefix) == before
    ok = client.post(url, files={"file": ("small.pdf", PDF + b"0" * 100, "application/pdf")}, headers=w.h["s1"])
    assert ok.status_code == 200
    after_ok = _list(live, prefix)
    assert len(after_ok) == len(before) + 1

    # Failure cleanup: the DB write fails after the real upload -> object removed.
    from app.services import classroom as svc

    class Boom(Exception):
        pass

    def _explode(*args, **kwargs):
        raise Boom("db down")

    monkeypatch.setattr(svc, "SubmissionAttachment", _explode)
    with pytest.raises(Boom):
        client.post(url, files={"file": ("lost.pdf", PDF + b"1" * 50, "application/pdf")}, headers=w.h["s1"])
    assert _list(live, prefix) == after_ok  # no orphan left behind
