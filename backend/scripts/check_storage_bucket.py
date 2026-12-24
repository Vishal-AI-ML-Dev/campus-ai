"""Read-only check of the Storage bucket: private, and with a size limit.

    uv run python -m scripts.check_storage_bucket

Uses the configured Supabase settings. Prints the bucket's privacy and limits
only - never a key or URL - and changes nothing. Exit 0 = safe, 1 = not.
"""

import storage
from app.routers.files import MAX_UPLOAD_BYTES


def problems(bucket: dict) -> list[str]:
    found = []
    if bucket.get("public") is not False:
        found.append("the bucket is not private")
    limit = bucket.get("file_size_limit")
    if not limit:
        found.append("no file size limit is set on the bucket")
    elif int(limit) > MAX_UPLOAD_BYTES:
        found.append(f"the bucket limit is above {MAX_UPLOAD_BYTES} bytes")
    return found


def main() -> int:
    try:
        bucket = storage.bucket_settings()
    except storage.StorageError as exc:
        print(f"could not check the bucket: {exc}")
        return 1
    print(f"private: {bucket['public'] is False}")
    print(f"file size limit: {bucket['file_size_limit'] or 'none'}")
    print(f"allowed types: {bucket['allowed_mime_types'] or 'any'}")
    found = problems(bucket)
    for p in found:
        print(f"PROBLEM: {p}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
