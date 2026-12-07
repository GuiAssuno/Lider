"""Rotas HTTP reais do Draft Inteligente (Catálogo + Análise em tempo real)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.db import Database
from app.deps import AuthenticatedUser, get_current_user, get_db
from app.services import draft_engine

router = APIRouter(tags=["Draft"])


class DraftSideIn(BaseModel):
    bans: list[str] = Field(default_factory=list)
    picks: list[str] = Field(default_factory=list)


class DraftAnalyzeRequest(BaseModel):
    seq: int = 0
    ally: DraftSideIn = Field(default_factory=DraftSideIn)
    enemy: DraftSideIn = Field(default_factory=DraftSideIn)


@router.get("/draft/catalog")
async def get_draft_catalog(
    team_id: str = Query(default="", description="ID opcional do time para enriquecer arquétipos e matchups"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await draft_engine.get_draft_catalog(db, user_id=user.id, raw_team_id=team_id)


@router.post("/teams/{team_id}/draft/analyze")
async def analyze_team_draft(
    team_id: str,
    body: DraftAnalyzeRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await draft_engine.analyze_team_draft(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        draft_payload=body.model_dump(),
    )
