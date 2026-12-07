"""Servicos de CRUD de times, membros e time ativo com isolamento estrito por dono."""

from __future__ import annotations

import json

import asyncpg

from app.db import Database
from app.errors import AppError
from app.schemas import (
    ActiveTeamResponse,
    AltAccountIn,
    AltAccountOut,
    AthleteAccountsSaveRequest,
    DeleteTeamResponse,
    TeamMemberIn,
    TeamMemberOut,
    TeamOut,
    TeamSaveRequest,
    TeamsListResponse,
)
from app.services.riot_client import RiotAccount, RiotClient
from app.services.storage_service import LocalLogoStorage

_TEAM_NOT_FOUND_MSG = "Time não encontrado."
_MIN_MEMBERS_MSG = "Um time precisa de pelo menos 2 jogadores distintos."


def _parse_team_id(raw_id: str) -> int:
    try:
        value = int(raw_id)
    except (TypeError, ValueError) as exc:
        raise AppError(404, _TEAM_NOT_FOUND_MSG) from exc
    if value <= 0:
        raise AppError(404, _TEAM_NOT_FOUND_MSG)
    return value


def _record_to_team_out(
    row: asyncpg.Record,
    storage: LocalLogoStorage,
    alts_by_principal: dict[str, list[AltAccountOut]] | None = None,
) -> TeamOut:
    raw_members = row["members"]
    if isinstance(raw_members, str):
        members_list = json.loads(raw_members)
    else:
        members_list = list(raw_members or [])

    alt_map = alts_by_principal or {}
    return TeamOut(
        id=str(row["id"]),
        name=row["name"],
        tag=row["tag"],
        logoPath=storage.public_url(row["logoPath"]) if storage else (row["logoPath"] or ""),
        members=[
            TeamMemberOut(
                id=str(m["id"]),
                nick=m["nick"],
                tag=m["tag"],
                role=str(m.get("role") or ""),
                rank=str(m.get("rank") or ""),
                iconUrl=str(m.get("iconUrl") or ""),
                level=max(1, int(m.get("level") or 1)),
                altAccounts=alt_map.get(str(m["id"]), []),
            )
            for m in members_list
        ],
    )


async def refresh_athletes_live_identity(
    db: Database,
    riot_client: RiotClient | None,
    puuid_regions: list[tuple[str, str]],
    *,
    force: bool = False,
) -> bool:
    """Atualiza Nick#Tag, ícone atual, nível e maior elo diretamente pelo PUUID na Riot API.

    Retorna True se algum atleta teve nick/tag/ícone/elo alterado (para invalidar caches).
    """
    if riot_client is None or riot_client.mode != "real" or not puuid_regions:
        return False

    puuids = list(dict.fromkeys(u for u, _r in puuid_regions if u and not u.startswith("fake_")))
    if not puuids:
        return False

    rows = await db.fetch(
        """
        SELECT puuid, nick, tag, regiao, icone_url, elo_maior,
               identidade_oficial, identidade_sincronizada_em
        FROM atletas
        WHERE puuid = ANY($1::varchar[])
        """,
        puuids,
    )
    region_by_uid = {u: (r or "BR") for u, r in puuid_regions}
    stale_pairs: list[tuple[str, str]] = []
    from datetime import datetime, timedelta, timezone

    now_utc = datetime.now(timezone.utc)
    ttl = timedelta(minutes=2 if force else 15)
    old_snapshot: dict[str, tuple[str, str, str, str]] = {}

    for r in rows:
        uid = str(r["puuid"])
        old_snapshot[uid] = (
            str(r["nick"] or ""),
            str(r["tag"] or ""),
            str(r["icone_url"] or ""),
            str(r["elo_maior"] or ""),
        )
        synced_at = r["identidade_sincronizada_em"]
        needs_refresh = (
            not bool(r["identidade_oficial"])
            or not r["icone_url"]
            or synced_at is None
            or (now_utc - synced_at) >= ttl
        )
        if needs_refresh:
            stale_pairs.append((uid, str(r["regiao"] or region_by_uid.get(uid, "BR"))))

    if not stale_pairs:
        return False

    refreshed = await riot_client.refresh_identities_batch(stale_pairs, max_concurrency=4)
    if not refreshed:
        return False

    changed_puuids: list[str] = []
    async with db.transaction() as conn:
        for uid, acc in refreshed.items():
            await conn.execute(
                """
                UPDATE atletas
                SET nick = $2,
                    tag = $3,
                    regiao = $4,
                    nivel = GREATEST(1, $5),
                    elo_maior = CASE WHEN $6 <> '' THEN $6 ELSE elo_maior END,
                    icone_url = CASE WHEN $7 <> '' THEN $7 ELSE icone_url END,
                    identidade_oficial = TRUE,
                    identidade_sincronizada_em = NOW(),
                    atualizado_em = NOW()
                WHERE puuid = $1
                """,
                uid,
                acc.nick[:64],
                acc.tag[:16],
                acc.region,
                acc.level,
                acc.highest_rank,
                acc.icon_url,
            )
            prev = old_snapshot.get(uid)
            if prev != (acc.nick[:64], acc.tag[:16], acc.icon_url, acc.highest_rank or (prev[3] if prev else "")):
                changed_puuids.append(uid)

        if changed_puuids:
            # Invalida cache consolidado dos times desses atletas para regerar sinergias/recordes com o nick novo
            await conn.execute(
                """
                DELETE FROM estatisticas_time_temporada
                WHERE time_id IN (
                    SELECT DISTINCT time_id FROM time_membros WHERE atleta_puuid = ANY($1::varchar[])
                )
                """,
                changed_puuids,
            )

    return bool(changed_puuids)


