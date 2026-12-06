"""Coleta, cruzamento (2+ membros juntos), paginacao e detalhe completo de partidas."""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
import random
from typing import Any

import asyncpg

from app.db import Database
from app.errors import AppError
from app.services import team_service
from app.services.lol_static import (
    ALLOWED_QUEUES,
    POSITION_TO_ROLE,
    ROLE_SORT_ORDER,
    champion_info,
    item_icon_url,
    rune_info,
    spell_info,
)
from app.services.riot_client import RiotClient

MAX_PAGE_SIZE = 20
MAX_NEW_MATCHES_PER_SYNC = 25
_SKILL_SLOT_MAP = {1: "Q", 2: "W", 3: "E", 4: "R"}
_DEFAULT_ROLES = ("Top", "Jungle", "Mid", "ADC", "Sup")


def _fmt_mmss(seconds: int) -> str:
    sec = max(0, int(seconds))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def _fmt_date_br(dt: datetime) -> str:
    local_dt = dt.astimezone(timezone(timedelta(hours=-3)))
    return local_dt.strftime("%d/%m/%Y %H:%M")


def _extract_patch(game_version: str) -> str:
    parts = [p for p in (game_version or "").split(".") if p]
    return f"{parts[0]}.{parts[1]}" if len(parts) >= 2 else (game_version or "")


