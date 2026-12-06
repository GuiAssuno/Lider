"""Catálogo estático de campeões, feitiços, runas, itens e filas do LoL."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CHAMPS_JSON_PATH = REPO_ROOT / "data" / "champs.json"

DEFAULT_DDRAGON_VERSION = "15.15.1"
_DDRAGON_VER_RE = re.compile(r"/cdn/([^/]+)/img/")

# Filas permitidas: Normal Game (Alternada, Cegas, Jogo Rápido, Dinâmico), Solo/Duo e Flex.
ALLOWED_QUEUES: dict[int, str] = {
    400: "Normal (Escolha alternada)",
    420: "Ranqueada Solo/Duo",
    430: "Normal (Escolha às cegas)",
    440: "Ranqueada Flex",
    480: "Normal (Jogo Dinâmico)",
    490: "Normal (Jogo Rápido)",
}

SUMMONER_SPELLS: dict[int, tuple[str, str]] = {
    1: ("SummonerBoost", "Purificar"),
    3: ("SummonerExhaust", "Exaustão"),
    4: ("SummonerFlash", "Flash"),
    6: ("SummonerHaste", "Fantasma"),
    7: ("SummonerHeal", "Curar"),
    11: ("SummonerSmite", "Golpear"),
    12: ("SummonerTeleport", "Teleporte"),
    13: ("SummonerMana", "Clareza"),
    14: ("SummonerDot", "Incendiar"),
    21: ("SummonerBarrier", "Barreira"),
    32: ("SummonerSnowball", "Marca"),
}

RUNE_STYLES: dict[int, tuple[str, str]] = {
    8000: ("Precisão", "perk-images/Styles/7201_Precision.png"),
    8100: ("Dominação", "perk-images/Styles/7200_Domination.png"),
    8200: ("Feitiçaria", "perk-images/Styles/7202_Sorcery.png"),
    8300: ("Inspiração", "perk-images/Styles/7203_Whimsy.png"),
    8400: ("Determinação", "perk-images/Styles/7204_Resolve.png"),
}

KEYSTONES: dict[int, tuple[str, str]] = {
    # Precisão
    8005: ("Pressione o Ataque", "perk-images/Styles/Precision/PressTheAttack/PressTheAttack.png"),
    8008: ("Ritmo Fatal", "perk-images/Styles/Precision/LethalTempo/LethalTempoTemp.png"),
    8021: ("Agilidade nos Pés", "perk-images/Styles/Precision/FleetFootwork/FleetFootwork.png"),
    8010: ("Conquistador", "perk-images/Styles/Precision/Conqueror/Conqueror.png"),
    # Dominação
    8112: ("Eletrocutar", "perk-images/Styles/Domination/Electrocute/Electrocute.png"),
    8128: ("Colheita Sombria", "perk-images/Styles/Domination/DarkHarvest/DarkHarvest.png"),
    9923: ("Chuva de Lâminas", "perk-images/Styles/Domination/HailOfBlades/HailOfBlades.png"),
    # Feitiçaria
    8214: ("Invocar Aery", "perk-images/Styles/Sorcery/SummonAery/SummonAery.png"),
    8229: ("Cometa Arcano", "perk-images/Styles/Sorcery/ArcaneComet/ArcaneComet.png"),
    8230: ("Ímpeto Gradual", "perk-images/Styles/Sorcery/PhaseRush/PhaseRush.png"),
    # Determinação
    8437: ("Aperto dos Mortos-Vivos", "perk-images/Styles/Resolve/GraspOfTheUndying/GraspOfTheUndying.png"),
    8439: ("Pós-choque", "perk-images/Styles/Resolve/VeteranAftershock/VeteranAftershock.png"),
    8465: ("Guardião", "perk-images/Styles/Resolve/Guardian/Guardian.png"),
    # Inspiração
    8351: ("Aprimoramento Glacial", "perk-images/Styles/Inspiration/GlacialAugment/GlacialAugment.png"),
    8360: ("Livro de Feitiços Deslacrado", "perk-images/Styles/Inspiration/UnsealedSpellbook/UnsealedSpellbook.png"),
    8369: ("Primeiro Ataque", "perk-images/Styles/Inspiration/FirstStrike/FirstStrike.png"),
}

POSITION_TO_ROLE: dict[str, str] = {
    "TOP": "Top",
    "JUNGLE": "Jungle",
    "MIDDLE": "Mid",
    "MID": "Mid",
    "BOTTOM": "ADC",
    "BOT": "ADC",
    "UTILITY": "Sup",
    "SUPPORT": "Sup",
}

ROLE_SORT_ORDER: dict[str, int] = {"Top": 0, "Jungle": 1, "Mid": 2, "ADC": 3, "Sup": 4}


@lru_cache(maxsize=1)
def _load_champions_index() -> tuple[dict[int, dict[str, Any]], dict[str, dict[str, Any]], str]:
    by_id: dict[int, dict[str, Any]] = {}
    by_key: dict[str, dict[str, Any]] = {}
    dd_version = DEFAULT_DDRAGON_VERSION

    if not CHAMPS_JSON_PATH.exists():
        return by_id, by_key, dd_version

    raw = json.loads(CHAMPS_JSON_PATH.read_text(encoding="utf-8"))
    for key, entry in raw.items():
        cid = int(entry["id"])
        ckey = str(entry.get("key") or key)
        cname = str(entry.get("name") or ckey)
        raw_icon = str(entry.get("icon") or "")
        if raw_icon.startswith("http://"):
            raw_icon = "https://" + raw_icon.removeprefix("http://")
        m = _DDRAGON_VER_RE.search(raw_icon)
        if m:
            dd_version = m.group(1)
        icon_url = raw_icon or f"https://ddragon.leagueoflegends.com/cdn/{dd_version}/img/champion/{ckey}.png"

        abilities: list[dict[str, str]] = []
        raw_abs = entry.get("abilities") or {}
        for slot in ("Q", "W", "E", "R"):
            slot_list = raw_abs.get(slot) or []
            ab_name = str(slot_list[0].get("name") or slot) if slot_list else slot
            ab_icon = str(slot_list[0].get("icon") or "") if slot_list else ""
            if ab_icon.startswith("http://"):
                ab_icon = "https://" + ab_icon.removeprefix("http://")
            abilities.append({"slot": slot, "name": ab_name, "iconUrl": ab_icon})

        info = {
            "id": cid,
            "key": ckey,
            "name": cname,
            "iconUrl": icon_url,
            "abilities": abilities,
        }
        by_id[cid] = info
        by_key[ckey.lower()] = info
        by_key[key.lower()] = info

    return by_id, by_key, dd_version


def ddragon_version() -> str:
    return _load_champions_index()[2]


def champion_info(champ_id: int | None = None, champ_key: str | None = None) -> dict[str, Any]:
    by_id, by_key, dd_ver = _load_champions_index()
    if champ_id and champ_id in by_id:
        return by_id[champ_id]
    if champ_key:
        found = by_key.get(champ_key.strip().lower())
        if found:
            return found
        clean = champ_key.strip()
        return {
            "id": champ_id or 0,
            "key": clean,
            "name": clean,
            "iconUrl": f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/img/champion/{clean}.png",
            "abilities": [{"slot": s, "name": s, "iconUrl": ""} for s in ("Q", "W", "E", "R")],
        }
    return {
        "id": champ_id or 0,
        "key": "Unknown",
        "name": f"Campeão #{champ_id}" if champ_id else "—",
        "iconUrl": "",
        "abilities": [{"slot": s, "name": s, "iconUrl": ""} for s in ("Q", "W", "E", "R")],
    }


def item_icon_url(item_id: int) -> str:
    if not item_id or item_id <= 0:
        return ""
    dd_ver = ddragon_version()
    return f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/img/item/{item_id}.png"


def spell_info(spell_id: int) -> dict[str, Any]:
    dd_ver = ddragon_version()
    key, name = SUMMONER_SPELLS.get(spell_id, ("SummonerFlash", "Feitiço"))
    return {
        "id": int(spell_id or 0),
        "name": name,
        "iconUrl": f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/img/spell/{key}.png" if spell_id else "",
    }


def rune_info(keystone_id: int, primary_style_id: int, sub_style_id: int) -> dict[str, Any]:
    base = "https://ddragon.leagueoflegends.com/cdn/img/"
    if keystone_id in KEYSTONES:
        k_name, k_path = KEYSTONES[keystone_id]
    elif primary_style_id in RUNE_STYLES:
        k_name, k_path = RUNE_STYLES[primary_style_id]
    else:
        k_name, k_path = ("Runa Principal", "")

    s_name, s_path = RUNE_STYLES.get(sub_style_id, ("Secundária", ""))
    return {
        "keystoneId": int(keystone_id or 0),
        "keystoneName": k_name,
        "keystoneIcon": (base + k_path) if k_path else "",
        "subStyleId": int(sub_style_id or 0),
        "subStyleName": s_name,
        "subStyleIcon": (base + s_path) if s_path else "",
    }
