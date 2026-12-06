"""Testes unitarios e de integracao do Historico e Detalhe de Partidas."""

from __future__ import annotations

import httpx
import pytest

from app.services.match_service import (
    _generate_fake_match_bundle,
    build_normalized_match,
    parse_timeline_data,
)


def test_timeline_undo_and_skill_order_parsing() -> None:
    participants = [
        {"participantId": 1, "teamId": 100, "teamPosition": "TOP"},
        {"participantId": 6, "teamId": 200, "teamPosition": "TOP"},
    ]
    frames = []
    for m in range(17):
        pf = {
            str(i): {
                "totalGold": (5000 + m * 100) if i <= 5 else (4500 + m * 100),
                "minionsKilled": 120 if i == 1 else 100,
                "jungleMinionsKilled": 0,
            }
            for i in range(1, 11)
        }
        events = []
        if m == 0:
            # Compra espada longa (1036), pocao (2003), desfaz a pocao, compra bota (1001)
            events.extend(
                [
                    {"type": "ITEM_PURCHASED", "participantId": 1, "itemId": 1036, "timestamp": 4000},
                    {"type": "ITEM_PURCHASED", "participantId": 1, "itemId": 2003, "timestamp": 6000},
                    {"type": "ITEM_UNDO", "participantId": 1, "beforeId": 2003, "afterId": 0, "timestamp": 7000},
                    {"type": "ITEM_PURCHASED", "participantId": 1, "itemId": 1001, "timestamp": 9000},
                ]
            )
        if 1 <= m <= 4:
            events.append({"type": "SKILL_LEVEL_UP", "participantId": 1, "skillSlot": m, "timestamp": m * 60000})
        frames.append({"participantFrames": pf, "events": events})

    tl = parse_timeline_data({"info": {"frames": frames}}, participants)
    assert tl["goldDiffSeries"][0] == 2500
    assert tl["gd15"][1] == 500
    assert tl["gd15"][6] == -500
    assert tl["csd15"][1] == 20
    assert tl["skillOrder"][1] == ["Q", "W", "E", "R"]
    # A pocao desfeita (2003) nao aparece na cronologia final
    bought_ids = [it["id"] for bucket in tl["itemTimeline"][1] for it in bucket["items"]]
    assert bought_ids == [1036, 1001]


def test_fake_bundle_normalizes_all_required_fields() -> None:
    members = [
        {"puuid": "fake_p1", "nick": "PlayerOne", "tag": "BR1", "region": "BR", "elo": "Diamante II", "role": "Top"},
        {"puuid": "fake_p2", "nick": "PlayerTwo", "tag": "BR1", "region": "BR", "elo": "Esmeralda I", "role": "Jungle"},
        {"puuid": "fake_p3", "nick": "PlayerThree", "tag": "BR1", "region": "BR", "elo": "Platina II", "role": "Mid"},
    ]
    detail, timeline, ranks = _generate_fake_match_bundle(1, 0, members)
    norm = build_normalized_match(detail, timeline, region="BR", ranks_by_puuid=ranks)
    assert norm is not None
    assert len(norm["participants"]) == 10
    assert len(norm["goldDiffSeries"]) > 20
    for side in ("100", "200"):
        objs = norm["teams"][side]["objectives"]
        assert {"towers", "inhibitors", "barons", "dragons", "voidgrubs"}.issubset(objs.keys())
    p0 = norm["participants"][0]
    assert len(p0["items"]) == 7
    assert len(p0["spells"]) == 2
    assert len(p0["skillOrder"]) == 18
    assert len(p0["itemTimeline"]) >= 2
    assert p0["damageToChampions"] > 0
    assert p0["damageToStructures"] > 0
    assert p0["damageToObjectives"] > 0


@pytest.mark.asyncio
async def test_sync_pagination_dedup_and_match_detail_endpoint(client: httpx.AsyncClient) -> None:
    reg = await client.post(
        "/auth/register",
        json={"email": "hist@lider.gg", "password": "Password123", "nick": "Capitao", "tag": "BR1"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['accessToken']}"}

    team_resp = await client.post(
        "/teams",
        headers=headers,
        json={
            "name": "Lider Squad",
            "tag": "LDR",
            "members": [
                {"nick": "Capitao", "tag": "BR1", "role": "Top"},
                {"nick": "Selvagem", "tag": "BR1", "role": "Jungle"},
                {"nick": "Mago", "tag": "BR1", "role": "Mid"},
            ],
        },
    )
    assert team_resp.status_code == 201
    team_id = team_resp.json()["team"]["id"]

    # Sync gera 26 partidas simuladas (idempotente ao rodar 2x)
    s1 = await client.post(f"/teams/{team_id}/sync", headers=headers)
    assert s1.status_code == 200
    assert s1.json()["totalMatches"] == 26
    s2 = await client.post(f"/teams/{team_id}/sync", headers=headers)
    assert s2.json()["totalMatches"] == 26
    assert s2.json()["syncedNew"] == 0

    # Pagina 1: maximo 20, sem repeticao, ordenada por data DESC
    p1 = await client.get(f"/teams/{team_id}/matches?limit=20&offset=0", headers=headers)
    assert p1.status_code == 200
    b1 = p1.json()
    assert len(b1["matches"]) == 20
    assert b1["total"] == 26
    assert b1["hasMore"] is True

    # Pagina 2 (rolando para baixo): restantes 6 partidas, sem repetir nenhuma da pagina 1
    p2 = await client.get(f"/teams/{team_id}/matches?limit=20&offset=20", headers=headers)
    assert p2.status_code == 200
    b2 = p2.json()
    assert len(b2["matches"]) == 6
    assert b2["hasMore"] is False

    all_ids = [m["id"] for m in b1["matches"]] + [m["id"] for m in b2["matches"]]
    assert len(all_ids) == len(set(all_ids)) == 26
    timestamps = [m["timestamp"] for m in b1["matches"]] + [m["timestamp"] for m in b2["matches"]]
    assert timestamps == sorted(timestamps, reverse=True)
    assert all(m["togetherCount"] >= 2 for m in b1["matches"])

    # Detalhe completo da partida clicada
    first_id = b1["matches"][0]["id"]
    det = await client.get(f"/teams/{team_id}/matches/{first_id}", headers=headers)
    assert det.status_code == 200
    d = det.json()
    assert d["id"] == first_id
    assert len(d["participants"]) == 10
    team_group = [p for p in d["participants"] if p["isTeamMember"]]
    assert len(team_group) >= 2
    assert all(p["partyId"] == 1 for p in team_group)

    # Resumo real (Grupos + Partidas recentes para Painel do Time)
    summ = await client.get(f"/teams/{team_id}/summary", headers=headers)
    assert summ.status_code == 200
    s = summ.json()
    assert s["totalMatches"] == 26
    assert len(s["groups"]) >= 1
    assert len(s["recentMatches"]) == 15
    assert s["recentMatches"][0]["id"] == first_id