async def _get_user_default_region(db: Database, user_id: int) -> str:
    region = await db.fetchval(
        """
        SELECT a.regiao
        FROM usuarios u
        JOIN atletas a ON a.puuid = u.atleta_puuid
        WHERE u.id = $1
        """,
        user_id,
    )
    return str(region) if region else "BR"


async def _resolve_single_account(
    riot_client: RiotClient,
    *,
    nick: str,
    tag: str,
    fallback_puuid: str | None,
    default_region: str,
) -> RiotAccount:
    try:
        return await riot_client.resolve_account(nick, tag, default_region)
    except AppError as exc:
        if exc.status_code == 404 and fallback_puuid and not fallback_puuid.startswith("fake_"):
            by_id = await riot_client.resolve_by_puuid(fallback_puuid, default_region)
            if by_id is not None:
                return by_id
        raise


async def _upsert_athlete_conn(conn: asyncpg.Connection, account: RiotAccount) -> None:
    await conn.execute(
        """
        INSERT INTO atletas (
            puuid, nick, tag, regiao, nivel, elo_maior, icone_url,
            identidade_oficial, identidade_sincronizada_em
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, TRUE, NOW())
        ON CONFLICT (puuid) DO UPDATE SET
            nick = EXCLUDED.nick,
            tag = EXCLUDED.tag,
            nivel = GREATEST(1, EXCLUDED.nivel),
            elo_maior = CASE WHEN EXCLUDED.elo_maior <> '' THEN EXCLUDED.elo_maior ELSE atletas.elo_maior END,
            icone_url = CASE WHEN EXCLUDED.icone_url <> '' THEN EXCLUDED.icone_url ELSE atletas.icone_url END,
            identidade_oficial = TRUE,
            identidade_sincronizada_em = NOW(),
            atualizado_em = NOW()
        """,
        account.puuid,
        account.nick,
        account.tag,
        account.region,
        account.level,
        account.highest_rank,
        account.icon_url,
    )


