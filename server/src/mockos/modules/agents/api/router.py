"""agents exposes no HTTP routes (personas/prompts are internal)."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["agents"])
