"""Motor de estatisticas persistidas por temporada (Time + Membros + Campeoes que mais perde)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import combinations
import json
from typing import Any

from app.db import Database
from app.errors import AppError
from app.services import match_service, team_service
from app.services.lol_static import champion_info

_BRT = timezone(timedelta(hours=-3))
_ROLE_PT = {
    "Top": "Topo",
    "Jungle": "Selva",
    "Mid": "Meio",
    "ADC": "Atirador",
    "Sup": "Suporte",
}
_DEFAULT_ROLES = ("Top", "Jungle", "Mid", "ADC", "Sup")
_ARCHETYPE_LABELS = {
    "dive": "Engage / Dive",
    "poke": "Poke",
    "peel": "Peel / Desengaje",
    "split": "Split Push",
    "pick": "Pickoff",
}


def _normalize_season_key(season: str) -> str:
    s = (season or "").strip()
    if s.lower() in ("", "current", "atual"):
        return match_service.current_season()
    if s.lower() in ("all", "todas"):
        return "all"
    return s


def _season_display_label(season_key: str) -> str:
    if season_key == "all":
        return "Todas as temporadas"
    return f"Temporada {season_key}"


def _fmt_mmss(sec: float | int | None) -> str:
    if sec is None or sec <= 0:
        return "—"
    s = int(round(sec))
    return f"{s // 60:02d}:{s % 60:02d}"


def _safe_kda(kills: int | float, deaths: int | float, assists: int | float) -> float:
    return round((float(kills) + float(assists)) / max(1.0, float(deaths)), 2)


def _format_champ_row(r: dict[str, Any]) -> dict[str, Any]:
    games = int(r["partidas"] or 0)
    wins = int(r["vitorias"] or 0)
    losses = int(r["derrotas"] or 0)
    dur_min = max(1.0, float(r["duracao_seg"] or 0) / 60.0)
    wr = round(100.0 * wins / games, 1) if games > 0 else 0.0
    kda = _safe_kda(r["abates"] or 0, r["mortes"] or 0, r["assistencias"] or 0)
    cs_min = round(float(r["farm"] or 0) / dur_min, 1)
    gd_games = int(r["gd15_jogos"] or 0)
    avg_gd15 = int(round(float(r["gd15_soma"] or 0) / gd_games)) if gd_games > 0 else 0

    ckey = str(r["campeao_chave"] or "")
    cname = str(r["campeao_nome"] or ckey or "?")
    cicon = str(r["campeao_icone"] or "")
    if not cicon and ckey:
        cicon = champion_info(champ_key=ckey)["iconUrl"]

    return {
        "champion": cname,
        "championKey": ckey or cname,
        "championName": cname,
        "championIcon": cicon,
        "games": games,
        "wins": wins,
        "losses": losses,
        "winRate": wr,
        "lossRate": round(100.0 - wr, 1) if games > 0 else 0.0,
        "kda": kda,
        "killsAvg": round(float(r["abates"] or 0) / max(1, games), 1),
        "deathsAvg": round(float(r["mortes"] or 0) / max(1, games), 1),
        "assistsAvg": round(float(r["assistencias"] or 0) / max(1, games), 1),
        "csPerMin": cs_min,
        "avgGd15": avg_gd15,
    }


async def _load_roster(db: Database, team_id: int) -> list[dict[str, Any]]:
    rows = await db.fetch(
        """
        SELECT t.dono_usuario_id,
               a.puuid,
               a.nick,
               a.tag,
               a.elo_maior,
               a.icone_url,
               a.nivel,
               m.rota,
               m.ordem
        FROM time_membros m
        JOIN times t ON t.id = m.time_id
        JOIN atletas a ON a.puuid = m.atleta_puuid
        WHERE m.time_id = $1
        ORDER BY m.ordem ASC
        """,
        team_id,
    )
    if not rows:
        return []

    owner_id = int(rows[0]["dono_usuario_id"])
    primary_puuids = [str(r["puuid"]) for r in rows]
    alt_rows = await db.fetch(
        """
        SELECT s.principal_puuid,
               a.puuid,
               a.nick,
               a.tag,
               a.elo_maior,
               a.icone_url,
               a.nivel
        FROM atleta_contas_secundarias s
        JOIN atletas a ON a.puuid = s.secundaria_puuid
        WHERE s.usuario_id = $1
          AND s.principal_puuid = ANY($2::varchar[])
        ORDER BY s.criado_em ASC
        """,
        owner_id,
        primary_puuids,
    )
    alts_by_primary: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ar in alt_rows:
        alts_by_primary[str(ar["principal_puuid"])].append(
            {
                "id": str(ar["puuid"]),
                "nick": str(ar["nick"] or ""),
                "tag": str(ar["tag"] or ""),
                "rank": str(ar["elo_maior"] or "Sem elo"),
                "iconUrl": str(ar["icone_url"] or ""),
                "level": int(ar["nivel"] or 0),
            }
        )

    out: list[dict[str, Any]] = []
    for idx, r in enumerate(rows):
        puuid = str(r["puuid"])
        role = str(r["rota"] or _DEFAULT_ROLES[idx % 5])
        alts = alts_by_primary.get(puuid, [])
        primary_rank = str(r["elo_maior"] or "Sem elo")
        if primary_rank in ("", "Sem elo", "Sem liga"):
            for alt in alts:
                if alt["rank"] not in ("", "Sem elo", "Sem liga"):
                    primary_rank = alt["rank"]
                    break
        out.append(
            {
                "puuid": puuid,
                "nick": r["nick"],
                "tag": r["tag"],
                "rank": primary_rank,
                "iconUrl": r["icone_url"] or "",
                "level": int(r["nivel"] or 0),
                "role": role,
                "rolePt": _ROLE_PT.get(role, role),
                "altAccounts": alts,
                "allPuuids": [puuid, *[a["id"] for a in alts]],
            }
        )
    return out


def _build_roster_maps(
    roster: list[dict[str, Any]],
) -> tuple[list[str], list[str], dict[str, str], dict[str, str]]:
    """Retorna (canon_puuids, all_raw_puuids, canon_by_raw, nick_by_canon)."""
    canon_puuids = [str(m["puuid"]) for m in roster]
    all_raw_puuids: list[str] = []
    canon_by_raw: dict[str, str] = {}
    nick_by_canon = {str(m["puuid"]): str(m["nick"]) for m in roster}
    for m in roster:
        canon_u = str(m["puuid"])
        for raw_u in m.get("allPuuids", [canon_u]):
            if raw_u and raw_u not in canon_by_raw:
                canon_by_raw[raw_u] = canon_u
                all_raw_puuids.append(raw_u)
    return canon_puuids, all_raw_puuids, canon_by_raw, nick_by_canon


async def _count_season_footprint(
    db: Database,
    *,
    team_id: int,
    member_puuids: list[str],
    season_key: str,
) -> tuple[int, int]:
    """Devolve (qtd_partidas_time, qtd_participacoes_membros) para detectar mudancas no banco."""
    filter_season = "" if season_key == "all" else season_key
    team_cnt = int(
        await db.fetchval(
            """
            SELECT COUNT(*)
            FROM partida_time_resumo ptr
            JOIN partidas p ON p.id = ptr.partida_id
            WHERE ptr.time_id = $1 AND ($2::text = '' OR p.temporada = $2::text)
            """,
            team_id,
            filter_season,
        )
        or 0
    )
    mem_cnt = int(
        await db.fetchval(
            """
            SELECT COUNT(*)
            FROM partida_participantes pp
            JOIN partidas p ON p.id = pp.partida_id
            WHERE pp.atleta_puuid = ANY($1::varchar[])
              AND ($2::text = '' OR p.temporada = $2::text)
            """,
            member_puuids,
            filter_season,
        )
        or 0
    )
    return team_cnt, mem_cnt


async def rebuild_team_season_stats(
    db: Database,
    *,
    team_id: int,
    season: str = "",
) -> dict[str, Any]:
    """Calcula e GRAVA no PostgreSQL todas as estatisticas consolidadas do time e dos membros."""
    season_key = _normalize_season_key(season)
    filter_season = "" if season_key == "all" else season_key
    roster = await _load_roster(db, team_id)
    canon_puuids, all_raw_puuids, canon_by_raw, nick_by_puuid = _build_roster_maps(roster)

    team_cnt, mem_cnt = await _count_season_footprint(
        db, team_id=team_id, member_puuids=all_raw_puuids, season_key=season_key
    )

    raw_vec = list(canon_by_raw.keys())
    canon_vec = [canon_by_raw[k] for k in raw_vec]

    # 1) Atualiza a tabela relacional `estatisticas_membro_campeao` (escopos: geral, time, solo)
    #    unificando todas as contas secundarias do atleta na conta principal (canon_puuid)
    async with db.transaction() as conn:
        await conn.execute(
            "DELETE FROM estatisticas_membro_campeao WHERE time_id = $1 AND temporada = $2",
            team_id,
            season_key,
        )
        if raw_vec:
            await conn.execute(
                """
                WITH base AS (
                    SELECT mp.canon_puuid AS atleta_puuid,
                           COALESCE(NULLIF(pp.campeao_chave, ''), c.chave, 'Unknown') AS c_key,
                           COALESCE(NULLIF(pp.campeao_nome, ''), c.nome, 'Campeão') AS c_name,
                           COALESCE(NULLIF(pp.campeao_icone, ''), c.icone_url, '') AS c_icon,
                           EXISTS (
                               SELECT 1 FROM partida_time_resumo ptr
                               WHERE ptr.partida_id = pp.partida_id AND ptr.time_id = $1
                           ) AS is_team,
                           pp.vitoria,
                           pp.abates,
                           pp.mortes,
                           pp.assistencias,
                           pp.participacao_abates,
                           pp.farm,
                           pp.ouro,
                           pp.dano_campeoes,
                           pp.visao,
                           p.duracao_seg,
                           pp.gd_15,
                           pp.csd_15
                    FROM partida_participantes pp
                    JOIN UNNEST($3::varchar[], $4::varchar[]) AS mp(raw_puuid, canon_puuid)
                      ON mp.raw_puuid = pp.atleta_puuid
                    JOIN partidas p ON p.id = pp.partida_id
                    LEFT JOIN campeoes c ON c.id = pp.campeao_id
                    WHERE ($5::text = '' OR p.temporada = $5::text)
                ),
                scoped AS (
                    SELECT 'geral'::varchar AS escopo, * FROM base
                    UNION ALL
                    SELECT (CASE WHEN is_team THEN 'time' ELSE 'solo' END)::varchar AS escopo, * FROM base
                )
                INSERT INTO estatisticas_membro_campeao (
                    time_id, temporada, atleta_puuid, escopo,
                    campeao_chave, campeao_nome, campeao_icone,
                    partidas, vitorias, derrotas,
                    abates, mortes, assistencias, kp_soma,
                    farm, ouro, dano_campeoes, visao, duracao_seg,
                    gd15_soma, csd15_soma, gd15_jogos, atualizado_em
                )
                SELECT $1,
                       $2::varchar,
                       atleta_puuid,
                       escopo,
                       c_key,
                       MAX(c_name),
                       MAX(c_icon),
                       COUNT(*)::int,
                       SUM(CASE WHEN vitoria THEN 1 ELSE 0 END)::int,
                       SUM(CASE WHEN vitoria THEN 0 ELSE 1 END)::int,
                       SUM(abates)::int,
                       SUM(mortes)::int,
                       SUM(assistencias)::int,
                       SUM(participacao_abates)::int,
                       SUM(farm)::int,
                       SUM(ouro)::bigint,
                       SUM(dano_campeoes)::bigint,
                       SUM(visao)::int,
                       SUM(duracao_seg)::bigint,
                       COALESCE(SUM(gd_15), 0)::int,
                       COALESCE(SUM(csd_15), 0)::int,
                       COUNT(gd_15)::int,
                       NOW()
                FROM scoped
                GROUP BY atleta_puuid, escopo, c_key
                """,
                team_id,
                season_key,
                raw_vec,
                canon_vec,
                filter_season,
            )

    # 2) Carrega estatisticas de campeoes por membro ja agregadas no banco
    champ_rows = await db.fetch(
        """
        SELECT *
        FROM estatisticas_membro_campeao
        WHERE time_id = $1 AND temporada = $2
        """,
        team_id,
        season_key,
    )
    by_member_scope: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in champ_rows:
        by_member_scope[(r["atleta_puuid"], r["escopo"])].append(dict(r))

    members_summary: list[dict[str, Any]] = []
    member_champion_losses: list[dict[str, Any]] = []

    for m in roster:
        uid = m["puuid"]
        geral_rows = by_member_scope.get((uid, "geral"), [])
        team_rows = by_member_scope.get((uid, "time"), [])
        solo_rows = by_member_scope.get((uid, "solo"), [])

        tot_games = sum(int(x["partidas"]) for x in geral_rows)
        tot_wins = sum(int(x["vitorias"]) for x in geral_rows)
        tot_losses = sum(int(x["derrotas"]) for x in geral_rows)
        tot_k = sum(int(x["abates"]) for x in geral_rows)
        tot_d = sum(int(x["mortes"]) for x in geral_rows)
        tot_a = sum(int(x["assistencias"]) for x in geral_rows)
        team_games = sum(int(x["partidas"]) for x in team_rows)
        solo_games = sum(int(x["partidas"]) for x in solo_rows)

        formatted_all = [_format_champ_row(x) for x in geral_rows]
        formatted_team = [_format_champ_row(x) for x in team_rows]

        # Campeoes que o membro MAIS PERDE (ordenado por derrotas DESC, menor WR ASC, mais jogos DESC)
        worst_all = sorted(
            [c for c in formatted_all if c["losses"] > 0],
            key=lambda c: (-c["losses"], c["winRate"], -c["games"]),
        )[:5]
        worst_team = sorted(
            [c for c in formatted_team if c["losses"] > 0],
            key=lambda c: (-c["losses"], c["winRate"], -c["games"]),
        )[:5]
        best_all = sorted(
            [c for c in formatted_all if c["wins"] > 0],
            key=lambda c: (-c["wins"], -c["winRate"], -c["games"]),
        )[:4]

        wr_member = round(100.0 * tot_wins / tot_games, 1) if tot_games > 0 else 0.0
        kda_member = _safe_kda(tot_k, tot_d, tot_a) if tot_games > 0 else 0.0

        members_summary.append(
            {
                "id": uid,
                "nick": m["nick"],
                "tag": m["tag"],
                "role": m["role"],
                "rank": m["rank"],
                "iconUrl": m.get("iconUrl", ""),
                "level": m.get("level", 0),
                "altAccounts": m.get("altAccounts", []),
                "games": tot_games,
                "teamGames": team_games,
                "soloGames": solo_games,
                "wins": tot_wins,
                "losses": tot_losses,
                "winRate": wr_member,
                "kda": kda_member,
                "mostLostChampions": worst_all,
                "bestChampions": best_all,
            }
        )
        member_champion_losses.append(
            {
                "id": uid,
                "nick": m["nick"],
                "role": m["role"],
                "rank": m["rank"],
                "iconUrl": m.get("iconUrl", ""),
                "altAccounts": m.get("altAccounts", []),
                "games": tot_games,
                "losses": tot_losses,
                "winRate": wr_member,
                "worstOverall": worst_all,
                "worstInTeam": worst_team,
            }
        )

    # 3) Carrega partidas coletivas do time na temporada (ordenadas cronologicamente ASC para series)
    team_match_rows = await db.fetch(
        """
        SELECT p.id,
               p.modo_jogo,
               p.duracao_seg,
               p.inicio_em,
               ptr.lado,
               ptr.vitoria,
               ptr.membros_qtd,
               ptr.abates_time,
               ptr.mortes_time,
               ptr.assistencias_time,
               ptr.ouro_time,
               ptr.maior_vantagem_ouro,
               ptr.maior_desvantagem_ouro,
               ptr.torres,
               ptr.inibidores,
               ptr.dragoes,
               ptr.baroes,
               ptr.vastilarvas,
               ptr.arautos,
               ptr.objetivos_inimigo,
               ptr.primeira_torre_seg,
               ptr.primeiro_dragao_seg,
               ptr.primeiro_barao_seg,
               ptr.primeiro_arauto_seg,
               ptr.vastilarvas_seg
        FROM partida_time_resumo ptr
        JOIN partidas p ON p.id = ptr.partida_id
        WHERE ptr.time_id = $1
          AND ($2::text = '' OR p.temporada = $2::text)
        ORDER BY p.inicio_em ASC, p.id ASC
        """,
        team_id,
        filter_season,
    )

    total_team_games = len(team_match_rows)
    team_wins = sum(1 for r in team_match_rows if r["vitoria"])
    overall_wr = round(100.0 * team_wins / total_team_games, 1) if total_team_games > 0 else 0.0

    # Participantes aliados e inimigos nas partidas coletivas (para radar, sinergias, comps, matchups e recordes)
    match_ids = [r["id"] for r in team_match_rows]
    ally_side_by_match = {r["id"]: int(r["lado"]) for r in team_match_rows}
    win_by_match = {r["id"]: bool(r["vitoria"]) for r in team_match_rows}
    date_by_match = {
        r["id"]: r["inicio_em"].astimezone(_BRT).strftime("%d/%m/%Y") for r in team_match_rows
    }

    part_rows = (
        await db.fetch(
            """
            SELECT pp.partida_id,
                   pp.atleta_puuid,
                   a.nick,
                   pp.lado,
                   pp.campeao_id,
                   COALESCE(NULLIF(pp.campeao_chave, ''), c.chave, '') AS c_key,
                   COALESCE(NULLIF(pp.campeao_nome, ''), c.nome, 'Campeão') AS c_name,
                   pp.rota,
                   pp.vitoria,
                   pp.abates,
                   pp.mortes,
                   pp.assistencias,
                   pp.farm,
                   pp.ouro,
                   pp.dano_campeoes,
                   pp.visao,
                   pp.gd_15,
                   pp.csd_15
            FROM partida_participantes pp
            JOIN atletas a ON a.puuid = pp.atleta_puuid
            LEFT JOIN campeoes c ON c.id = pp.campeao_id
            WHERE pp.partida_id = ANY($1::varchar[])
            """,
            match_ids,
        )
        if match_ids
        else []
    )

    tag_rows = await db.fetch("SELECT * FROM campeao_tags")
    tags_by_cid: dict[int, dict[str, Any]] = {int(r["campeao_id"]): dict(r) for r in tag_rows}

    parts_by_match: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for pr in part_rows:
        parts_by_match[pr["partida_id"]].append(dict(pr))

    # --- KPIs, Series e Marcos ---
    def _match_metrics(r: Any) -> tuple[float, float, float, float]:
        dur_min = max(1.0, float(r["duracao_seg"] or 1) / 60.0)
        ally_obj = (
            int(r["torres"] or 0)
            + int(r["dragoes"] or 0)
            + int(r["baroes"] or 0)
            + int(r["vastilarvas"] or 0)
            + int(r["arautos"] or 0)
        )
        enemy_obj = int(r["objetivos_inimigo"] or 0)
        tot_obj = ally_obj + enemy_obj
        obj_ctrl = (100.0 * ally_obj / tot_obj) if tot_obj > 0 else (65.0 if r["vitoria"] else 35.0)
        gpm = float(r["ouro_time"] or 0) / dur_min
        return (100.0 if r["vitoria"] else 0.0), obj_ctrl, gpm, float(ally_obj)

    if total_team_games > 0:
        all_m = [_match_metrics(r) for r in team_match_rows]
        avg_obj_ctrl = round(sum(x[1] for x in all_m) / total_team_games)
        avg_gpm = round(sum(x[2] for x in all_m) / total_team_games, 1)
        avg_objs = round(sum(x[3] for x in all_m) / total_team_games, 1)
        sum_k = sum(int(r["abates_time"] or 0) for r in team_match_rows)
        sum_d = sum(int(r["mortes_time"] or 0) for r in team_match_rows)
        sum_a = sum(int(r["assistencias_time"] or 0) for r in team_match_rows)
        team_kda = round(_safe_kda(sum_k, sum_d, sum_a), 2)

        # Ultimas ate 10 partidas para sparklines e deltas de tendencia recente
        recent_slice = team_match_rows[-10:]
        rec_m = [_match_metrics(r) for r in recent_slice]
        rec_wr = round(sum(x[0] for x in rec_m) / len(rec_m), 1)
        rec_ctrl = round(sum(x[1] for x in rec_m) / len(rec_m), 1)
        rec_gpm_pct = (
            round(100.0 * ((sum(x[2] for x in rec_m) / len(rec_m)) - avg_gpm) / max(1.0, avg_gpm), 1)
        )
        rec_objs = round(sum(x[3] for x in rec_m) / len(rec_m), 1)
        rec_kda = _safe_kda(
            sum(int(r["abates_time"] or 0) for r in recent_slice),
            sum(int(r["mortes_time"] or 0) for r in recent_slice),
            sum(int(r["assistencias_time"] or 0) for r in recent_slice),
        )

        # Media movel acumulada nas ultimas 10 partidas para curvas suaves nos cards
        s_wr, s_ctrl, s_gpm, s_obj = [], [], [], []
        run_w = run_c = run_g = run_o = 0.0
        for idx_s, tup in enumerate(rec_m, start=1):
            run_w += tup[0]
            run_c += tup[1]
            run_g += tup[2]
            run_o += tup[3]
            s_wr.append(round(run_w / idx_s, 1))
            s_ctrl.append(round(run_c / idx_s, 1))
            s_gpm.append(round(run_g / idx_s, 1))
            s_obj.append(round(run_o / idx_s, 2))
        if len(s_wr) == 1:
            s_wr *= 2
            s_ctrl *= 2
            s_gpm *= 2
            s_obj *= 2

        wr_delta = round(rec_wr - overall_wr, 1)
        ctrl_delta = round(rec_ctrl - avg_obj_ctrl, 1)
        obj_delta = round(rec_objs - avg_objs, 1)
        kda_delta = round(rec_kda - team_kda, 2)
    else:
        avg_obj_ctrl = 0
        avg_gpm = 0.0
        avg_objs = 0.0
        team_kda = 0.0
        wr_delta = ctrl_delta = rec_gpm_pct = obj_delta = kda_delta = 0.0
        s_wr = s_ctrl = s_gpm = s_obj = [0.0, 0.0]

    def _avg_col(col_name: str) -> str:
        vals = [int(r[col_name]) for r in team_match_rows if r[col_name] is not None and int(r[col_name]) > 0]
        return _fmt_mmss(sum(vals) / len(vals)) if vals else "—"

    milestones = [
        {"label": "1ª Torre", "time": _avg_col("primeira_torre_seg")},
        {"label": "1º Dragão", "time": _avg_col("primeiro_dragao_seg")},
        {"label": "Vastilarvas", "time": _avg_col("vastilarvas_seg")},
        {"label": "Arauto", "time": _avg_col("primeiro_arauto_seg")},
        {"label": "1º Barão", "time": _avg_col("primeiro_barao_seg")},
    ]

    # --- Radar 5 eixos (0..100) ---
    total_dur_min = sum(max(1.0, float(r["duracao_seg"] or 1) / 60.0) for r in team_match_rows)
    ally_team_parts = [
        p
        for mid, plist in parts_by_match.items()
        for p in plist
        if int(p["lado"]) == ally_side_by_match.get(mid, 0)
        and p["atleta_puuid"] in canon_by_raw
    ]
    if ally_team_parts and total_dur_min > 0:
        part_minutes = sum(
            max(1.0, float(next((r["duracao_seg"] for r in team_match_rows if r["id"] == p["partida_id"]), 1800)) / 60.0)
            for p in ally_team_parts
        )
        vis_per_min = sum(int(p["visao"] or 0) for p in ally_team_parts) / max(1.0, part_minutes)
        dmg_per_min = sum(int(p["dano_campeoes"] or 0) for p in ally_team_parts) / max(1.0, part_minutes)
        cs_per_min = sum(int(p["farm"] or 0) for p in ally_team_parts) / max(1.0, part_minutes)
        deaths_per_game = sum(int(p["mortes"] or 0) for p in ally_team_parts) / len(ally_team_parts)

        radar = [
            {"label": "Objetivos", "value": min(100, max(15, int(round(avg_obj_ctrl))))},
            {"label": "Visão", "value": min(100, max(15, int(round(vis_per_min * 52.0))))},
            {"label": "Dano", "value": min(100, max(15, int(round(dmg_per_min / 8.5))))},
            {"label": "Sobrevivência", "value": min(100, max(15, int(round(100.0 - deaths_per_game * 9.5))))},
            {"label": "Farm", "value": min(100, max(15, int(round(cs_per_min * 12.5))))},
        ]
    else:
        radar = [
            {"label": "Objetivos", "value": 0},
            {"label": "Visão", "value": 0},
            {"label": "Dano", "value": 0},
            {"label": "Sobrevivência", "value": 0},
            {"label": "Farm", "value": 0},
        ]

    # --- Sinergias (Duplas de jogadores + Duplas de campeoes), Composicoes, Campeoes do Time e Matchups ---
    player_pair_stats: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])  # [games, wins]
    champ_pair_stats: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    comp_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    team_champ_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    matchup_stats: dict[tuple[str, str, str], list[float]] = defaultdict(lambda: [0, 0, 0.0, 0.0, 0])

    comeback_count = 0
    comeback_champs: dict[str, int] = defaultdict(int)
    throw_count = 0
    closing_win_minutes: list[float] = []
    all_game_minutes: list[float] = []

    best_baron_sec: tuple[int, str] | None = None
    best_tower_sec: tuple[int, str] | None = None
    best_win_sec: tuple[int, str] | None = None
    best_kills: tuple[int, str] | None = None
    best_comeback_gold: tuple[int, str] | None = None
    best_indiv_kda: tuple[float, str] | None = None

    for r in team_match_rows:
        mid = r["id"]
        win = bool(r["vitoria"])
        ally_side = int(r["lado"])
        dur_sec = int(r["duracao_seg"] or 0)
        dur_min = dur_sec / 60.0
        all_game_minutes.append(dur_min)
        dt_str = date_by_match.get(mid, "")
        q_short = str(r["modo_jogo"] or "Partida")

        plist = parts_by_match.get(mid, [])
        allies_all = [p for p in plist if int(p["lado"]) == ally_side]
        seen_canons: set[str] = set()
        allies_members: list[dict[str, Any]] = []
        for p in allies_all:
            c_uid = canon_by_raw.get(p["atleta_puuid"])
            if c_uid and c_uid not in seen_canons:
                seen_canons.add(c_uid)
                allies_members.append({**p, "canon_puuid": c_uid})
        enemies_all = [p for p in plist if int(p["lado"]) != ally_side]

        # Duplas de membros (sempre com o nick da conta principal!)
        sorted_mems = sorted(allies_members, key=lambda x: x["canon_puuid"])
        for a, b in combinations(sorted_mems, 2):
            na = nick_by_puuid.get(a["canon_puuid"], a["nick"])
            nb = nick_by_puuid.get(b["canon_puuid"], b["nick"])
            pair_k = (na, nb) if na <= nb else (nb, na)
            player_pair_stats[pair_k][0] += 1
            if win:
                player_pair_stats[pair_k][1] += 1

        # Duplas de campeoes dos membros + campeoes coletivos
        sorted_champs = sorted(
            [p["c_name"] for p in allies_members if p["c_name"]],
        )
        for c1, c2 in combinations(sorted_champs, 2):
            if c1 != c2:
                champ_pair_stats[(c1, c2)][0] += 1
                if win:
                    champ_pair_stats[(c1, c2)][1] += 1

        for p in allies_members:
            cn = p["c_name"]
            if cn:
                team_champ_stats[cn][0] += 1
                if win:
                    team_champ_stats[cn][1] += 1

            # Recorde individual de KDA (sempre exibe o nick da conta principal)
            pkda = _safe_kda(p["abates"] or 0, p["mortes"] or 0, p["assistencias"] or 0)
            p_label = f"{nick_by_puuid.get(p['canon_puuid'], p['nick'])} · {cn} ({p['abates']}/{p['mortes']}/{p['assistencias']})"
            if best_indiv_kda is None or pkda > best_indiv_kda[0]:
                best_indiv_kda = (pkda, p_label)

        # Classificacao tatica da composicao aliada via campeao_tags
        arch_scores = {"dive": 0, "poke": 0, "peel": 0, "split": 0, "pick": 0}
        for p in allies_all:
            cid = int(p["campeao_id"] or 0)
            tg = tags_by_cid.get(cid)
            if tg:
                arch_scores["dive"] += int(tg["engage"]) + int(tg["dive"])
                arch_scores["poke"] += int(tg["poke"]) * 2
                arch_scores["peel"] += int(tg["peel"]) * 2
                arch_scores["split"] += int(tg["split"]) * 2
                arch_scores["pick"] += int(tg["pick"]) * 2
        best_arch = max(arch_scores.items(), key=lambda kv: kv[1])
        if best_arch[1] > 0:
            arch_label = _ARCHETYPE_LABELS[best_arch[0]]
            comp_stats[arch_label][0] += 1
            if win:
                comp_stats[arch_label][1] += 1

        # Matchups por rota (membro do time vs oponente da mesma rota)
        enemy_by_lane = {str(ep["rota"] or ""): ep for ep in enemies_all if ep.get("rota")}
        for mp in allies_members:
            lane = str(mp["rota"] or "")
            ep = enemy_by_lane.get(lane)
            if lane and ep and mp["c_name"] and ep["c_name"]:
                mkey = (_ROLE_PT.get(lane, lane), mp["c_name"], ep["c_name"])
                st = matchup_stats[mkey]
                st[0] += 1
                if win:
                    st[1] += 1
                if mp["gd_15"] is not None:
                    st[2] += float(mp["gd_15"])
                    st[3] += float(mp["csd_15"] or 0)
                    st[4] += 1

        # Comebacks, Throws e Fechamento
        max_def = int(r["maior_desvantagem_ouro"] or 0)
        max_adv = int(r["maior_vantagem_ouro"] or 0)
        if win and max_def >= 2500:
            comeback_count += 1
            for mp in allies_members:
                if mp["c_name"]:
                    comeback_champs[mp["c_name"]] += 1
            if best_comeback_gold is None or max_def > best_comeback_gold[0]:
                best_comeback_gold = (max_def, f"{q_short} · {dt_str}")
        if (not win) and max_adv >= 2500:
            throw_count += 1
        if win and max_adv >= 1500:
            closing_win_minutes.append(dur_min)

        # Recordes coletivos
        kills_t = int(r["abates_time"] or 0)
        if best_kills is None or kills_t > best_kills[0]:
            best_kills = (kills_t, f"{q_short} · {dt_str}")
        if win and dur_sec > 0 and (best_win_sec is None or dur_sec < best_win_sec[0]):
            best_win_sec = (dur_sec, f"{q_short} · {dt_str}")
        b_sec = r["primeiro_barao_seg"]
        if b_sec and int(b_sec) > 0 and (best_baron_sec is None or int(b_sec) < best_baron_sec[0]):
            best_baron_sec = (int(b_sec), f"{q_short} · {dt_str}")
        t_sec = r["primeira_torre_seg"]
        if t_sec and int(t_sec) > 0 and (best_tower_sec is None or int(t_sec) < best_tower_sec[0]):
            best_tower_sec = (int(t_sec), f"{q_short} · {dt_str}")

    # Formata Sinergias
    syn_candidates: list[dict[str, Any]] = []
    for (n1, n2), (gms, wns) in player_pair_stats.items():
        if gms >= 2:
            syn_candidates.append(
                {
                    "label": f"{n1} + {n2}",
                    "detail": f"Jogadores · {wns}V / {gms - wns}D ({gms} jogos)",
                    "value": round(100.0 * wns / gms, 1),
                    "games": gms,
                    "losses": gms - wns,
                }
            )
    for (c1, c2), (gms, wns) in champ_pair_stats.items():
        if gms >= 2:
            syn_candidates.append(
                {
                    "label": f"{c1} + {c2}",
                    "detail": f"Campeões · {wns}V / {gms - wns}D ({gms} jogos)",
                    "value": round(100.0 * wns / gms, 1),
                    "games": gms,
                    "losses": gms - wns,
                }
            )

    best_syn = [
        {"label": x["label"], "detail": x["detail"], "value": x["value"]}
        for x in sorted(
            [s for s in syn_candidates if s["value"] >= 50.0],
            key=lambda s: (-s["value"], -s["games"]),
        )[:4]
    ]
    worst_syn = [
        {"label": x["label"], "detail": x["detail"], "value": x["value"]}
        for x in sorted(
            [s for s in syn_candidates if s["losses"] > 0 and s["value"] < 55.0],
            key=lambda s: (-s["losses"], s["value"], -s["games"]),
        )[:4]
    ]

    # Formata Composicoes
    comp_items = [
        {
            "label": lbl,
            "detail": f"{wns}V / {gms - wns}D · {gms} partidas",
            "value": round(100.0 * wns / gms, 1),
            "games": gms,
            "losses": gms - wns,
        }
        for lbl, (gms, wns) in comp_stats.items()
        if gms >= 1
    ]
    best_comps = [
        {"label": x["label"], "detail": x["detail"], "value": x["value"]}
        for x in sorted(
            [c for c in comp_items if c["value"] >= 50.0],
            key=lambda c: (-c["value"], -c["games"]),
        )[:3]
    ]
    worst_comps = [
        {"label": x["label"], "detail": x["detail"], "value": x["value"]}
        for x in sorted(
            [c for c in comp_items if c["losses"] > 0],
            key=lambda c: (-c["losses"], c["value"], -c["games"]),
        )[:3]
    ]

    # Formata Campeoes coletivos do time (Melhores vs Mais derrotas)
    tchamp_items = [
        {
            "label": cname,
            "detail": f"{wns}V / {gms - wns}D · {gms} partidas",
            "value": round(100.0 * wns / gms, 1),
            "games": gms,
            "wins": wns,
            "losses": gms - wns,
        }
        for cname, (gms, wns) in team_champ_stats.items()
        if gms >= 1
    ]
    best_tchamps = [
        {"label": x["label"], "detail": x["detail"], "value": x["value"]}
        for x in sorted(
            [c for c in tchamp_items if c["wins"] > 0],
            key=lambda c: (-c["wins"], -c["value"], -c["games"]),
        )[:5]
    ]
    worst_tchamps = [
        {"label": x["label"], "detail": f"{x['losses']} derrotas ({x['wins']}V / {x['losses']}D)", "value": x["value"]}
        for x in sorted(
            [c for c in tchamp_items if c["losses"] > 0],
            key=lambda c: (-c["losses"], c["value"], -c["games"]),
        )[:5]
    ]

    # Formata Matchups por rota
    matchups_out: list[dict[str, Any]] = []
    for (lane_pt, my_c, vs_c), st in sorted(
        matchup_stats.items(), key=lambda kv: (-kv[1][0], kv[0][0])
    )[:12]:
        gms = int(st[0])
        wns = int(st[1])
        gd_cnt = int(st[4])
        matchups_out.append(
            {
                "lane": lane_pt,
                "champion": my_c,
                "vs": vs_c,
                "winRate": round(100.0 * wns / gms, 1),
                "gd15": int(round(st[2] / gd_cnt)) if gd_cnt > 0 else 0,
                "csd15": int(round(st[3] / gd_cnt)) if gd_cnt > 0 else 0,
                "games": gms,
            }
        )

    top_cb_champs = [
        k for k, _v in sorted(comeback_champs.items(), key=lambda kv: -kv[1])[:3]
    ]
    throw_rate = round(100.0 * throw_count / total_team_games, 1) if total_team_games > 0 else 0.0
    avg_close = round(sum(closing_win_minutes) / len(closing_win_minutes), 1) if closing_win_minutes else 0.0
    ref_close = round(sum(all_game_minutes) / len(all_game_minutes), 1) if all_game_minutes else 0.0

    records_out = [
        {
            "label": "Vitória mais rápida",
            "value": _fmt_mmss(best_win_sec[0]) if best_win_sec else "—",
            "detail": best_win_sec[1] if best_win_sec else "Sem vitórias registradas",
            "icon": "fast",
        },
        {
            "label": "Maior número de abates",
            "value": str(best_kills[0]) if best_kills else "—",
            "detail": best_kills[1] if best_kills else "Sem partidas registradas",
            "icon": "kills",
        },
        {
            "label": "Melhor KDA individual",
            "value": f"{best_indiv_kda[0]:.2f}" if best_indiv_kda else "—",
            "detail": best_indiv_kda[1] if best_indiv_kda else "Sem dados suficientes",
            "icon": "kda",
        },
        {
            "label": "Maior virada de ouro",
            "value": f"-{best_comeback_gold[0] / 1000.0:.1f}k" if best_comeback_gold else "—",
            "detail": best_comeback_gold[1] if best_comeback_gold else "Nenhuma virada >= 2.5k ainda",
            "icon": "up",
        },
        {
            "label": "Torre mais rápida",
            "value": _fmt_mmss(best_tower_sec[0]) if best_tower_sec else "—",
            "detail": best_tower_sec[1] if best_tower_sec else "Aguardando dados de timeline",
            "icon": "tower",
        },
        {
            "label": "Barão mais rápido",
            "value": _fmt_mmss(best_baron_sec[0]) if best_baron_sec else "—",
            "detail": best_baron_sec[1] if best_baron_sec else "Aguardando dados de timeline",
            "icon": "baron",
        },
    ]

    available_seasons = await match_service.list_team_seasons(db, team_id)
    now_str = datetime.now(_BRT).strftime("%d/%m/%Y %H:%M")
    solo_games_total = max(0, sum(m["soloGames"] for m in members_summary))

    payload: dict[str, Any] = {
        "teamId": str(team_id),
        "season": season_key,
        "seasonLabel": _season_display_label(season_key),
        "availableSeasons": available_seasons,
        "totalTeamMatches": total_team_games,
        "totalSoloMatches": solo_games_total,
        "updatedAt": now_str,
        "members": members_summary,
        "stats": {
            "overview": {
                "winRate": overall_wr,
                "winRateDelta": wr_delta,
                "objectiveControl": avg_obj_ctrl,
                "objectiveControlDelta": ctrl_delta,
                "goldPerMin": avg_gpm,
                "goldPerMinDelta": rec_gpm_pct,
                "objectives": avg_objs,
                "objectivesDelta": obj_delta,
                "kda": team_kda,
                "kdaDelta": kda_delta,
                "series": {
                    "winRate": s_wr,
                    "objectiveControl": s_ctrl,
                    "goldPerMin": s_gpm,
                    "objectives": s_obj,
                },
            },
            "radar": radar,
            "milestones": milestones,
            "memberChampionLosses": member_champion_losses,
            "synergies": {"best": best_syn, "worst": worst_syn},
            "compositions": {"best": best_comps, "worst": worst_comps},
            "champions": {"best": best_tchamps, "worst": worst_tchamps},
            "matchups": matchups_out,
            "comebacks": {
                "count": comeback_count,
                "detail": "Vitórias revertendo desvantagem >= 2.500 de ouro",
                "champions": top_cb_champs,
            },
            "throws": {
                "count": throw_count,
                "rate": throw_rate,
                "detail": "Derrotas após abrir vantagem >= 2.500 de ouro",
            },
            "closing": {
                "avgMinutes": avg_close,
                "referenceMinutes": ref_close,
                "detail": "Duração média das vitórias com vantagem consolidada",
            },
        },
        "records": records_out,
    }

    await db.execute(
        """
        INSERT INTO estatisticas_time_temporada (
            time_id, temporada, partidas_time_qtd, partidas_membros_qtd, analise_json, atualizado_em
        )
        VALUES ($1, $2, $3, $4, $5::jsonb, NOW())
        ON CONFLICT (time_id, temporada) DO UPDATE SET
            partidas_time_qtd = EXCLUDED.partidas_time_qtd,
            partidas_membros_qtd = EXCLUDED.partidas_membros_qtd,
            analise_json = EXCLUDED.analise_json,
            atualizado_em = NOW()
        """,
        team_id,
        season_key,
        team_cnt,
        mem_cnt,
        json.dumps(payload, ensure_ascii=False),
    )
    return payload


async def get_team_analysis(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
    season: str = "",
) -> dict[str, Any]:
    """Devolve as estatisticas da temporada (lendo do cache persistido no PostgreSQL ou gerando)."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    season_key = _normalize_season_key(season)
    roster = await _load_roster(db, team_id)
    _canon_puuids, all_raw_puuids, _canon_by_raw, _nick_by_canon = _build_roster_maps(roster)

    team_cnt, mem_cnt = await _count_season_footprint(
        db, team_id=team_id, member_puuids=all_raw_puuids, season_key=season_key
    )
    cached = await db.fetchrow(
        """
        SELECT partidas_time_qtd, partidas_membros_qtd, analise_json
        FROM estatisticas_time_temporada
        WHERE time_id = $1 AND temporada = $2
        """,
        team_id,
        season_key,
    )
    if (
        cached is not None
        and int(cached["partidas_time_qtd"]) == team_cnt
        and int(cached["partidas_membros_qtd"]) == mem_cnt
        and cached["analise_json"]
    ):
        raw = cached["analise_json"]
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
        # Se algum membro mudou de nick/icone/elo/contas vinculadas, regera para manter 100% consistente
        cached_nicks = {
            str(m.get("id")): (
                str(m.get("nick", "")),
                str(m.get("iconUrl", "")),
                str(m.get("rank", "")),
                tuple(str(a.get("id", "")) for a in (m.get("altAccounts") or [])),
            )
            for m in (data.get("members") or [])
        }
        current_nicks = {
            m["puuid"]: (
                m["nick"],
                m.get("iconUrl", ""),
                m.get("rank", ""),
                tuple(str(a.get("id", "")) for a in (m.get("altAccounts") or [])),
            )
            for m in roster
        }
        if cached_nicks == current_nicks:
            data["availableSeasons"] = await match_service.list_team_seasons(db, team_id)
            return data

    return await rebuild_team_season_stats(db, team_id=team_id, season=season_key)