async def _load_user_alt_accounts(
    db: Database,
    user_id: int,
) -> dict[str, list[AltAccountOut]]:
    rows = await db.fetch(
        """
        SELECT acs.principal_puuid,
               a.puuid,
               a.nick,
               a.tag,
               a.elo_maior,
               a.icone_url,
               a.nivel
        FROM atleta_contas_secundarias acs
        JOIN atletas a ON a.puuid = acs.secundaria_puuid
        WHERE acs.usuario_id = $1
        ORDER BY acs.criado_em ASC, a.nick ASC
        """,
        user_id,
    )
    out: dict[str, list[AltAccountOut]] = {}
    for r in rows:
        p_uid = str(r["principal_puuid"])
        out.setdefault(p_uid, []).append(
            AltAccountOut(
                id=str(r["puuid"]),
                nick=str(r["nick"] or ""),
                tag=str(r["tag"] or ""),
                rank=str(r["elo_maior"] or ""),
                iconUrl=str(r["icone_url"] or ""),
                level=max(1, int(r["nivel"] or 1)),
            )
        )
    return out


async def _resolve_distinct_members(
    riot_client: RiotClient,
    members_in: list[TeamMemberIn],
    default_region: str,
) -> list[tuple[RiotAccount, str, list[RiotAccount] | None]]:
    # 1) Remove duplicados por nick#tag preservando a ordem informada.
    seen_nick_tag: set[tuple[str, str]] = set()
    unique_inputs: list[TeamMemberIn] = []
    for member in members_in:
        key = (member.nick.lower(), member.tag.lower())
        if key in seen_nick_tag:
            continue
        seen_nick_tag.add(key)
        unique_inputs.append(member)

    if len(unique_inputs) < 2:
        raise AppError(422, _MIN_MEMBERS_MSG)

    # 2) Resolve conta principal e eventuais contas secundarias de cada atleta.
    resolved: list[tuple[RiotAccount, str, list[RiotAccount] | None]] = []
    seen_primary_puuids: set[str] = set()
    owner_by_puuid: dict[str, str] = {}

    for member in unique_inputs:
        account = await _resolve_single_account(
            riot_client,
            nick=member.nick,
            tag=member.tag,
            fallback_puuid=member.id,
            default_region=default_region,
        )
        if account.puuid in seen_primary_puuids:
            continue
        if account.puuid in owner_by_puuid:
            raise AppError(
                422,
                f"A conta {account.nick}#{account.tag} já está vinculada como conta secundária de outro atleta deste time.",
            )
        seen_primary_puuids.add(account.puuid)
        owner_by_puuid[account.puuid] = account.puuid

        resolved_alts: list[RiotAccount] | None = None
        if member.altAccounts is not None:
            resolved_alts = []
            seen_local_alts: set[str] = {account.puuid}
            for alt_in in member.altAccounts:
                alt_acc = await _resolve_single_account(
                    riot_client,
                    nick=alt_in.nick,
                    tag=alt_in.tag,
                    fallback_puuid=alt_in.id,
                    default_region=default_region,
                )
                if alt_acc.puuid in seen_local_alts:
                    continue
                if alt_acc.puuid in owner_by_puuid and owner_by_puuid[alt_acc.puuid] != account.puuid:
                    raise AppError(
                        422,
                        f"A conta secundária {alt_acc.nick}#{alt_acc.tag} já pertence a outro jogador deste time.",
                    )
                seen_local_alts.add(alt_acc.puuid)
                owner_by_puuid[alt_acc.puuid] = account.puuid
                resolved_alts.append(alt_acc)

        resolved.append((account, member.role, resolved_alts))

    if len(resolved) < 2:
        raise AppError(422, _MIN_MEMBERS_MSG)

    return resolved


