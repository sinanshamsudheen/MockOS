"""Resume files in a private Supabase Storage bucket, via supabase-py's async storage client."""

from __future__ import annotations

from supabase import AsyncClient


class SupabaseResumeStorage:
    def __init__(self, client: AsyncClient, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def upload(self, path: str, data: bytes) -> None:
        await self._client.storage.from_(self._bucket).upload(
            path, data, {"content-type": "application/pdf", "x-upsert": "false"}
        )

    async def remove(self, paths: list[str]) -> None:
        if paths:
            await self._client.storage.from_(self._bucket).remove(paths)
