"""Testes de integracao e unitarios das estatisticas por temporada e campeoes com mais derrotas."""

from __future__ import annotations

import httpx
import pytest

from app.services.riot_client import RiotClient


def test_riot_client_rate_limit_header_guard() -> None:
    rc = RiotClient(mode="real", api_key="RGAPI-test")
    ok0, wait0 = rc.quota_status()
    assert ok0 is True and wait0 == 0

    # Simula aproximacao do limite de 2 minutos (96 de 100 requisicoes usadas)
    headers = httpx.Headers(
        {
            "X-App-Rate-Limit": "20:1,100:120",
            "X-App-Rate-Limit-Count": "5:1,96:120",
        }
    )
    rc._observe_rate_headers(headers)
    ok1, wait1 = rc.quota_status()
    assert ok1 is False
    assert wait1 >= 1


@pytest.mark.asyncio
async def test_unit_multi_account_roster_maps_and_schema() -> None:
    """Valida mapeamento canonico de contas secundarias -> principal e schemas sem depender do banco."""
    from app.schemas import AthleteAccountsSaveRequest, TeamSaveRequest
    from app.services.analysis_service import _build_roster_maps

    req = AthleteAccountsSaveRequest(
        primary={"nick": "  MainNick ", "tag": "#BR1"},
        altAccounts=[
            {"nick": " SmurfOne ", "tag": "#BR2"},
            {"nick": "SmurfTwo", "tag": "BR3"},
        ],
    )
    assert req.primary.nick == "MainNick"
    assert req.primary.tag == "BR1"
    assert len(req.altAccounts) == 2
    assert req.altAccounts[0].nick == "SmurfOne"
    assert req.altAccounts[0].tag == "BR2"

    ts = TeamSaveRequest(
        name="Shadow Ace",
        tag="SDA",
        members=[
            {
                "nick": "SDA Nenâmpago",
                "tag": "BR1",
                "role": "ADC",
                "altAccounts": [{"nick": "SmurfADC", "tag": "BR2"}],
            },
            {"nick": "SDA Nenâmpaga", "tag": "BR1", "role": "Sup"},
        ],
    )
    assert ts.members[0].altAccounts is not None
    assert ts.members[0].altAccounts[0].nick == "SmurfADC"

    roster = [
        {
            "puuid": "p_main_1",
            "nick": "SDA Nenâmpago",
            "allPuuids": ["p_main_1", "p_smurf_1a", "p_smurf_1b"],
        },
        {
            "puuid": "p_main_2",
            "nick": "SDA Nenâmpaga",
            "allPuuids": ["p_main_2"],
        },
    ]
    canon_puuids, all_raw, canon_by_raw, nick_by_canon = _build_roster_maps(roster)
    assert canon_puuids == ["p_main_1", "p_main_2"]
    assert all_raw == ["p_main_1", "p_smurf_1a", "p_smurf_1b", "p_main_2"]
    assert canon_by_raw["p_smurf_1a"] == "p_main_1"
    assert canon_by_raw["p_smurf_1b"] == "p_main_1"
    assert nick_by_canon[canon_by_raw["p_smurf_1a"]] == "SDA Nenâmpago"


