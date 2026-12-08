"""Rotas HTTP reais da aba Treino (análise individual Micro/Macro Play e coaching)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database
from app.deps import AuthenticatedUser, get_current_user, get_db, get_riot_client
from app.services import training_service
from app.services.riot_client import RiotClient

router = APIRouter(prefix="/teams", tags=["Treino"])


@router.get("/{team_id}/training")
async def get_team_training(
    team_id: str,
    player_id: str = Query(default="", description="PUUID do atleta escolhido para análise individual"),
    season: str = Query(default="", description="Temporada (ex.: '2026' ou 'all')"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
) -> dict[str, Any]:
    return await training_service.get_training_report(
        db,
        user_id=user.id,
        raw_team_id=team_id,
        player_id=player_id,
        season=season,
    )


@router.post("/{team_id}/training/athletes/{player_id}/sync")
async def sync_athlete_training(
    team_id: str,
    player_id: str,
    season: str = Query(default="", description="Temporada (ex.: '2026' ou 'all')"),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
) -> dict[str, Any]:
    return await training_service.sync_athlete_history_for_training(
        db,
        riot_client,
        user_id=user.id,
        raw_team_id=team_id,
        player_id=player_id,
        season=season,
    )
