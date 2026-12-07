"""Rotas CRUD de times do usuário autenticado e upload do logo (Etapa 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.config import Settings
from app.db import Database
from app.deps import (
    AuthenticatedUser,
    get_current_user,
    get_db,
    get_logo_storage,
    get_riot_client,
    get_settings,
)
from app.errors import AppError
from app.schemas import (
    AthleteAccountsSaveRequest,
    DeleteTeamResponse,
    LogoUploadResponse,
    TeamResponse,
    TeamSaveRequest,
    TeamsListResponse,
)
from app.services import team_service
from app.services.logo_service import process_logo
from app.services.riot_client import RiotClient
from app.services.storage_service import LocalLogoStorage

router = APIRouter(prefix="/teams", tags=["Times"])

_READ_CHUNK = 64 * 1024


@router.get("", response_model=TeamsListResponse)
async def list_teams(
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    storage: LocalLogoStorage = Depends(get_logo_storage),
    riot_client: RiotClient = Depends(get_riot_client),
) -> TeamsListResponse:
    return await team_service.list_teams(db, storage, riot_client=riot_client, user_id=user.id)


@router.post("", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    body: TeamSaveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
) -> TeamResponse:
    team = await team_service.create_team(
        db,
        riot_client,
        user_id=user.id,
        payload=body,
    )
    return TeamResponse(team=team)


@router.put("/{team_id}", response_model=TeamResponse)
async def update_team(
    team_id: str,
    body: TeamSaveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
    storage: LocalLogoStorage = Depends(get_logo_storage),
) -> TeamResponse:
    team = await team_service.update_team(
        db,
        riot_client,
        storage,
        user_id=user.id,
        raw_team_id=team_id,
        payload=body,
    )
    return TeamResponse(team=team)


@router.delete("/{team_id}", response_model=DeleteTeamResponse)
async def delete_team(
    team_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    storage: LocalLogoStorage = Depends(get_logo_storage),
) -> DeleteTeamResponse:
    return await team_service.delete_team(
        db,
        storage,
        user_id=user.id,
        raw_team_id=team_id,
    )


@router.put("/{team_id}/players/{player_id}/accounts")
async def update_athlete_accounts(
    team_id: str,
    player_id: str,
    body: AthleteAccountsSaveRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    riot_client: RiotClient = Depends(get_riot_client),
    storage: LocalLogoStorage = Depends(get_logo_storage),
) -> dict[str, object]:
    return await team_service.save_athlete_accounts(
        db,
        riot_client,
        storage,
        user_id=user.id,
        raw_team_id=team_id,
        current_player_id=player_id,
        payload=body,
    )


@router.post("/{team_id}/logo", response_model=LogoUploadResponse)
async def upload_team_logo(
    team_id: str,
    request: Request,
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: LocalLogoStorage = Depends(get_logo_storage),
) -> LogoUploadResponse:
    # 1) Posse do time antes de qualquer trabalho caro.
    owned_team_id = await team_service.ensure_team_owned(
        db, user_id=user.id, raw_team_id=team_id
    )

    # 2) Limite de envios por usuário.
    if not request.app.state.logo_limiter.allow(user.id):
        raise AppError(429, "Muitos envios de logo. Tente novamente mais tarde.")

    # 3) Leitura com teto: para de ler ao passar do limite.
    max_bytes = settings.logo_max_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_READ_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(413, f"A imagem excede o limite de {max_bytes // (1024 * 1024)} MB.")
        chunks.append(chunk)
    await file.close()
    data = b"".join(chunks)

    # 4) Validação real + recodificação fora do event loop (Pillow é CPU-bound).
    webp_bytes = await run_in_threadpool(process_logo, data, size_px=settings.logo_size_px)

    # 5) Grava arquivo novo -> atualiza banco -> apaga o antigo.
    new_key = await run_in_threadpool(storage.save, webp_bytes)
    public_url = await team_service.replace_team_logo(
        db,
        storage,
        user_id=user.id,
        team_id=owned_team_id,
        new_key=new_key,
    )
    return LogoUploadResponse(teamId=str(owned_team_id), logoPath=public_url)