def _lineup_hash(puuids: list[str]) -> str:
    joined = "|".join(sorted(puuids))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def parse_timeline_data(
    timeline_json: dict[str, Any] | None,
    participants_raw: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extrai serie de vantagem de ouro, GD@15/CSD@15, cronologia de itens e ordem de skills."""
    result: dict[str, Any] = {
        "goldDiffSeries": [0],
        "gd15": {},
        "csd15": {},
        "itemTimeline": {pid: [] for pid in range(1, 11)},
        "skillOrder": {pid: [] for pid in range(1, 11)},
        "maxLeadBlue": 0,
        "maxLeadRed": 0,
    }
    if not timeline_json:
        return result

    frames = (timeline_json.get("info") or {}).get("frames") or []
    if not frames:
        return result

    gold_diff_series: list[int] = []
    raw_purchases: dict[int, list[tuple[int, int]]] = defaultdict(list)
    skills: dict[int, list[str]] = defaultdict(list)

    for frame in frames:
        pframes = frame.get("participantFrames") or {}
        blue_gold = sum(int((pframes.get(str(i)) or {}).get("totalGold") or 0) for i in range(1, 6))
        red_gold = sum(int((pframes.get(str(i)) or {}).get("totalGold") or 0) for i in range(6, 11))
        gold_diff_series.append(blue_gold - red_gold)

        for ev in frame.get("events") or []:
            etype = ev.get("type")
            pid = int(ev.get("participantId") or 0)
            if pid < 1 or pid > 10:
                continue

            if etype == "ITEM_PURCHASED":
                item_id = int(ev.get("itemId") or 0)
                ts_sec = int((ev.get("timestamp") or 0) // 1000)
                if item_id > 0:
                    raw_purchases[pid].append((ts_sec, item_id))
            elif etype == "ITEM_UNDO":
                before_id = int(ev.get("beforeId") or 0)
                # Remove a compra desfeita mais recente daquele item.
                plist = raw_purchases[pid]
                for idx in range(len(plist) - 1, -1, -1):
                    if plist[idx][1] == before_id:
                        plist.pop(idx)
                        break
            elif etype == "SKILL_LEVEL_UP":
                slot = _SKILL_SLOT_MAP.get(int(ev.get("skillSlot") or 0))
                if slot and len(skills[pid]) < 18:
                    skills[pid].append(slot)

    result["goldDiffSeries"] = gold_diff_series or [0]
    result["maxLeadBlue"] = max([0, *gold_diff_series])
    result["maxLeadRed"] = max([0, *(-g for g in gold_diff_series)])

    # Agrupa compras proximas (ate 18s na mesma ida a base) para a linha do tempo visual.
    for pid in range(1, 11):
        buckets: list[dict[str, Any]] = []
        for ts_sec, item_id in raw_purchases[pid]:
            icon = item_icon_url(item_id)
            entry = {"id": item_id, "iconUrl": icon}
            if buckets and (ts_sec - buckets[-1]["timestampSec"]) <= 18:
                buckets[-1]["items"].append(entry)
            else:
                buckets.append(
                    {
                        "timestampSec": ts_sec,
                        "timeLabel": _fmt_mmss(ts_sec),
                        "items": [entry],
                    }
                )
        result["itemTimeline"][pid] = buckets
        result["skillOrder"][pid] = skills[pid]

    # GD@15 e CSD@15 por oponente de mesma rota quando a partida chegou a 15 min.
    if len(frames) > 15:
        pf15 = frames[15].get("participantFrames") or {}
        by_side_role: dict[tuple[int, str], int] = {}
        for idx, p in enumerate(participants_raw):
            pid = int(p.get("participantId") or (idx + 1))
            side = int(p.get("teamId") or (100 if pid <= 5 else 200))
            pos = POSITION_TO_ROLE.get(str(p.get("teamPosition") or p.get("individualPosition") or "").upper(), "")
            if pos and (side, pos) not in by_side_role:
                by_side_role[(side, pos)] = pid

        for role in _DEFAULT_ROLES:
            b_pid = by_side_role.get((100, role))
            r_pid = by_side_role.get((200, role))
            if b_pid and r_pid:
                bf = pf15.get(str(b_pid)) or {}
                rf = pf15.get(str(r_pid)) or {}
                bg = int(bf.get("totalGold") or 0)
                rg = int(rf.get("totalGold") or 0)
                bcs = int(bf.get("minionsKilled") or 0) + int(bf.get("jungleMinionsKilled") or 0)
                rcs = int(rf.get("minionsKilled") or 0) + int(rf.get("jungleMinionsKilled") or 0)
                result["gd15"][b_pid] = bg - rg
                result["gd15"][r_pid] = rg - bg
                result["csd15"][b_pid] = bcs - rcs
                result["csd15"][r_pid] = rcs - bcs

    return result


def build_normalized_match(
    detail_json: dict[str, Any],
    timeline_json: dict[str, Any] | None,
    *,
    region: str,
    ranks_by_puuid: dict[str, str],
) -> dict[str, Any] | None:
    """Converte o JSON bruto da Riot (match-v5 + timeline) para o formato rico do banco/UI."""
    metadata = detail_json.get("metadata") or {}
    info = detail_json.get("info") or {}

    match_id = str(metadata.get("matchId") or info.get("gameId") or "").strip()
    queue_id = int(info.get("queueId") or 0)
    if not match_id or queue_id not in ALLOWED_QUEUES:
        return None

    duration_sec = int(info.get("gameDuration") or 0)
    if duration_sec < 120:
        # Ignora partidas abortadas/invalidas com menos de 2 minutos.
        return None

    start_ms = int(info.get("gameStartTimestamp") or info.get("gameCreation") or 0)
    started_at = (
        datetime.fromtimestamp(start_ms / 1000.0, tz=timezone.utc)
        if start_ms > 0
        else datetime.now(timezone.utc)
    )
    patch = _extract_patch(str(info.get("gameVersion") or ""))
    queue_name = ALLOWED_QUEUES[queue_id]

    participants_raw: list[dict[str, Any]] = list(info.get("participants") or [])
    if len(participants_raw) < 2:
        return None

    tl = parse_timeline_data(timeline_json, participants_raw)

    # Resumo de objetivos e bans por lado (100 = Azul, 200 = Vermelho)
    teams_meta: dict[int, dict[str, Any]] = {
        100: {
            "side": 100,
            "label": "TIME AZUL",
            "win": False,
            "kills": 0,
            "deaths": 0,
            "assists": 0,
            "totalGold": 0,
            "objectives": {
                "towers": 0,
                "inhibitors": 0,
                "barons": 0,
                "dragons": 0,
                "voidgrubs": 0,
                "heralds": 0,
            },
            "bans": [],
        },
        200: {
            "side": 200,
            "label": "TIME VERMELHO",
            "win": False,
            "kills": 0,
            "deaths": 0,
            "assists": 0,
            "totalGold": 0,
            "objectives": {
                "towers": 0,
                "inhibitors": 0,
                "barons": 0,
                "dragons": 0,
                "voidgrubs": 0,
                "heralds": 0,
            },
            "bans": [],
        },
    }

    for t in info.get("teams") or []:
        tid = int(t.get("teamId") or 0)
        if tid not in teams_meta:
            continue
        teams_meta[tid]["win"] = bool(t.get("win"))
        objs = t.get("objectives") or {}
        teams_meta[tid]["objectives"] = {
            "towers": int((objs.get("tower") or {}).get("kills") or 0),
            "inhibitors": int((objs.get("inhibitor") or {}).get("kills") or 0),
            "barons": int((objs.get("baron") or {}).get("kills") or 0),
            "dragons": int((objs.get("dragon") or {}).get("kills") or 0),
            "voidgrubs": int((objs.get("horde") or {}).get("kills") or 0),
            "heralds": int((objs.get("riftHerald") or {}).get("kills") or 0),
        }
        bans_out: list[dict[str, Any]] = []
        for b in t.get("bans") or []:
            cid = int(b.get("championId") or 0)
            if cid > 0:
                cinfo = champion_info(champ_id=cid)
                bans_out.append(
                    {"championId": cid, "championName": cinfo["name"], "iconUrl": cinfo["iconUrl"]}
                )
            else:
                bans_out.append({"championId": 0, "championName": "", "iconUrl": ""})
        teams_meta[tid]["bans"] = bans_out

    # Primeira passada para somar kills/deaths/assists/gold de cada lado
    for idx, p in enumerate(participants_raw):
        side = int(p.get("teamId") or (100 if idx < 5 else 200))
        if side not in teams_meta:
            continue
        teams_meta[side]["kills"] += int(p.get("kills") or 0)
        teams_meta[side]["deaths"] += int(p.get("deaths") or 0)
        teams_meta[side]["assists"] += int(p.get("assists") or 0)
        teams_meta[side]["totalGold"] += int(p.get("goldEarned") or 0)

    participants_out: list[dict[str, Any]] = []
    for idx, p in enumerate(participants_raw):
        pid = int(p.get("participantId") or (idx + 1))
        side = int(p.get("teamId") or (100 if idx < 5 else 200))
        puuid = str(p.get("puuid") or f"anon_{match_id}_{pid}")
        nick = str(p.get("riotIdGameName") or p.get("summonerName") or f"Jogador {pid}").strip()
        tag = str(p.get("riotIdTagline") or region).strip()
        display_name = f"{nick}#{tag}" if tag else nick

        raw_pos = str(p.get("teamPosition") or p.get("individualPosition") or "").upper()
        lane = POSITION_TO_ROLE.get(raw_pos, _DEFAULT_ROLES[idx % 5])

        champ_id = int(p.get("championId") or 0)
        champ_key_raw = str(p.get("championName") or "")
        cinfo = champion_info(champ_id=champ_id, champ_key=champ_key_raw)

        kills = int(p.get("kills") or 0)
        deaths = int(p.get("deaths") or 0)
        assists = int(p.get("assists") or 0)
        team_kills = max(1, int(teams_meta.get(side, {}).get("kills") or 0))
        kp = round(100.0 * (kills + assists) / team_kills)

        cs = int(p.get("totalMinionsKilled") or 0) + int(p.get("neutralMinionsKilled") or 0)
        gold = int(p.get("goldEarned") or 0)
        vision = int(p.get("visionScore") or 0)
        dmg_champs = int(p.get("totalDamageDealtToChampions") or 0)
        dmg_struct = int(p.get("damageDealtToBuildings") or p.get("damageDealtToTurrets") or 0)
        dmg_obj = int(p.get("damageDealtToObjectives") or 0)

        perks = p.get("perks") or {}
        styles = perks.get("styles") or []
        primary_style = int(styles[0].get("style") or 0) if len(styles) >= 1 else 0
        primary_sels = (styles[0].get("selections") or []) if len(styles) >= 1 else []
        keystone_id = int(primary_sels[0].get("perk") or 0) if primary_sels else 0
        sub_style = int(styles[1].get("style") or 0) if len(styles) >= 2 else 0

        items_list = []
        for slot_i in range(7):
            iid = int(p.get(f"item{slot_i}") or 0)
            items_list.append({"id": iid, "iconUrl": item_icon_url(iid)})

        elo = ranks_by_puuid.get(puuid) or "Sem liga"
        if elo == "Sem elo":
            elo = "Sem liga"

        participants_out.append(
            {
                "participantId": pid,
                "puuid": puuid,
                "nick": nick,
                "tag": tag,
                "displayName": display_name,
                "side": side,
                "lane": lane,
                "win": bool(p.get("win", teams_meta.get(side, {}).get("win", False))),
                "elo": elo,
                "partyId": int(p.get("partyId") or 0),
                "isTeamMember": False,
                "championId": cinfo["id"],
                "championKey": cinfo["key"],
                "championName": cinfo["name"],
                "championIcon": cinfo["iconUrl"],
                "level": int(p.get("champLevel") or 1),
                "kills": kills,
                "deaths": deaths,
                "assists": assists,
                "killParticipation": kp,
                "cs": cs,
                "gold": gold,
                "visionScore": vision,
                "wardsPlaced": int(p.get("wardsPlaced") or 0),
                "wardsKilled": int(p.get("wardsKilled") or 0),
                "controlWards": int(p.get("visionWardsBoughtInGame") or 0),
                "damageToChampions": dmg_champs,
                "damageToStructures": dmg_struct,
                "damageToObjectives": dmg_obj,
                "gd15": tl["gd15"].get(pid),
                "csd15": tl["csd15"].get(pid),
                "spells": [
                    spell_info(int(p.get("summoner1Id") or 4)),
                    spell_info(int(p.get("summoner2Id") or 12)),
                ],
                "runes": rune_info(keystone_id, primary_style, sub_style),
                "items": items_list,
                "itemTimeline": tl["itemTimeline"].get(pid, []),
                "skillOrder": tl["skillOrder"].get(pid, []),
                "abilities": cinfo["abilities"],
            }
        )

    # Ordena cada lado na sequencia Top -> Jungle -> Mid -> ADC -> Sup
    participants_out.sort(
        key=lambda x: (x["side"], ROLE_SORT_ORDER.get(x["lane"], 9), x["participantId"])
    )

    return {
        "id": match_id,
        "region": region.upper(),
        "queueId": queue_id,
        "queueName": queue_name,
        "patch": patch,
        "startedAt": started_at,
        "date": _fmt_date_br(started_at),
        "timestamp": started_at.isoformat(),
        "durationSec": duration_sec,
        "duration": _fmt_mmss(duration_sec),
        "teams": {"100": teams_meta[100], "200": teams_meta[200]},
        "participants": participants_out,
        "goldDiffSeries": tl["goldDiffSeries"],
        "maxLeadBlue": tl["maxLeadBlue"],
        "maxLeadRed": tl["maxLeadRed"],
    }


async def _persist_normalized_match_for_team(
    db: Database,
    normalized: dict[str, Any],
    *,
    team_id: int,
    team_member_puuids: set[str],
) -> bool:
    """Grava a partida e vincula ao time SE houver >= 2 membros do time no mesmo lado."""
    side_members: dict[int, list[dict[str, Any]]] = {100: [], 200: []}
    for p in normalized["participants"]:
        if p["puuid"] in team_member_puuids:
            side_members[p["side"]].append(p)

    # Escolhe o lado com 2 ou mais membros do time jogando juntos.
    ally_side = 0
    if len(side_members[100]) >= 2 and len(side_members[100]) >= len(side_members[200]):
        ally_side = 100
    elif len(side_members[200]) >= 2:
        ally_side = 200
    else:
        return False

    together = side_members[ally_side]
    ally_team_meta = normalized["teams"][str(ally_side)]
    win = bool(ally_team_meta["win"])
    l_hash = _lineup_hash([m["puuid"] for m in together])

    if ally_side == 100:
        max_lead = normalized["maxLeadBlue"]
        max_deficit = normalized["maxLeadRed"]
    else:
        max_lead = normalized["maxLeadRed"]
        max_deficit = normalized["maxLeadBlue"]

    # Prepara copia serializavel (sem objeto datetime cru) para detalhes_json
    detalhes_payload = {k: v for k, v in normalized.items() if k != "startedAt"}

    async with db.transaction() as conn:
        # 1) Garante todos os 10 atletas e os campeoes usados para respeitar FKs
        for p in normalized["participants"]:
            elo_to_save = "" if p["elo"] in ("", "Sem liga", "Sem elo") else p["elo"]
            await conn.execute(
                """
                INSERT INTO atletas (puuid, nick, tag, regiao, nivel, elo_maior, icone_url)
                VALUES ($1, $2, $3, $4, $5, $6, '')
                ON CONFLICT (puuid) DO UPDATE SET
                    nick = EXCLUDED.nick,
                    tag = EXCLUDED.tag,
                    elo_maior = CASE WHEN EXCLUDED.elo_maior <> '' THEN EXCLUDED.elo_maior ELSE atletas.elo_maior END,
                    atualizado_em = NOW()
                """,
                p["puuid"],
                p["nick"][:64],
                (p["tag"] or normalized["region"])[:16],
                normalized["region"] if normalized["region"] in ("BR", "NA", "EUW", "EUNE", "LAN", "KR") else "BR",
                max(1, int(p["level"] or 1)),
                elo_to_save,
            )
            if p["championId"] > 0:
                await conn.execute(
                    """
                    INSERT INTO campeoes (id, chave, nome, icone_url, patch)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    p["championId"],
                    p["championKey"],
                    p["championName"],
                    p["championIcon"],
                    normalized["patch"],
                )

        # 2) Grava partida (idempotente)
        await conn.execute(
            """
            INSERT INTO partidas (id, regiao, fila_id, modo_jogo, patch, duracao_seg, inicio_em, detalhes_json)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)
            ON CONFLICT (id) DO UPDATE SET
                modo_jogo = EXCLUDED.modo_jogo,
                detalhes_json = EXCLUDED.detalhes_json
            """,
            normalized["id"],
            normalized["region"],
            normalized["queueId"],
            normalized["queueName"],
            normalized["patch"],
            normalized["durationSec"],
            normalized["startedAt"],
            json.dumps(detalhes_payload, ensure_ascii=False),
        )

        # 3) Participantes relacionais
        for p in normalized["participants"]:
            await conn.execute(
                """
                INSERT INTO partida_participantes (
                    partida_id, atleta_puuid, lado, campeao_id, rota, vitoria,
                    abates, mortes, assistencias, farm, ouro, dano_campeoes, visao, gd_15, csd_15
                )
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                ON CONFLICT (partida_id, atleta_puuid) DO UPDATE SET
                    vitoria = EXCLUDED.vitoria,
                    abates = EXCLUDED.abates,
                    mortes = EXCLUDED.mortes,
                    assistencias = EXCLUDED.assistencias,
                    farm = EXCLUDED.farm,
                    ouro = EXCLUDED.ouro,
                    dano_campeoes = EXCLUDED.dano_campeoes,
                    visao = EXCLUDED.visao,
                    gd_15 = EXCLUDED.gd_15,
                    csd_15 = EXCLUDED.csd_15
                """,
                normalized["id"],
                p["puuid"],
                p["side"],
                p["championId"] if p["championId"] > 0 else None,
                p["lane"],
                p["win"],
                p["kills"],
                p["deaths"],
                p["assists"],
                p["cs"],
                p["gold"],
                p["damageToChampions"],
                p["visionScore"],
                p["gd15"],
                p["csd15"],
            )

        # 4) Resumo do time na partida (PK partida_id + time_id evita qualquer repeticao!)
        await conn.execute(
            """
            INSERT INTO partida_time_resumo (
                partida_id, time_id, lado, vitoria, lineup_hash, membros_qtd,
                abates_time, mortes_time, assistencias_time, ouro_time,
                maior_vantagem_ouro, maior_desvantagem_ouro
            )
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
            ON CONFLICT (partida_id, time_id) DO UPDATE SET
                lado = EXCLUDED.lado,
                vitoria = EXCLUDED.vitoria,
                lineup_hash = EXCLUDED.lineup_hash,
                membros_qtd = EXCLUDED.membros_qtd,
                abates_time = EXCLUDED.abates_time,
                mortes_time = EXCLUDED.mortes_time,
                assistencias_time = EXCLUDED.assistencias_time,
                ouro_time = EXCLUDED.ouro_time,
                maior_vantagem_ouro = EXCLUDED.maior_vantagem_ouro,
                maior_desvantagem_ouro = EXCLUDED.maior_desvantagem_ouro
            """,
            normalized["id"],
            team_id,
            ally_side,
            win,
            l_hash,
            len(together),
            ally_team_meta["kills"],
            ally_team_meta["deaths"],
            ally_team_meta["assists"],
            ally_team_meta["totalGold"],
            max_lead,
            max_deficit,
        )

        # 5) Membros do time que jogaram juntos nesta partida
        await conn.execute(
            "DELETE FROM partida_time_membros WHERE partida_id = $1 AND time_id = $2",
            normalized["id"],
            team_id,
        )
        for m in together:
            await conn.execute(
                """
                INSERT INTO partida_time_membros (
                    partida_id, time_id, atleta_puuid, campeao_chave, campeao_nome,
                    campeao_icone, rota, abates, mortes, assistencias
                )
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)
                """,
                normalized["id"],
                team_id,
                m["puuid"],
                m["championKey"],
                m["championName"],
                m["championIcon"],
                m["lane"],
                m["kills"],
                m["deaths"],
                m["assistencias"] if "assistencias" in m else m["assists"],
            )

    return True