async def get_player_stats(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
    player_id: str,
    season: str = "",
) -> dict[str, Any]:
    """Devolve estatisticas individuais do membro na temporada (unificando todas as contas do atleta)."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    season_key = _normalize_season_key(season)
    req_puuid = player_id.strip()

    roster = await _load_roster(db, team_id)
    member_info = next(
        (m for m in roster if req_puuid in m.get("allPuuids", [m["puuid"]])),
        None,
    )
    if member_info is None:
        raise AppError(404, "Membro não encontrado neste time.")

    canon_puuid = str(member_info["puuid"])

    # Garante que a tabela persistida da temporada esteja sincronizada com as partidas atuais
    await get_team_analysis(db, user_id=user_id, raw_team_id=str(team_id), season=season_key)

    rows = await db.fetch(
        """
        SELECT *
        FROM estatisticas_membro_campeao
        WHERE time_id = $1 AND temporada = $2 AND atleta_puuid = $3
        """,
        team_id,
        season_key,
        canon_puuid,
    )
    by_scope: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_scope[str(r["escopo"])].append(dict(r))

    def _agg_scope(scope_rows: list[dict[str, Any]]) -> dict[str, Any]:
        gms = sum(int(x["partidas"]) for x in scope_rows)
        wns = sum(int(x["vitorias"]) for x in scope_rows)
        lss = sum(int(x["derrotas"]) for x in scope_rows)
        k = sum(int(x["abates"]) for x in scope_rows)
        d = sum(int(x["mortes"]) for x in scope_rows)
        a = sum(int(x["assistencias"]) for x in scope_rows)
        kp_sum = sum(int(x["kp_soma"]) for x in scope_rows)
        farm = sum(int(x["farm"]) for x in scope_rows)
        gold = sum(int(x["ouro"]) for x in scope_rows)
        dmg = sum(int(x["dano_campeoes"]) for x in scope_rows)
        vis = sum(int(x["visao"]) for x in scope_rows)
        dur_min = max(1.0, sum(int(x["duracao_seg"]) for x in scope_rows) / 60.0)
        gd_sum = sum(int(x["gd15_soma"]) for x in scope_rows)
        gd_cnt = sum(int(x["gd15_jogos"]) for x in scope_rows)

        formatted = [_format_champ_row(x) for x in scope_rows]
        pool_sorted = sorted(formatted, key=lambda c: (-c["games"], -c["wins"], c["championName"]))
        most_lost = sorted(
            [c for c in formatted if c["losses"] > 0],
            key=lambda c: (-c["losses"], c["winRate"], -c["games"]),
        )
        return {
            "games": gms,
            "wins": wns,
            "losses": lss,
            "winRate": round(100.0 * wns / gms, 1) if gms > 0 else 0.0,
            "kda": _safe_kda(k, d, a) if gms > 0 else 0.0,
            "kp": round(kp_sum / gms, 1) if gms > 0 else 0.0,
            "visionPerMin": round(vis / dur_min, 2) if gms > 0 else 0.0,
            "csPerMin": round(farm / dur_min, 1) if gms > 0 else 0.0,
            "goldPerMin": round(gold / dur_min, 1) if gms > 0 else 0.0,
            "damagePerMin": round(dmg / dur_min, 1) if gms > 0 else 0.0,
            "avgGd15": int(round(gd_sum / gd_cnt)) if gd_cnt > 0 else 0,
            "pool": pool_sorted,
            "mostLost": most_lost,
        }

    geral = _agg_scope(by_scope.get("geral", []))
    em_time = _agg_scope(by_scope.get("time", []))
    solo = _agg_scope(by_scope.get("solo", []))

    return {
        "id": canon_puuid,
        "nick": member_info["nick"],
        "tag": member_info["tag"],
        "role": member_info["role"],
        "rank": member_info["rank"],
        "iconUrl": member_info.get("iconUrl", ""),
        "level": member_info.get("level", 0),
        "altAccounts": member_info.get("altAccounts", []),
        "season": season_key,
        "seasonLabel": _season_display_label(season_key),
        "games": geral["games"],
        "wins": geral["wins"],
        "losses": geral["losses"],
        "winRate": geral["winRate"],
        "kda": geral["kda"],
        "kp": geral["kp"],
        "visionPerMin": geral["visionPerMin"],
        "csPerMin": geral["csPerMin"],
        "goldPerMin": geral["goldPerMin"],
        "damagePerMin": geral["damagePerMin"],
        "avgGd15": geral["avgGd15"],
        "pool": geral["pool"],
        "mostLostChampions": geral["mostLost"],
        "scopes": {
            "geral": geral,
            "team": em_time,
            "solo": solo,
        },
        "soloVsTeam": {
            "solo": {
                "games": solo["games"],
                "wins": solo["wins"],
                "losses": solo["losses"],
                "winRate": solo["winRate"],
                "kda": solo["kda"],
                "csPerMin": solo["csPerMin"],
                "visionPerMin": solo["visionPerMin"],
            },
            "team": {
                "games": em_time["games"],
                "wins": em_time["wins"],
                "losses": em_time["losses"],
                "winRate": em_time["winRate"],
                "kda": em_time["kda"],
                "csPerMin": em_time["csPerMin"],
                "visionPerMin": em_time["visionPerMin"],
            },
        },
    }