async def _upsert_team_members(
    conn: asyncpg.Connection,
    *,
    user_id: int,
    team_id: int,
    members: list[tuple[RiotAccount, str, list[RiotAccount] | None]],
) -> bool:
    """Grava membros e contas secundarias. Retorna True se houve mudanca em contas secundarias."""
    alts_touched = False
    for order_idx, (account, role, resolved_alts) in enumerate(members):
        await _upsert_athlete_conn(conn, account)
        await conn.execute(
            """
            INSERT INTO time_membros (time_id, atleta_puuid, ordem, rota)
            VALUES ($1, $2, $3, $4)
            """,
            team_id,
            account.puuid,
            order_idx,
            role,
        )

        if resolved_alts is not None:
            alts_touched = True
            # Se esta conta principal antes era secundaria de si mesmo (ex.: trocou conta principal), limpa!
            await conn.execute(
                "DELETE FROM atleta_contas_secundarias WHERE usuario_id = $1 AND secundaria_puuid = $2",
                user_id,
                account.puuid,
            )
            await conn.execute(
                "DELETE FROM atleta_contas_secundarias WHERE usuario_id = $1 AND principal_puuid = $2",
                user_id,
                account.puuid,
            )
            for alt_acc in resolved_alts:
                await _upsert_athlete_conn(conn, alt_acc)
                await conn.execute(
                    """
                    INSERT INTO atleta_contas_secundarias (usuario_id, principal_puuid, secundaria_puuid)
                    VALUES ($1, $2, $3)
                    ON CONFLICT (usuario_id, secundaria_puuid) DO UPDATE SET
                        principal_puuid = EXCLUDED.principal_puuid
                    """,
                    user_id,
                    account.puuid,
                    alt_acc.puuid,
                )

    # Invalida o cache da temporada do time editado para refletir imediatamente novos nicks/membros
    await conn.execute("DELETE FROM estatisticas_time_temporada WHERE time_id = $1", team_id)
    return alts_touched


async def list_teams(
    db: Database,
    storage: LocalLogoStorage,
    *,
    riot_client: RiotClient | None = None,
    user_id: int,
) -> TeamsListResponse:
    if riot_client is not None and riot_client.mode == "real":
        member_rows = await db.fetch(
            """
            SELECT DISTINCT a.puuid, a.regiao
            FROM atletas a
            WHERE a.puuid IN (
                SELECT m.atleta_puuid FROM times t JOIN time_membros m ON m.time_id = t.id WHERE t.dono_usuario_id = $1
                UNION
                SELECT acs.secundaria_puuid FROM atleta_contas_secundarias acs WHERE acs.usuario_id = $1
            )
            """,
            user_id,
        )
        if member_rows:
            await refresh_athletes_live_identity(
                db,
                riot_client,
                [(str(r["puuid"]), str(r["regiao"] or "BR")) for r in member_rows],
                force=False,
            )

    rows = await db.fetch(
        """
        SELECT t.id,
               t.nome AS name,
               t.sigla AS tag,
               t.logo_url AS "logoPath",
               COALESCE(
                   json_agg(
                       json_build_object(
                           'id', a.puuid,
                           'nick', a.nick,
                           'tag', a.tag,
                           'role', m.rota,
                           'rank', a.elo_maior,
                           'iconUrl', a.icone_url,
                           'level', a.nivel
                       )
                       ORDER BY m.ordem ASC
                   ) FILTER (WHERE a.puuid IS NOT NULL),
                   '[]'::json
               ) AS members
        FROM times t
        LEFT JOIN time_membros m ON m.time_id = t.id
        LEFT JOIN atletas a ON a.puuid = m.atleta_puuid
        WHERE t.dono_usuario_id = $1
        GROUP BY t.id
        ORDER BY t.id ASC
        """,
        user_id,
    )
    alts_by_principal = await _load_user_alt_accounts(db, user_id)
    active_team_id = await db.fetchval(
        "SELECT time_ativo_id FROM usuarios WHERE id = $1",
        user_id,
    )
    teams = [_record_to_team_out(r, storage, alts_by_principal) for r in rows]
    return TeamsListResponse(
        teams=teams,
        activeTeamId=str(active_team_id) if active_team_id is not None else "",
    )