def _generate_fake_match_bundle(
    team_id: int,
    match_idx: int,
    team_members: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Gera uma partida simulada realista (Normal, Flex ou Solo/Duo) usando o elenco real."""
    rng = random.Random(f"lider-team-{team_id}-match-{match_idx}")
    queues = [440, 400, 420, 440, 400, 490]
    queue_id = queues[match_idx % len(queues)]

    # Solo/Duo permite ate 2 membros juntos; Normal e Flex usam de 2 ate todos (max 5).
    max_group = 2 if queue_id == 420 else min(5, len(team_members))
    group_size = 2 if max_group <= 2 else rng.randint(2, max_group)
    chosen_members = team_members[:group_size]

    ally_side = 100 if (match_idx % 3 != 2) else 200
    enemy_side = 200 if ally_side == 100 else 100
    ally_win = (match_idx % 5) not in (1, 4)

    duration_min = rng.randint(24, 42)
    duration_sec = duration_min * 60 + rng.randint(5, 54)
    started_ms = int(
        (datetime.now(timezone.utc) - timedelta(hours=6 * match_idx + rng.randint(1, 4))).timestamp()
        * 1000
    )

    champ_pool_by_role = {
        "Top": ["Aatrox", "Camille", "Ornn", "Renekton", "Gnar", "KSante", "Illaoi"],
        "Jungle": ["LeeSin", "Sejuani", "Viego", "JarvanIV", "Graves", "Maokai", "Vi"],
        "Mid": ["Ahri", "Orianna", "Azir", "Sylas", "Viktor", "TwistedFate", "Yone"],
        "ADC": ["Jinx", "Kaisa", "Ezreal", "Xayah", "Caitlyn", "Lucian", "MissFortune"],
        "Sup": ["Nautilus", "Rell", "Thresh", "Lulu", "Rakan", "Braum", "Nami"],
    }
    completed_items = [3071, 3153, 3031, 3089, 3157, 3026, 3068, 3078, 3111, 3006, 3020, 3190]
    starter_items = [1055, 1056, 1054, 2003, 1001, 1036, 1028]
    trinkets = [3340, 3364, 3363]
    keystones = [8010, 8005, 8112, 8214, 8229, 8437, 8439, 8369]
    styles = [8000, 8100, 8200, 8300, 8400]
    fake_elos = ["Prata I", "Ouro II", "Platina III", "Esmeralda III", "Esmeralda I", "Diamante IV", "Diamante II"]

    used_champs: set[str] = set()

    def pick_champ(role: str) -> dict[str, Any]:
        candidates = [c for c in champ_pool_by_role[role] if c not in used_champs] or champ_pool_by_role[role]
        ckey = rng.choice(candidates)
        used_champs.add(ckey)
        return champion_info(champ_key=ckey)

    # Mapeia membros escolhidos nas rotas sem colidir
    ally_slots: dict[str, dict[str, Any]] = {}
    for m in chosen_members:
        preferred = m.get("role") if m.get("role") in _DEFAULT_ROLES else ""
        slot = preferred if (preferred and preferred not in ally_slots) else next(
            r for r in _DEFAULT_ROLES if r not in ally_slots
        )
        ally_slots[slot] = m

    participants_raw: list[dict[str, Any]] = []
    ranks_map: dict[str, str] = {}
    pos_codes = {"Top": "TOP", "Jungle": "JUNGLE", "Mid": "MIDDLE", "ADC": "BOTTOM", "Sup": "UTILITY"}

    pid_counter = 1
    for side in (100, 200):
        side_win = ally_win if side == ally_side else (not ally_win)
        for role in _DEFAULT_ROLES:
            is_ally_member = (side == ally_side) and (role in ally_slots)
            cinfo = pick_champ(role)
            if is_ally_member:
                mem = ally_slots[role]
                puuid = mem["puuid"]
                nick = mem["nick"]
                tag = mem["tag"]
                ranks_map[puuid] = mem.get("elo") or rng.choice(fake_elos)
                party_id = 1
            else:
                puuid = f"fake_rnd_{team_id}_{match_idx}_{pid_counter}"
                nick = f"Invocador{rng.randint(10, 99)}{role[:2]}"
                tag = "BR1"
                ranks_map[puuid] = rng.choice(fake_elos + ["Sem liga"])
                party_id = 2 if (side == enemy_side and role in ("ADC", "Sup")) else 0

            kills = rng.randint(4, 14) if side_win else rng.randint(1, 9)
            deaths = rng.randint(1, 6) if side_win else rng.randint(4, 11)
            assists = rng.randint(6, 18) if role in ("Jungle", "Sup") else rng.randint(3, 12)
            cs = rng.randint(35, 70) if role == "Sup" else int(duration_min * rng.uniform(6.2, 8.8))
            gold = 6500 + kills * 320 + assists * 140 + cs * 21
            items = rng.sample(completed_items, 6)
            p_style = rng.choice(styles)
            s_style = rng.choice([s for s in styles if s != p_style])

            participants_raw.append(
                {
                    "participantId": pid_counter,
                    "teamId": side,
                    "puuid": puuid,
                    "riotIdGameName": nick,
                    "riotIdTagline": tag,
                    "teamPosition": pos_codes[role],
                    "championId": cinfo["id"],
                    "championName": cinfo["key"],
                    "champLevel": min(18, max(13, duration_min // 2 + 3)),
                    "win": side_win,
                    "partyId": party_id,
                    "kills": kills,
                    "deaths": deaths,
                    "assists": assists,
                    "totalMinionsKilled": cs,
                    "neutralMinionsKilled": int(cs * 0.7) if role == "Jungle" else 0,
                    "goldEarned": gold,
                    "visionScore": rng.randint(55, 110) if role == "Sup" else rng.randint(18, 48),
                    "wardsPlaced": rng.randint(18, 42) if role == "Sup" else rng.randint(6, 16),
                    "wardsKilled": rng.randint(5, 16) if role == "Sup" else rng.randint(1, 7),
                    "visionWardsBoughtInGame": rng.randint(3, 9) if role == "Sup" else rng.randint(1, 4),
                    "totalDamageDealtToChampions": rng.randint(14000, 48000) if role != "Sup" else rng.randint(6000, 16000),
                    "damageDealtToBuildings": rng.randint(2500, 12000) if side_win else rng.randint(400, 4500),
                    "damageDealtToObjectives": rng.randint(12000, 38000) if role in ("Jungle", "ADC") else rng.randint(2000, 14000),
                    "summoner1Id": 4,
                    "summoner2Id": 11 if role == "Jungle" else (12 if role in ("Top", "Mid") else (7 if role == "ADC" else 14)),
                    "perks": {
                        "styles": [
                            {"style": p_style, "selections": [{"perk": rng.choice(keystones)}]},
                            {"style": s_style, "selections": []},
                        ]
                    },
                    "item0": items[0],
                    "item1": items[1],
                    "item2": items[2],
                    "item3": items[3],
                    "item4": items[4],
                    "item5": items[5],
                    "item6": trinkets[1 if role in ("Jungle", "Sup") else 0],
                }
            )
            pid_counter += 1

    # Objetivos e bans dos dois lados
    all_champ_ids = [champion_info(champ_key=k)["id"] for lst in champ_pool_by_role.values() for k in lst]
    ban_ids = rng.sample(all_champ_ids, 10)

    def make_team_obj(side: int, idx_offset: int) -> dict[str, Any]:
        w = ally_win if side == ally_side else (not ally_win)
        return {
            "teamId": side,
            "win": w,
            "objectives": {
                "tower": {"kills": rng.randint(7, 11) if w else rng.randint(1, 5)},
                "inhibitor": {"kills": rng.randint(1, 3) if w else rng.randint(0, 1)},
                "baron": {"kills": rng.randint(1, 2) if w else rng.randint(0, 1)},
                "dragon": {"kills": rng.randint(2, 4) if w else rng.randint(0, 2)},
                "horde": {"kills": rng.randint(3, 6) if w else rng.randint(0, 3)},
                "riftHerald": {"kills": 1 if w else 0},
            },
            "bans": [{"championId": ban_ids[idx_offset + i], "pickTurn": i + 1} for i in range(5)],
        }

    # Timeline minuto a minuto (ouro, compras e habilidades 1..18)
    frames: list[dict[str, Any]] = []
    skill_template = [1, 2, 3, 1, 1, 4, 1, 2, 1, 2, 4, 2, 2, 3, 3, 4, 3, 3]
    drift = 0
    blue_won = (ally_side == 100 and ally_win) or (ally_side == 200 and not ally_win)

    for minute in range(duration_min + 1):
        drift += rng.randint(-650, 850) + (160 if blue_won else -160)
        pframes: dict[str, Any] = {}
        base_gold = 500 + minute * 360
        for pid in range(1, 11):
            share = (drift // 5) if pid <= 5 else (-drift // 5)
            pframes[str(pid)] = {
                "totalGold": max(500, base_gold + share + rng.randint(-120, 120)),
                "minionsKilled": minute * 6,
                "jungleMinionsKilled": minute * 2 if pid in (2, 7) else 0,
            }

        events: list[dict[str, Any]] = []
        if minute == 0:
            for pid in range(1, 11):
                events.append({"type": "ITEM_PURCHASED", "participantId": pid, "itemId": starter_items[pid % len(starter_items)], "timestamp": 4000})
                events.append({"type": "ITEM_PURCHASED", "participantId": pid, "itemId": 2003, "timestamp": 5000})
        elif minute in (4, 8, 13, 18, 23, 28, 33) and minute <= duration_min:
            ts_base = minute * 60 * 1000 + rng.randint(2000, 25000)
            for pid in range(1, 11):
                p_obj = participants_raw[pid - 1]
                slot_idx = min(5, [4, 8, 13, 18, 23, 28, 33].index(minute))
                events.append(
                    {
                        "type": "ITEM_PURCHASED",
                        "participantId": pid,
                        "itemId": p_obj[f"item{slot_idx}"],
                        "timestamp": ts_base,
                    }
                )
                if minute == 4:
                    events.append(
                        {"type": "ITEM_PURCHASED", "participantId": pid, "itemId": 1001, "timestamp": ts_base + 3000}
                    )

        if 1 <= minute <= 18:
            for pid in range(1, 11):
                events.append(
                    {
                        "type": "SKILL_LEVEL_UP",
                        "participantId": pid,
                        "skillSlot": skill_template[minute - 1],
                        "timestamp": minute * 60 * 1000,
                    }
                )

        frames.append({"participantFrames": pframes, "events": events})

    match_id = f"BR1_FAKE_{team_id}_{1000 + match_idx}"
    detail = {
        "metadata": {"matchId": match_id},
        "info": {
            "gameId": 1000 + match_idx,
            "queueId": queue_id,
            "gameVersion": "15.15.1",
            "gameDuration": duration_sec,
            "gameStartTimestamp": started_ms,
            "teams": [make_team_obj(100, 0), make_team_obj(200, 5)],
            "participants": participants_raw,
        },
    }
    timeline = {"info": {"frames": frames}}
    return detail, timeline, ranks_map


async def _load_team_members(db: Database, team_id: int) -> list[dict[str, Any]]:
    rows = await db.fetch(
        """
        SELECT a.puuid, a.nick, a.tag, a.regiao, a.elo_maior, m.rota
        FROM time_membros m
        JOIN atletas a ON a.puuid = m.atleta_puuid
        WHERE m.time_id = $1
        ORDER BY m.ordem ASC
        """,
        team_id,
    )
    return [
        {
            "puuid": r["puuid"],
            "nick": r["nick"],
            "tag": r["tag"],
            "region": r["regiao"] or "BR",
            "elo": r["elo_maior"] or "",
            "role": r["rota"] or "",
        }
        for r in rows
    ]


async def sync_team_matches(
    db: Database,
    riot_client: RiotClient,
    *,
    user_id: int,
    raw_team_id: str,
) -> dict[str, Any]:
    """Sincroniza partidas (Normal, Solo/Duo, Flex) onde 2+ membros do time jogaram juntos."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    members = await _load_team_members(db, team_id)
    if len(members) < 2:
        return {"teamId": str(team_id), "syncedNew": 0, "totalMatches": 0}

    member_puuids = {m["puuid"] for m in members}
    region = members[0]["region"]
    synced_new = 0

    if riot_client.mode == "fake":
        existing_count = int(
            await db.fetchval(
                "SELECT COUNT(*) FROM partida_time_resumo WHERE time_id = $1",
                team_id,
            )
            or 0
        )
        if existing_count < 25:
            for idx in range(26):
                detail, timeline, ranks_map = _generate_fake_match_bundle(team_id, idx, members)
                norm = build_normalized_match(detail, timeline, region=region, ranks_by_puuid=ranks_map)
                if norm and await _persist_normalized_match_for_team(
                    db, norm, team_id=team_id, team_member_puuids=member_puuids
                ):
                    synced_new += 1
    else:
        # 1) Busca os ultimos 100 IDs de partidas de TODOS os membros em paralelo (reusando Keep-Alive)
        async with riot_client.session() as http_client:
            id_lists = await asyncio.gather(
                *(
                    riot_client.fetch_match_ids(
                        mem["puuid"], region=mem["region"], count=100, client=http_client
                    )
                    for mem in members
                )
            )

            appearance_counts: Counter[str] = Counter()
            for ids in id_lists:
                for mid in set(ids):
                    appearance_counts[mid] += 1

            # 2) Mantem APENAS partidas onde >= 2 membros do time estavam presentes!
            shared_candidates = [mid for mid, cnt in appearance_counts.items() if cnt >= 2]
            shared_candidates.sort(
                key=lambda x: int(x.split("_")[-1]) if x.split("_")[-1].isdigit() else 0,
                reverse=True,
            )

            already_rows = await db.fetch(
                "SELECT partida_id FROM partida_time_resumo WHERE time_id = $1",
                team_id,
            )
            already_linked = {r["partida_id"] for r in already_rows}
            pending_ids = [mid for mid in shared_candidates if mid not in already_linked][:MAX_NEW_MATCHES_PER_SYNC]

            if pending_ids:
                # Reaproveita partidas ja salvas em `partidas` (zero chamadas a Riot!)
                cached_rows = await db.fetch(
                    "SELECT id, detalhes_json FROM partidas WHERE id = ANY($1::varchar[]) AND detalhes_json IS NOT NULL",
                    pending_ids,
                )
                cached_by_id = {r["id"]: r["detalhes_json"] for r in cached_rows}
                to_download = [mid for mid in pending_ids if mid not in cached_by_id]

                for mid, cached_json in cached_by_id.items():
                    parsed = json.loads(cached_json) if isinstance(cached_json, str) else dict(cached_json)
                    parsed["startedAt"] = datetime.fromisoformat(parsed["timestamp"])
                    if await _persist_normalized_match_for_team(
                        db, parsed, team_id=team_id, team_member_puuids=member_puuids
                    ):
                        synced_new += 1

                # 3) Baixa detalhe + timeline em paralelo com concorrencia controlada (4 partidas por vez = ~8 req/s)
                # Nota: elos dos adversarios nao sao buscados aqui (sao resolvidos sob demanda ao abrir a partida,
                # deixando a sincronizacao 5x mais rapida e economizando cota da Riot API!).
                sem = asyncio.Semaphore(4)

                async def _download_one(mid: str) -> tuple[str, dict[str, Any] | None, dict[str, Any] | None]:
                    async with sem:
                        d, t = await riot_client.fetch_match_bundle(mid, region=region, client=http_client)
                        return mid, d, t

                downloaded = await asyncio.gather(*(_download_one(mid) for mid in to_download))

                ranks_cache: dict[str, str] = {m["puuid"]: m["elo"] for m in members if m["elo"]}
                for _mid, detail, timeline in downloaded:
                    if not detail:
                        continue
                    info = detail.get("info") or {}
                    if int(info.get("queueId") or 0) not in ALLOWED_QUEUES:
                        continue

                    parts = info.get("participants") or []
                    side_counts = Counter(
                        int(p.get("teamId") or 0)
                        for p in parts
                        if str(p.get("puuid") or "") in member_puuids
                    )
                    if max(side_counts.values(), default=0) < 2:
                        continue

                    part_puuids = [str(p.get("puuid") or "") for p in parts if p.get("puuid")]
                    db_ranks = await db.fetch(
                        "SELECT puuid, elo_maior FROM atletas WHERE puuid = ANY($1::varchar[]) AND elo_maior <> ''",
                        part_puuids,
                    )
                    for r in db_ranks:
                        ranks_cache[r["puuid"]] = r["elo_maior"]

                    norm = build_normalized_match(detail, timeline, region=region, ranks_by_puuid=ranks_cache)
                    if norm and await _persist_normalized_match_for_team(
                        db, norm, team_id=team_id, team_member_puuids=member_puuids
                    ):
                        synced_new += 1

    total_matches = int(
        await db.fetchval(
            "SELECT COUNT(*) FROM partida_time_resumo WHERE time_id = $1",
            team_id,
        )
        or 0
    )
    return {
        "teamId": str(team_id),
        "syncedNew": synced_new,
        "totalMatches": total_matches,
    }


async def list_team_matches(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
    limit: int = MAX_PAGE_SIZE,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista partidas conjuntas do time sem repeticao, ordenadas por data DESC (max 20 por pagina)."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    safe_limit = min(max(1, int(limit)), MAX_PAGE_SIZE)
    safe_offset = max(0, int(offset))

    total = int(
        await db.fetchval(
            "SELECT COUNT(*) FROM partida_time_resumo WHERE time_id = $1",
            team_id,
        )
        or 0
    )

    rows = await db.fetch(
        """
        SELECT p.id,
               p.fila_id AS "queueId",
               p.modo_jogo AS "queueName",
               p.patch,
               p.duracao_seg AS "durationSec",
               p.inicio_em AS "startedAt",
               ptr.lado AS "allySide",
               ptr.vitoria AS win,
               ptr.membros_qtd AS "togetherCount",
               ptr.abates_time AS "allyKills",
               ptr.mortes_time AS "allyDeaths",
               ptr.assistencias_time AS "allyAssists",
               ptr.ouro_time AS "allyGold",
               COALESCE(
                   json_agg(
                       json_build_object(
                           'puuid', ptm.atleta_puuid,
                           'nick', a.nick,
                           'tag', a.tag,
                           'role', ptm.rota,
                           'championKey', ptm.campeao_chave,
                           'championName', ptm.campeao_nome,
                           'championIcon', ptm.campeao_icone,
                           'kills', ptm.abates,
                           'deaths', ptm.mortes,
                           'assists', ptm.assistencias
                       )
                       ORDER BY ptm.rota ASC
                   ) FILTER (WHERE ptm.atleta_puuid IS NOT NULL),
                   '[]'::json
               ) AS "teamMembers"
        FROM partida_time_resumo ptr
        JOIN partidas p ON p.id = ptr.partida_id
        LEFT JOIN partida_time_membros ptm
               ON ptm.partida_id = ptr.partida_id AND ptm.time_id = ptr.time_id
        LEFT JOIN atletas a ON a.puuid = ptm.atleta_puuid
        WHERE ptr.time_id = $1
        GROUP BY p.id, ptr.partida_id, ptr.time_id
        ORDER BY p.inicio_em DESC, p.id DESC
        LIMIT $2 OFFSET $3
        """,
        team_id,
        safe_limit,
        safe_offset,
    )

    items: list[dict[str, Any]] = []
    for r in rows:
        raw_tm = r["teamMembers"]
        tm_list = json.loads(raw_tm) if isinstance(raw_tm, str) else list(raw_tm or [])
        started_at: datetime = r["startedAt"]
        items.append(
            {
                "id": r["id"],
                "queueId": int(r["queueId"]),
                "queueName": r["queueName"] or ALLOWED_QUEUES.get(int(r["queueId"]), "Partida"),
                "patch": r["patch"],
                "date": _fmt_date_br(started_at),
                "timestamp": started_at.isoformat(),
                "durationSec": int(r["durationSec"]),
                "duration": _fmt_mmss(int(r["durationSec"])),
                "allySide": int(r["allySide"]),
                "win": bool(r["win"]),
                "togetherCount": int(r["togetherCount"]),
                "allyKills": int(r["allyKills"]),
                "allyDeaths": int(r["allyDeaths"]),
                "allyAssists": int(r["allyAssists"]),
                "allyGold": int(r["allyGold"]),
                "teamMembers": tm_list,
            }
        )

    return {
        "matches": items,
        "total": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "hasMore": (safe_offset + len(items)) < total,
    }


async def get_team_match_detail(
    db: Database,
    riot_client: RiotClient | None = None,
    *,
    user_id: int,
    raw_team_id: str,
    match_id: str,
) -> dict[str, Any]:
    """Devolve todos os dados detalhados de uma partida do time, resolvendo elos sob demanda."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    row = await db.fetchrow(
        """
        SELECT p.detalhes_json, p.regiao, ptr.lado AS ally_side, ptr.vitoria AS win
        FROM partida_time_resumo ptr
        JOIN partidas p ON p.id = ptr.partida_id
        WHERE ptr.time_id = $1 AND ptr.partida_id = $2
        """,
        team_id,
        match_id.strip(),
    )
    if row is None or not row["detalhes_json"]:
        raise AppError(404, "Partida não encontrada para este time.")

    raw_detail = row["detalhes_json"]
    detail: dict[str, Any] = (
        json.loads(raw_detail) if isinstance(raw_detail, str) else dict(raw_detail)
    )
    region = str(row["regiao"] or detail.get("region") or "BR")

    members = await _load_team_members(db, team_id)
    member_puuids = {m["puuid"] for m in members}
    ally_side = int(row["ally_side"])

    # 1) Carrega elos ja salvos no banco para os 10 participantes
    participants = detail.get("participants") or []
    part_puuids = [str(p.get("puuid") or "") for p in participants if p.get("puuid")]
    elo_rows = await db.fetch(
        "SELECT puuid, elo_maior FROM atletas WHERE puuid = ANY($1::varchar[])",
        part_puuids,
    )
    latest_elos = {r["puuid"]: r["elo_maior"] for r in elo_rows if r["elo_maior"]}

    # 2) Resolve elos faltantes (ex.: adversarios) em paralelo via Riot league-v4 e salva em cache!
    missing_rank_puuids = [
        uid for uid in part_puuids
        if uid not in latest_elos and not uid.startswith("fake_")
    ]
    elos_updated = False
    if riot_client and riot_client.mode == "real" and missing_rank_puuids:
        fetched = await riot_client.fetch_ranks_batch(
            missing_rank_puuids, region=region, max_concurrency=5
        )
        if fetched:
            async with db.transaction() as conn:
                for uid, rank_label in fetched.items():
                    normalized_rank = "Sem liga" if rank_label == "Sem elo" else rank_label
                    latest_elos[uid] = normalized_rank
                    await conn.execute(
                        "UPDATE atletas SET elo_maior = $1, atualizado_em = NOW() WHERE puuid = $2",
                        normalized_rank,
                        uid,
                    )
            elos_updated = True

    # Detecta tambem duplas/grupos recorrentes fora do time nas partidas salvas (grupo 2+)
    co_rows = await db.fetch(
        """
        SELECT pp1.atleta_puuid AS p1, pp2.atleta_puuid AS p2, COUNT(*) AS cnt
        FROM partida_participantes pp1
        JOIN partida_participantes pp2
          ON pp1.partida_id = pp2.partida_id
         AND pp1.lado = pp2.lado
         AND pp1.atleta_puuid < pp2.atleta_puuid
        WHERE pp1.atleta_puuid = ANY($1::varchar[])
          AND pp2.atleta_puuid = ANY($1::varchar[])
        GROUP BY pp1.atleta_puuid, pp2.atleta_puuid
        HAVING COUNT(*) >= 2
        """,
        part_puuids,
    )
    # Agrupa pares não pertencentes ao Grupo 1 que jogaram >= 2 vezes juntos do mesmo lado
    adj: dict[str, set[str]] = defaultdict(set)
    for cr in co_rows:
        u, v = cr["p1"], cr["p2"]
        if u not in member_puuids and v not in member_puuids:
            adj[u].add(v)
            adj[v].add(u)

    inferred_party: dict[str, int] = {}
    next_group_id = 2
    for p in participants:
        uid = p.get("puuid", "")
        if uid in adj and uid not in inferred_party:
            # Verifica se tem parceiro no mesmo lado desta partida
            same_side_uids = {
                x.get("puuid", "") for x in participants if x.get("side") == p.get("side")
            }
            group_members = {uid} | (adj[uid] & same_side_uids)
            if len(group_members) >= 2:
                for gm in group_members:
                    inferred_party[gm] = next_group_id
                next_group_id += 1

    for p in participants:
        uid = p.get("puuid", "")
        is_tm = (uid in member_puuids) and (int(p.get("side") or 0) == ally_side)
        p["isTeamMember"] = is_tm
        if is_tm:
            p["partyId"] = 1
        elif not p.get("partyId") and uid in inferred_party:
            p["partyId"] = inferred_party[uid]

        if uid in latest_elos:
            elo_val = latest_elos[uid]
            p["elo"] = "Sem liga" if elo_val == "Sem elo" else elo_val

    if elos_updated:
        await db.execute(
            "UPDATE partidas SET detalhes_json = $1::jsonb WHERE id = $2",
            json.dumps(detail, ensure_ascii=False),
            match_id.strip(),
        )

    detail["allySide"] = ally_side
    detail["win"] = bool(row["win"])
    return detail


_GROUP_LABELS: dict[int, str] = {
    5: "Quinteto",
    4: "Quarteto",
    3: "Trio",
    2: "Duo",
}


async def get_team_summary(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
) -> dict[str, Any]:
    """Calcula Grupos reais (Quinteto/Quarteto/Trio/Duo) e Partidas Recentes do time."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)

    # 1) Agrupamento real por lineup_hash (quais membros do time jogaram juntos)
    lineup_rows = await db.fetch(
        """
        WITH match_lineups AS (
            SELECT ptr.partida_id,
                   ptr.lineup_hash,
                   ptr.membros_qtd,
                   ptr.vitoria,
                   COALESCE(
                       array_agg(a.nick ORDER BY COALESCE(tm.ordem, 99), a.nick),
                       ARRAY[]::varchar[]
                   ) AS nicks
            FROM partida_time_resumo ptr
            JOIN partida_time_membros ptm
              ON ptm.partida_id = ptr.partida_id AND ptm.time_id = ptr.time_id
            JOIN atletas a ON a.puuid = ptm.atleta_puuid
            LEFT JOIN time_membros tm
              ON tm.time_id = ptr.time_id AND tm.atleta_puuid = ptm.atleta_puuid
            WHERE ptr.time_id = $1
            GROUP BY ptr.partida_id, ptr.lineup_hash, ptr.membros_qtd, ptr.vitoria
        )
        SELECT lineup_hash,
               membros_qtd,
               nicks,
               COUNT(*)::int AS games,
               SUM(CASE WHEN vitoria THEN 1 ELSE 0 END)::int AS wins
        FROM match_lineups
        GROUP BY lineup_hash, membros_qtd, nicks
        ORDER BY membros_qtd DESC, games DESC, wins DESC
        """,
        team_id,
    )

    by_size: dict[int, list[dict[str, Any]]] = defaultdict(list)
    total_games = 0
    total_wins = 0
    for r in lineup_rows:
        sz = int(r["membros_qtd"])
        games = int(r["games"])
        wins = int(r["wins"])
        total_games += games
        total_wins += wins
        wr = round(100.0 * wins / games, 1) if games > 0 else 0.0
        by_size[sz].append(
            {
                "lineupHash": r["lineup_hash"],
                "members": list(r["nicks"] or []),
                "games": games,
                "wins": wins,
                "winRate": wr,
            }
        )

    groups_out: list[dict[str, Any]] = []
    for sz in sorted(by_size.keys(), reverse=True):
        groups_out.append(
            {
                "size": sz,
                "label": _GROUP_LABELS.get(sz, f"Grupo ({sz})"),
                "lineups": by_size[sz],
            }
        )

    # 2) Ultimas 15 partidas conjuntas reais para a aba Geral do Painel do Time
    recent_page = await list_team_matches(db, user_id=user_id, raw_team_id=str(team_id), limit=15, offset=0)
    recent_out: list[dict[str, Any]] = []
    for m in recent_page["matches"]:
        recent_out.append(
            {
                "id": m["id"],
                "date": m["date"],
                "queue": m["queueName"],
                "members": f"{m['togetherCount']} membros",
                "togetherCount": m["togetherCount"],
                "result": "Vitória" if m["win"] else "Derrota",
                "win": m["win"],
                "duration": m["duration"],
                "score": f"{m['allyKills']} / {m['allyDeaths']} / {m['allyAssists']}",
                "teamMembers": m["teamMembers"],
            }
        )

    updated_at = recent_page["matches"][0]["date"] if recent_page["matches"] else ""
    overall_wr = round(100.0 * total_wins / total_games, 1) if total_games > 0 else 0.0

    return {
        "teamId": str(team_id),
        "totalMatches": total_games,
        "wins": total_wins,
        "winRate": overall_wr,
        "updatedAt": updated_at,
        "groups": groups_out,
        "recentMatches": recent_out,
    }
