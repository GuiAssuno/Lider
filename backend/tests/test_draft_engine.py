"""Testes do motor real de Draft (catálogo Data Dragon + análise de picks/bans inimigos)."""

from __future__ import annotations

from app.services.draft_engine import evaluate_draft, load_static_catalog


def test_static_catalog_loads_real_champions_and_numeric_ids() -> None:
    cat = load_static_catalog()
    assert len(cat["champions"]) >= 160
    assert 266 in cat["by_numeric"]  # Aatrox
    assert cat["by_numeric"][266]["id"] == "aatrox"
    assert cat["by_numeric"][266]["iconUrl"].startswith("https://")
    assert "engage" in cat["by_numeric"][266]["tags"]


def test_evaluate_draft_detects_enemy_dive_and_suggests_peel() -> None:
    res = evaluate_draft(
        {
            "seq": 7,
            "ally": {
                "bans": ["leesin", "vi", "", "", ""],
                "picks": ["aatrox", "", "ahri", "jinx", ""],
            },
            "enemy": {
                "bans": ["braum", "", "", "", ""],
                "picks": ["camille", "jarvaniv", "diana", "kaisa", "nautilus"],
            },
        }
    )
    assert res["seq"] == 7
    assert res["enemyTypeKey"] == "dive"
    assert res["enemyType"] == "Engage / Dive"
    assert any("Engage/Dive" in ins["text"] for ins in res["insights"])
    # Nenhum campeão banido ou já escolhido pode aparecer nas sugestões
    taken = {"leesin", "vi", "aatrox", "ahri", "jinx", "braum", "camille", "jarvaniv", "diana", "kaisa", "nautilus"}
    assert len(res["suggestions"]) == 5
    assert all(s["id"] not in taken for s in res["suggestions"])
    assert all(s["iconUrl"].startswith("https://") for s in res["suggestions"])


def test_evaluate_draft_accepts_numeric_lcu_ids_and_warns_full_ad() -> None:
    # 266=Aatrox, 64=LeeSin, 238=Zed (todos AD)
    res = evaluate_draft(
        {
            "seq": 12,
            "ally": {"bans": [], "picks": ["266", "64", "238", "", ""]},
            "enemy": {"bans": [], "picks": ["103", "", "", "", ""]},
        }
    )
    assert res["seq"] == 12
    assert any("100% AD" in w for w in res["warnings"])
    assert res["enemyType"] != "—"