async def create_team(
    db: Database,
    riot_client: RiotClient,
    *,
    user_id: int,
    payload: TeamSaveRequest,
) -> TeamOut:
    from app.services import match_service

    default_region = await _get_user_default_region(db, user_id)
    accounts = await _resolve_distinct_members(riot_client, payload.members, default_region)

    async with db.transaction() as conn:
        team_row = await conn.fetchrow(
            """
            INSERT INTO times (dono_usuario_id, nome, sigla, logo_url)
            VALUES ($1, $2, $3, '')
            RETURNING id, nome, sigla, logo_url
            """,
            user_id,
            payload.name,
            payload.tag,
        )
        team_id = int(team_row["id"])
        await _upsert_team_members(conn, user_id=user_id, team_id=team_id, members=accounts)

        await conn.execute(
            """
            UPDATE usuarios
            SET time_ativo_id = $1, atualizado_em = NOW()
            WHERE id = $2 AND time_ativo_id IS NULL
            """,
            team_id,
            user_id,
        )

    await match_service.reconcile_team_matches_for_roster(db, team_id=team_id)
    alts_map = await _load_user_alt_accounts(db, user_id)

    return TeamOut(
        id=str(team_id),
        name=team_row["nome"],
        tag=team_row["sigla"],
        logoPath=team_row["logo_url"] or "",
        members=[
            TeamMemberOut(
                id=a.puuid,
                nick=a.nick,
                tag=a.tag,
                role=role,
                rank=a.highest_rank,
                iconUrl=a.icon_url,
                level=a.level,
                altAccounts=alts_map.get(a.puuid, []),
            )
            for a, role, _alts in accounts
        ],
    )


async def update_team(
    db: Database,
    riot_client: RiotClient,
    storage: LocalLogoStorage,
    *,
    user_id: int,
    raw_team_id: str,
    payload: TeamSaveRequest,
) -> TeamOut:
    from app.services import match_service

    team_id = _parse_team_id(raw_team_id)
    default_region = await _get_user_default_region(db, user_id)
    accounts = await _resolve_distinct_members(riot_client, payload.members, default_region)

    async with db.transaction() as conn:
        existing = await conn.fetchrow(
            """
            SELECT id, logo_url
            FROM times
            WHERE id = $1 AND dono_usuario_id = $2
            FOR UPDATE
            """,
            team_id,
            user_id,
        )
        if existing is None:
            raise AppError(404, _TEAM_NOT_FOUND_MSG)

        updated = await conn.fetchrow(
            """
            UPDATE times
            SET nome = $1, sigla = $2, atualizado_em = NOW()
            WHERE id = $3 AND dono_usuario_id = $4
            RETURNING id, nome, sigla, logo_url
            """,
            payload.name,
            payload.tag,
            team_id,
            user_id,
        )
        await conn.execute("DELETE FROM time_membros WHERE time_id = $1", team_id)
        await _upsert_team_members(conn, user_id=user_id, team_id=team_id, members=accounts)

    await match_service.reconcile_team_matches_for_roster(db, team_id=team_id)
    alts_map = await _load_user_alt_accounts(db, user_id)

    return TeamOut(
        id=str(updated["id"]),
        name=updated["nome"],
        tag=updated["sigla"],
        logoPath=storage.public_url(updated["logo_url"]),
        members=[
            TeamMemberOut(
                id=a.puuid,
                nick=a.nick,
                tag=a.tag,
                role=role,
                rank=a.highest_rank,
                iconUrl=a.icon_url,
                level=a.level,
                altAccounts=alts_map.get(a.puuid, []),
            )
            for a, role, _alts in accounts
        ],
    )