@pytest.mark.asyncio
async def test_season_analysis_and_member_worst_champions(client: httpx.AsyncClient) -> None:
    reg = await client.post(
        "/auth/register",
        json={"email": "coach@lider.gg", "password": "Password123", "nick": "CoachTop", "tag": "BR1"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['accessToken']}"}

    team_resp = await client.post(
        "/teams",
        headers=headers,
        json={
            "name": "Alpha Season",
            "tag": "ALP",
            "members": [
                {"nick": "CoachTop", "tag": "BR1", "role": "Top"},
                {"nick": "JunglerX", "tag": "BR1", "role": "Jungle"},
                {"nick": "MidKing", "tag": "BR1", "role": "Mid"},
                {"nick": "AdcStar", "tag": "BR1", "role": "ADC"},
                {"nick": "SupGod", "tag": "BR1", "role": "Sup"},
            ],
        },
    )
    assert team_resp.status_code == 201
    team = team_resp.json()["team"]
    team_id = team["id"]
    first_member_id = team["members"][0]["id"]

    # Sincroniza partidas coletivas + individuais da temporada
    sync_resp = await client.post(f"/teams/{team_id}/sync", headers=headers)
    assert sync_resp.status_code == 200
    sb = sync_resp.json()
    assert sb["totalMatches"] == 26
    assert sb["totalSoloMatches"] == 20  # 5 membros x 4 partidas solo

    # 1) Analise consolidada da temporada
    an_resp = await client.get(f"/teams/{team_id}/analysis", headers=headers)
    assert an_resp.status_code == 200
    an = an_resp.json()
    assert an["totalTeamMatches"] == 26
    assert an["totalSoloMatches"] == 20
    assert len(an["availableSeasons"]) >= 1
    assert len(an["members"]) == 5

    stats = an["stats"]
    assert stats["overview"]["winRate"] > 0
    assert len(stats["radar"]) == 5
    assert len(stats["milestones"]) == 5
    assert stats["milestones"][0]["time"] != "—"
    assert len(stats["memberChampionLosses"]) == 5
    # Verifica que cada membro possui lista ordenada de campeoes em que mais perdeu
    for ml in stats["memberChampionLosses"]:
        worst = ml["worstOverall"]
        if len(worst) >= 2:
            assert worst[0]["losses"] >= worst[1]["losses"]

    assert len(an["records"]) == 6

    # 2) Estatisticas individuais do membro (Geral, Em Equipe e Solo + Campeoes que mais perde)
    pl_resp = await client.get(
        f"/teams/{team_id}/players/{first_member_id}/stats", headers=headers
    )
    assert pl_resp.status_code == 200
    pl = pl_resp.json()
    assert pl["id"] == first_member_id
    assert pl["games"] > pl["soloVsTeam"]["team"]["games"]
    assert pl["soloVsTeam"]["solo"]["games"] == 4
    assert pl["soloVsTeam"]["team"]["games"] > 0
    assert len(pl["pool"]) >= 1
    most_lost = pl["mostLostChampions"]
    assert all(c["losses"] >= 1 for c in most_lost)
    if len(most_lost) >= 2:
        assert most_lost[0]["losses"] >= most_lost[1]["losses"]


@pytest.mark.asyncio
async def test_multi_account_athlete_unification_and_live_nick_protection(
    client: httpx.AsyncClient,
) -> None:
    """Combina multiplas contas em um unico atleta (sempre usando o nick da conta principal)
    e garante que partidas antigas nunca sobrescrevam o nick atual oficial da conta."""
    from app.services import match_service

    reg = await client.post(
        "/auth/register",
        json={"email": "multi@lider.gg", "password": "Password123", "nick": "MainTop", "tag": "BR1"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['accessToken']}"}

    team_resp = await client.post(
        "/teams",
        headers=headers,
        json={
            "name": "Multi Account Squad",
            "tag": "MAS",
            "members": [
                {"nick": "MainTop", "tag": "BR1", "role": "Top"},
                {"nick": "MainJung", "tag": "BR1", "role": "Jungle"},
            ],
        },
    )
    assert team_resp.status_code == 201
    team = team_resp.json()["team"]
    team_id = int(team["id"])
    top_puuid = team["members"][0]["id"]
    jg_puuid = team["members"][1]["id"]

    # Descobre o PUUID deterministico que o RiotClient fake gera para a conta secundaria SmurfTop#BR2
    app = client._transport.app  # type: ignore[attr-defined]
    db = app.state.db
    rc: RiotClient = app.state.riot_client
    smurf_acc = await rc.resolve_account("SmurfTop", "BR2", "BR")
    smurf_puuid = smurf_acc.puuid

    def _make_raw_match(
        match_id: str,
        ally_players: list[tuple[str, str, str, str, int, str]],
        win: bool,
        ts_ms: int,
    ) -> dict[str, object]:
        parts = []
        pid = 1
        for uid, gname, gtag, pos, cid, cname in ally_players:
            parts.append(
                {
                    "participantId": pid,
                    "puuid": uid,
                    "riotIdGameName": gname,
                    "riotIdTagline": gtag,
                    "teamId": 100,
                    "teamPosition": pos,
                    "championId": cid,
                    "championName": cname,
                    "champLevel": 16,
                    "win": win,
                    "kills": 6 if win else 2,
                    "deaths": 2 if win else 7,
                    "assists": 8,
                    "totalMinionsKilled": 180,
                    "neutralMinionsKilled": 20,
                    "goldEarned": 13500,
                    "visionScore": 28,
                    "totalDamageDealtToChampions": 22000,
                    "damageDealtToBuildings": 3500,
                    "damageDealtToObjectives": 9000,
                    "summoner1Id": 4,
                    "summoner2Id": 12,
                    "item0": 3078,
                    "item6": 3340,
                    "perks": {"styles": [{"style": 8000, "selections": [{"perk": 8010}]}, {"style": 8400}]},
                }
            )
            pid += 1

        roles_fill = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
        while len([p for p in parts if p["teamId"] == 100]) < 5:
            idx = len([p for p in parts if p["teamId"] == 100])
            parts.append(
                {
                    "participantId": pid,
                    "puuid": f"ally_random_{match_id}_{idx}",
                    "riotIdGameName": f"AllyRand{idx}",
                    "riotIdTagline": "BR1",
                    "teamId": 100,
                    "teamPosition": roles_fill[idx],
                    "championId": 103,
                    "championName": "Ahri",
                    "champLevel": 15,
                    "win": win,
                    "kills": 4,
                    "deaths": 4,
                    "assists": 6,
                    "totalMinionsKilled": 160,
                    "neutralMinionsKilled": 0,
                    "goldEarned": 11000,
                    "visionScore": 20,
                    "totalDamageDealtToChampions": 16000,
                    "summoner1Id": 4,
                    "summoner2Id": 14,
                    "item0": 3157,
                    "item6": 3340,
                    "perks": {"styles": []},
                }
            )
            pid += 1

        for e_idx in range(5):
            parts.append(
                {
                    "participantId": pid,
                    "puuid": f"enemy_{match_id}_{e_idx}",
                    "riotIdGameName": f"Enemy{e_idx}",
                    "riotIdTagline": "BR1",
                    "teamId": 200,
                    "teamPosition": roles_fill[e_idx],
                    "championId": 266,
                    "championName": "Aatrox",
                    "champLevel": 15,
                    "win": not win,
                    "kills": 3,
                    "deaths": 5,
                    "assists": 4,
                    "totalMinionsKilled": 150,
                    "neutralMinionsKilled": 0,
                    "goldEarned": 10500,
                    "visionScore": 18,
                    "totalDamageDealtToChampions": 15000,
                    "summoner1Id": 4,
                    "summoner2Id": 12,
                    "item0": 3071,
                    "item6": 3340,
                    "perks": {"styles": []},
                }
            )
            pid += 1

        return {
            "metadata": {"matchId": match_id},
            "info": {
                "queueId": 440,
                "gameVersion": "16.5.1",
                "gameStartTimestamp": ts_ms,
                "gameDuration": 1800,
                "participants": parts,
                "teams": [
                    {
                        "teamId": 100,
                        "win": win,
                        "bans": [],
                        "objectives": {
                            "tower": {"kills": 8 if win else 2},
                            "inhibitor": {"kills": 1 if win else 0},
                            "dragon": {"kills": 3 if win else 1},
                            "baron": {"kills": 1 if win else 0},
                            "horde": {"kills": 3},
                            "riftHerald": {"kills": 1},
                        },
                    },
                    {
                        "teamId": 200,
                        "win": not win,
                        "bans": [],
                        "objectives": {
                            "tower": {"kills": 3 if win else 9},
                            "inhibitor": {"kills": 0 if win else 2},
                            "dragon": {"kills": 1 if win else 3},
                            "baron": {"kills": 0 if win else 1},
                            "horde": {"kills": 3},
                            "riftHerald": {"kills": 0},
                        },
                    },
                ],
            },
        }

    # Partida 1: MainTop (com nick historico antigo no payload da partida!) + MainJung -> Vitoria
    m1 = match_service.build_normalized_match(
        _make_raw_match(
            "BR1_900001",
            [
                (top_puuid, "NickAntigoDe2024", "OLD", "TOP", 114, "Fiora"),
                (jg_puuid, "MainJung", "BR1", "JUNGLE", 64, "LeeSin"),
            ],
            True,
            1772000000000,
        ),
        None,
        region="BR",
    )
    # Partida 2: SmurfTop (conta secundaria!) + MainJung -> Derrota de Fiora
    m2 = match_service.build_normalized_match(
        _make_raw_match(
            "BR1_900002",
            [
                (smurf_puuid, "SmurfTop", "BR2", "TOP", 114, "Fiora"),
                (jg_puuid, "MainJung", "BR1", "JUNGLE", 64, "LeeSin"),
            ],
            False,
            1772100000000,
        ),
        None,
        region="BR",
    )
    # Partida 3: SmurfTop jogando SOLO -> Derrota de Gwen
    m3 = match_service.build_normalized_match(
        _make_raw_match(
            "BR1_900003",
            [(smurf_puuid, "SmurfTop", "BR2", "TOP", 887, "Gwen")],
            False,
            1772200000000,
        ),
        None,
        region="BR",
    )
    assert m1 and m2 and m3

    initial_map = {top_puuid: top_puuid, jg_puuid: jg_puuid}
    await match_service._persist_normalized_match_for_team(
        db, m1, team_id=team_id, team_member_puuids=initial_map, allow_solo=True
    )
    # Partidas da smurf ja estao gravadas no banco (ou vem no sync), antes/depois do vinculo:
    await match_service._persist_normalized_match_for_team(
        db, m2, team_id=team_id, team_member_puuids={smurf_puuid: smurf_puuid}, allow_solo=True
    )
    await match_service._persist_normalized_match_for_team(
        db, m3, team_id=team_id, team_member_puuids={smurf_puuid: smurf_puuid}, allow_solo=True
    )

    # Garante que a partida antiga NAO sobrescreveu o nick atual "MainTop"!
    teams_check = (await client.get("/teams", headers=headers)).json()["teams"]
    assert teams_check[0]["members"][0]["nick"] == "MainTop"

    # Agora vincula SmurfTop#BR2 como CONTA SECUNDARIA do atleta MainTop#BR1!
    link_resp = await client.put(
        f"/teams/{team_id}/players/{top_puuid}/accounts",
        headers=headers,
        json={
            "primary": {"id": top_puuid, "nick": "MainTop", "tag": "BR1"},
            "altAccounts": [{"nick": "SmurfTop", "tag": "BR2"}],
        },
    )
    assert link_resp.status_code == 200
    linked_member = link_resp.json()["team"]["members"][0]
    assert linked_member["nick"] == "MainTop"
    assert len(linked_member["altAccounts"]) == 1
    assert linked_member["altAccounts"][0]["nick"] == "SmurfTop"

    # 1) Duo/Trio em /summary deve unir m1 + m2 em UM UNICO Duo com o nick da CONTA PRINCIPAL ("MainTop")!
    sum_resp = await client.get(f"/teams/{team_id}/summary", headers=headers)
    assert sum_resp.status_code == 200
    summary = sum_resp.json()
    assert summary["totalMatches"] == 2
    assert len(summary["groups"]) == 1
    duo_lineups = summary["groups"][0]["lineups"]
    assert len(duo_lineups) == 1
    assert duo_lineups[0]["members"] == ["MainTop", "MainJung"]
    assert duo_lineups[0]["games"] == 2

    # 2) Detalhe da partida jogada na smurf (BR1_900002) deve exibir o nick da conta principal ("MainTop")!
    det_resp = await client.get(f"/teams/{team_id}/matches/BR1_900002", headers=headers)
    assert det_resp.status_code == 200
    det_top = next(p for p in det_resp.json()["participants"] if p["puuid"] == smurf_puuid)
    assert det_top["isTeamMember"] is True
    assert det_top["nick"] == "MainTop"
    assert det_top["playedAsNick"] == "SmurfTop#BR2"

    # 3) Analise do time e estatisticas individuais do atleta somam m1 + m2 + m3 (3 jogos totais)!
    an_resp = await client.get(f"/teams/{team_id}/analysis?season=all", headers=headers)
    assert an_resp.status_code == 200
    an = an_resp.json()
    assert an["totalTeamMatches"] == 2
    assert an["totalSoloMatches"] == 1
    top_summary = next(m for m in an["members"] if m["id"] == top_puuid)
    assert top_summary["nick"] == "MainTop"
    assert top_summary["games"] == 3
    assert top_summary["teamGames"] == 2
    assert top_summary["soloGames"] == 1

    pl_resp = await client.get(
        f"/teams/{team_id}/players/{top_puuid}/stats?season=all", headers=headers
    )
    assert pl_resp.status_code == 200
    pl = pl_resp.json()
    assert pl["nick"] == "MainTop"
    assert pl["games"] == 3
    assert pl["soloVsTeam"]["team"]["games"] == 2
    assert pl["soloVsTeam"]["solo"]["games"] == 1
    assert len(pl["altAccounts"]) == 1

    # 4) Promove SmurfTop#BR2 a CONTA PRINCIPAL e coloca MainTop#BR1 como secundaria:
    swap_resp = await client.put(
        f"/teams/{team_id}/players/{top_puuid}/accounts",
        headers=headers,
        json={
            "primary": {"id": smurf_puuid, "nick": "SmurfTop", "tag": "BR2"},
            "altAccounts": [{"id": top_puuid, "nick": "MainTop", "tag": "BR1"}],
        },
    )
    assert swap_resp.status_code == 200
    assert swap_resp.json()["playerId"] == smurf_puuid

    sum_after = (await client.get(f"/teams/{team_id}/summary", headers=headers)).json()
    assert sum_after["groups"][0]["lineups"][0]["members"] == ["SmurfTop", "MainJung"]
    assert sum_after["groups"][0]["lineups"][0]["games"] == 2
