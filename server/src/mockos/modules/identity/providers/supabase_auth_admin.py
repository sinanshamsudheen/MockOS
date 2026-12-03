"""Supabase auth admin: deletes the auth user (service role key). App rows cascade in Postgres."""

from __future__ import annotations

from supabase import AsyncClient

from mockos.shared.types import UserId


class SupabaseAuthAdmin:
    def __init__(self, client: AsyncClient) -> None:
        self._client = client

    async def delete_user(self, user_id: UserId) -> None:
        await self._client.auth.admin.delete_user(str(user_id))