async def save_athlete_accounts(
    db: Database,
    riot_client: RiotClient,
    storage: LocalLogoStorage,
    *,
    user_id: int,
    raw_team_id: str,
    current_player_id: str,
    payload: AthleteAccountsSaveRequest,
) -> dict[str, object]:
    """Atualiza a Conta Principal e as Contas Secundarias de um atleta especifico."""
    from app.services import match_service

    team_id = await ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    old_puuid = current_player_id.strip()
    in_team = await db.fetchval(
        "SELECT 1 FROM time_membros WHERE time_id = $1 AND atleta_puuid = $2",
        team_id,
        old_puuid,
    )
    if in_team is None:
        raise AppError(404, "Atleta não encontrado neste time.")

    default_region = await _get_user_default_region(db, user_id)
    primary_acc = await _resolve_single_account(
        riot_client,
        nick=payload.primary.nick,
        tag=payload.primary.tag,
        fallback_puuid=payload.primary.id or old_puuid,
        default_region=default_region,
    )

    resolved_alts: list[RiotAccount] = []
    seen_local = {primary_acc.puuid}
    for alt_in in payload.altAccounts:
        alt_acc = await _resolve_single_account(
            riot_client,
            nick=alt_in.nick,
            tag=alt_in.tag,
            fallback_puuid=alt_in.id,
            default_region=default_region,
        )
        if alt_acc.puuid not in seen_local:
            seen_local.add(alt_acc.puuid)
            resolved_alts.append(alt_acc)

    # Verifica se alguma dessas contas pertence a OUTRO atleta nos times do usuario
    other_member_rows = await db.fetch(
        """
        SELECT DISTINCT m.atleta_puuid AS uid
        FROM times t
        JOIN time_membros m ON m.time_id = t.id
        WHERE t.dono_usuario_id = $1 AND m.atleta_puuid <> $2
        UNION
        SELECT DISTINCT acs.secundaria_puuid AS uid
        FROM atleta_contas_secundarias acs
        WHERE acs.usuario_id = $1 AND acs.principal_puuid <> $2
        """,
        user_id,
        old_puuid,
    )
    forbidden_uids = {str(r["uid"]) for r in other_member_rows}
    for candidate in [primary_acc, *resolved_alts]:
        if candidate.puuid in forbidden_uids:
            raise AppError(
                422,
                f"A conta {candidate.nick}#{candidate.tag} já está vinculada a outro atleta.",
            )

    affected_team_rows = await db.fetch(
        """
        SELECT DISTINCT m.time_id
        FROM time_membros m
        JOIN times t ON t.id = m.time_id
        WHERE t.dono_usuario_id = $1 AND m.atleta_puuid = $2
        """,
        user_id,
        old_puuid,
    )
    affected_team_ids = [int(r["time_id"]) for r in affected_team_rows] or [team_id]

    async with db.transaction() as conn:
        await _upsert_athlete_conn(conn, primary_acc)
        for alt_acc in resolved_alts:
            await _upsert_athlete_conn(conn, alt_acc)

        if primary_acc.puuid != old_puuid:
            # Migra o atleta nos times do usuario para o novo PUUID principal!
            await conn.execute(
                """
                UPDATE time_membros m
                SET atleta_puuid = $1
                FROM times t
                WHERE t.id = m.time_id
                  AND t.dono_usuario_id = $2
                  AND m.atleta_puuid = $3
                """,
                primary_acc.puuid,
                user_id,
                old_puuid,
            )

        await conn.execute(
            """
            DELETE FROM atleta_contas_secundarias
            WHERE usuario_id = $1
              AND (principal_puuid = $2 OR principal_puuid = $3 OR secundaria_puuid = $3)
            """,
            user_id,
            old_puuid,
            primary_acc.puuid,
        )
        for alt_acc in resolved_alts:
            await conn.execute(
                """
                INSERT INTO atleta_contas_secundarias (usuario_id, principal_puuid, secundaria_puuid)
                VALUES ($1, $2, $3)
                ON CONFLICT (usuario_id, secundaria_puuid) DO UPDATE SET
                    principal_puuid = EXCLUDED.principal_puuid
                """,
                user_id,
                primary_acc.puuid,
                alt_acc.puuid,
            )

        await conn.execute(
            "DELETE FROM estatisticas_time_temporada WHERE time_id = ANY($1::bigint[])",
            affected_team_ids,
        )

    for tid in affected_team_ids:
        await match_service.reconcile_team_matches_for_roster(db, team_id=tid)

    teams_resp = await list_teams(db, storage, riot_client=None, user_id=user_id)
    updated_team = next((t for t in teams_resp.teams if t.id == str(team_id)), None)
    return {
        "team": updated_team.model_dump() if updated_team else {},
        "playerId": primary_acc.puuid,
    }


