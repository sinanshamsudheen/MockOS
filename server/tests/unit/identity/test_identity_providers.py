"""identity provider adapters against stub Supabase clients (no network).

Checks the call shapes used against supabase-py's async API: storage ``from_(bucket)``
``upload`` / ``remove`` and ``auth.admin.delete_user``. FR-ACC-4 storage, FR-ACC-5 deletion.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

if TYPE_CHECKING:
    from supabase import AsyncClient

from mockos.modules.identity.providers.supabase_auth_admin import SupabaseAuthAdmin
from mockos.modules.identity.providers.supabase_storage import SupabaseResumeStorage
from mockos.shared.types import UserId


class _Bucket:
    def __init__(self, calls: list[tuple[str, Any]]) -> None:
        self._calls = calls

    async def upload(self, path: str, data: bytes, options: dict[str, str]) -> None:
        self._calls.append(("upload", (path, data, options)))

    async def remove(self, paths: list[str]) -> None:
        self._calls.append(("remove", paths))


class _Storage:
    def __init__(self, calls: list[tuple[str, Any]]) -> None:
        self.calls = calls

    def from_(self, bucket: str) -> _Bucket:
        self.calls.append(("bucket", bucket))
        return _Bucket(self.calls)


class _AdminAPI:
    def __init__(self, calls: list[tuple[str, Any]]) -> None:
        self._calls = calls

    async def delete_user(self, user_id: str) -> None:
        self._calls.append(("delete_user", user_id))


class _Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.storage = _Storage(self.calls)
        self.auth = type("Auth", (), {"admin": _AdminAPI(self.calls)})()


async def test_fr_acc_4_storage_uploads_pdf_to_private_bucket_without_overwrite() -> None:
    client = _Client()
    storage = SupabaseResumeStorage(cast("AsyncClient", client), "resumes")
    await storage.upload("user/resume.pdf", b"%PDF-1.4")
    assert client.calls == [
        ("bucket", "resumes"),
        (
            "upload",
            (
                "user/resume.pdf",
                b"%PDF-1.4",
                {"content-type": "application/pdf", "x-upsert": "false"},
            ),
        ),
    ]


async def test_fr_acc_5_storage_removes_paths_and_skips_empty_lists() -> None:
    client = _Client()
    storage = SupabaseResumeStorage(cast("AsyncClient", client), "resumes")
    await storage.remove([])
    await storage.remove(["a/1.pdf", "a/2.pdf"])
    assert client.calls == [("bucket", "resumes"), ("remove", ["a/1.pdf", "a/2.pdf"])]


async def test_fr_acc_5_auth_admin_deletes_user_by_string_id() -> None:
    client = _Client()
    user = UserId(uuid4())
    await SupabaseAuthAdmin(cast("AsyncClient", client)).delete_user(user)
    assert client.calls == [("delete_user", str(user))]
