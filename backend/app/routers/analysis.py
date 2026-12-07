"""Rotas de estatisticas consolidadas por temporada do time e dos jogadores."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database
from app.deps import AuthenticatedUser, get_current_user, get_db
from app.services import analysis_service

router = APIRouter(prefix="/teams/{team_id}", tags=["Análise e Estatísticas"])


@router.get("/analysis")
async def get_team_analysis(
    team_id: str,
    season: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await analysis_service.get_team_analysis(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        season=season,
    )


@router.get("/players/{player_id}/stats")
async def get_member_stats(
    team_id: str,
    player_id: str,
    season: str = Query(default=""),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await analysis_service.get_player_stats(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        player_id=player_id,
        season=season,
    )