async def delete_team(
    db: Database,
    storage: LocalLogoStorage,
    *,
    user_id: int,
    raw_team_id: str,
) -> DeleteTeamResponse:
    team_id = _parse_team_id(raw_team_id)

    async with db.transaction() as conn:
        current_active = await conn.fetchval(
            "SELECT time_ativo_id FROM usuarios WHERE id = $1 FOR UPDATE",
            user_id,
        )
        deleted = await conn.fetchrow(
            """
            DELETE FROM times
            WHERE id = $1 AND dono_usuario_id = $2
            RETURNING id, logo_url
            """,
            team_id,
            user_id,
        )
        if deleted is None:
            raise AppError(404, _TEAM_NOT_FOUND_MSG)

        if current_active == team_id:
            next_team_id = await conn.fetchval(
                """
                SELECT id FROM times
                WHERE dono_usuario_id = $1
                ORDER BY id ASC
                LIMIT 1
                """,
                user_id,
            )
            await conn.execute(
                """
                UPDATE usuarios
                SET time_ativo_id = $1, atualizado_em = NOW()
                WHERE id = $2
                """,
                next_team_id,
                user_id,
            )

    # O banco apagou as linhas em cascata; o arquivo está fora do banco e
    # precisa de remoção explícita (só depois do commit).
    storage.delete(deleted["logo_url"])
    return DeleteTeamResponse(teamId=str(team_id))


async def ensure_team_owned(db: Database, *, user_id: int, raw_team_id: str) -> int:
    """Confere a posse do time antes de qualquer trabalho caro (ex.: decodificar imagem)."""
    team_id = _parse_team_id(raw_team_id)
    owned = await db.fetchval(
        "SELECT id FROM times WHERE id = $1 AND dono_usuario_id = $2",
        team_id,
        user_id,
    )
    if owned is None:
        raise AppError(404, _TEAM_NOT_FOUND_MSG)
    return team_id


async def replace_team_logo(
    db: Database,
    storage: LocalLogoStorage,
    *,
    user_id: int,
    team_id: int,
    new_key: str,
) -> str:
    """Grava a nova chave do logo e apaga o arquivo antigo.

    Ordem: arquivo novo já gravado -> atualiza o banco -> apaga o antigo.
    Assim o time nunca fica sem logo se algo falhar no meio.
    """
    try:
        async with db.transaction() as conn:
            old_key = await conn.fetchval(
                """
                SELECT logo_url FROM times
                WHERE id = $1 AND dono_usuario_id = $2
                FOR UPDATE
                """,
                team_id,
                user_id,
            )
            if old_key is None:
                # Time excluído entre a checagem de posse e agora.
                raise AppError(404, _TEAM_NOT_FOUND_MSG)
            await conn.execute(
                "UPDATE times SET logo_url = $1, atualizado_em = NOW() WHERE id = $2",
                new_key,
                team_id,
            )
    except BaseException:
        storage.delete(new_key)
        raise

    if old_key and old_key != new_key:
        storage.delete(old_key)
    return storage.public_url(new_key)


async def set_active_team(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
) -> ActiveTeamResponse:
    cleaned = raw_team_id.strip()
    if not cleaned:
        await db.execute(
            "UPDATE usuarios SET time_ativo_id = NULL, atualizado_em = NOW() WHERE id = $1",
            user_id,
        )
        return ActiveTeamResponse(activeTeamId="")

    team_id = _parse_team_id(cleaned)
    owned_id = await db.fetchval(
        "SELECT id FROM times WHERE id = $1 AND dono_usuario_id = $2",
        team_id,
        user_id,
    )
    if owned_id is None:
        raise AppError(404, _TEAM_NOT_FOUND_MSG)

    await db.execute(
        "UPDATE usuarios SET time_ativo_id = $1, atualizado_em = NOW() WHERE id = $2",
        team_id,
        user_id,
    )
    return ActiveTeamResponse(activeTeamId=str(team_id))
