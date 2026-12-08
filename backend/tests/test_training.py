"""Testes unitários do motor de Treino Individual (Micro/Macro Play, erros explicados e metas)."""

from __future__ import annotations

from app.services.training_service import evaluate_athlete_training


def _sample_match(
    *,
    mid: str,
    win: bool = True,
    kills: int = 5,
    deaths: int = 3,
    assists: int = 6,
    farm: int = 210,
    vision: int = 28,
    pinks: int = 2,
    kp: int = 58,
    dpm_dmg: int = 20000,
    tower: int = 4200,
    obj: int = 8000,
    gd15: int | None = 300,
    is_team: bool = True,
    acc_nick: str = "MainADC",
) -> dict:
    return {
        "matchId": mid,
        "accountNick": acc_nick,
        "queue": "Ranqueada Flex" if is_team else "Ranqueada Solo/Duo",
        "date": "07/12 20:00",
        "durationSec": 1800,  # 30 min
        "championKey": "Jinx",
        "championName": "Jinx",
        "championIcon": "https://ddragon.leagueoflegends.com/cdn/15.15.1/img/champion/Jinx.png",
        "win": win,
        "kills": kills,
        "deaths": deaths,
        "assists": assists,
        "kp": kp,
        "farm": farm,
        "gold": 13500,
        "damageChamps": dpm_dmg,
        "damageStructures": tower,
        "damageObjectives": obj,
        "vision": vision,
        "controlWards": pinks,
        "gd15": gd15,
        "csd15": 10 if (gd15 or 0) > 0 else -12,
        "isTeam": is_team,
    }


def test_training_detects_micro_and_macro_weaknesses_with_coaching_explanations() -> None:
    athlete = {
        "id": "puuid_1",
        "nick": "MainADC",
        "tag": "BR1",
        "role": "ADC",
        "rank": "Esmeralda II",
        "iconUrl": "",
        "altAccounts": [{"id": "puuid_smurf", "nick": "SmurfADC", "tag": "BR2"}],
    }
    # Partidas combinadas (principal + smurf, solo + time) com alto numero de mortes, CS baixo e pouca visao
    matches = [
        _sample_match(mid="m1", win=False, kills=3, deaths=8, assists=4, farm=150, vision=10, pinks=0, kp=35, gd15=-650, is_team=True, acc_nick="MainADC"),
        _sample_match(mid="m2", win=False, kills=4, deaths=7, assists=5, farm=160, vision=12, pinks=0, kp=40, gd15=-500, is_team=False, acc_nick="SmurfADC"),
        _sample_match(mid="m3", win=True, kills=6, deaths=7, assists=6, farm=165, vision=14, pinks=1, kp=42, gd15=-300, is_team=False, acc_nick="SmurfADC"),
    ]

    rep = evaluate_athlete_training(athlete=athlete, matches=matches)
    assert rep["profile"]["totalGames"] == 3
    assert rep["profile"]["soloGames"] == 2
    assert rep["profile"]["teamGames"] == 1
    assert rep["scores"]["micro"] < 65
    assert rep["scores"]["macro"] < 65
    assert len(rep["scores"]["radar"]) == 6

    # Deve apontar erros com explicacao completa (o erro, por que acontece, o que pensar e como treinar)
    assert len(rep["weaknesses"]) >= 3
    for w in rep["weaknesses"]:
        assert w["whatIsHappening"]
        assert w["whyItHappens"]
        assert w["howToThink"]
        assert w["howToTrain"]

    titles = " ".join(w["title"].lower() for w in rep["weaknesses"])
    assert "mortes" in titles
    assert "farm" in titles or "cs" in titles
    assert "visão" in titles

    assert len(rep["goals"]) >= 3
    assert len(rep["evolution"]) == 4
    assert rep["soloVsTeam"]["solo"]["games"] == 2
    assert rep["soloVsTeam"]["team"]["games"] == 1


def test_training_recognizes_strong_athlete_performance() -> None:
    athlete = {"id": "puuid_2", "nick": "SolidTop", "tag": "BR1", "role": "Top", "rank": "Diamante II", "iconUrl": "", "altAccounts": []}
    matches = [
        _sample_match(mid="t1", win=True, kills=7, deaths=2, assists=7, farm=240, vision=30, pinks=3, kp=62, dpm_dmg=24000, tower=6000, obj=9500, gd15=700, is_team=True),
        _sample_match(mid="t2", win=True, kills=6, deaths=3, assists=8, farm=235, vision=28, pinks=2, kp=60, dpm_dmg=22500, tower=5500, obj=9000, gd15=500, is_team=False),
    ]
    rep = evaluate_athlete_training(athlete=athlete, matches=matches)
    assert rep["scores"]["micro"] >= 78
    assert rep["scores"]["macro"] >= 78
    assert len(rep["strengths"]) >= 3
    assert len(rep["weaknesses"]) == 0
