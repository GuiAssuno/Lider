"""Rotas de historico de partidas do time: sincronizacao, listagem paginada e detalhe."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database
from app.deps import AuthenticatedUser, get_current_user, get_db, get_riot_client
from app.services import match_service
from app.services.riot_client import RiotClient

router = APIRouter(prefix="/teams/{team_id}", tags=["Partidas"])


@router.post("/sync")
async def sync_team_history(
    team_id: str,
    season: str = Query(default=""),
    deep: bool = Query(default=False),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
) -> dict[str, Any]:
    return await match_service.sync_team_matches(
        db,
        riot_client,
        user_id=user.id,
        raw_team_id=team_id,
        season=season,
        deep=deep,
    )


@router.get("/matches")
async def list_matches(
    team_id: str,
    limit: int = Query(default=20, ge=1, le=20),
    offset: int = Query(default=0, ge=0),
    season: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await match_service.list_team_matches(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        limit=limit,
        offset=offset,
        season=season,
    )


@router.get("/summary")
async def get_summary(
    team_id: str,
    season: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await match_service.get_team_summary(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        season=season,
    )


@router.get("/matches/{match_id}")
async def get_match_detail(
    team_id: str,
    match_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
) -> dict[str, Any]:
    return await match_service.get_team_match_detail(
        db,
        riot_client,
        user_id=user.id,
        raw_team_id=team_id,
        match_id=match_id,
    )
