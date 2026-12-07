"""Motor real de Draft Inteligente (Catálogo Data Dragon + Eixos Táticos + Análise em Tempo Real)."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from app.db import Database
from app.services import team_service

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_CHAMPS_PATH = _REPO_ROOT / "data" / "champs.json"
_EIXOS_PATH = _REPO_ROOT / "data" / "eixos.json"
_DDRAGON_PATCH_RE = re.compile(r"/cdn/([^/]+)/img/")

OFFICIAL_DRAFT_ORDER: list[str] = [
    "B:ban:0", "R:ban:0", "B:ban:1", "R:ban:1", "B:ban:2", "R:ban:2",
    "B:pick:0", "R:pick:0", "R:pick:1", "B:pick:1", "B:pick:2", "R:pick:2",
    "R:ban:3", "B:ban:3", "R:ban:4", "B:ban:4",
    "R:pick:3", "B:pick:3", "B:pick:4", "R:pick:4",
]

_POS_TO_PT: dict[str, str] = {
    "TOP": "Topo",
    "JUNGLE": "Selva",
    "MIDDLE": "Meio",
    "BOTTOM": "Atirador",
    "SUPPORT": "Suporte",
}

_SLOT_ROLES_PT: list[str] = ["Topo", "Selva", "Meio", "Atirador", "Suporte"]

_ARCHETYPES_META: list[dict[str, str]] = [
    {
        "key": "dive",
        "name": "Engage / Dive",
        "description": "Iniciação forte em lutas 5v5 e mergulho coordenado na backline inimiga.",
        "winCondition": "Forçar lutas em objetivos (Dragão/Barão) com vantagem numérica ou combo de ultimates.",
    },
    {
        "key": "poke",
        "name": "Poke",
        "description": "Desgaste de longo alcance antes das lutas, punindo composições sem iniciação.",
        "winCondition": "Controlar visão ao redor de objetivos e reduzir a vida inimiga antes do engage.",
    },
    {
        "key": "peel",
        "name": "Peel / Desengaje",
        "description": "Proteção máxima aos carries, neutralizando iniciações e estendendo lutas front-to-back.",
        "winCondition": "Absorver o engage adversário e vencer lutas prolongadas mantendo os carries vivos.",
    },
    {
        "key": "split",
        "name": "Split Push",
        "description": "Pressão constante nas rotas laterais (1-3-1 ou 1-4) com duelistas dominantes.",
        "winCondition": "Criar pressão cruzada no mapa, punir rotações lentas e conquistar torres/inibidores.",
    },
    {
        "key": "pick",
        "name": "Pickoff",
        "description": "Eliminações rápidas fora de posição com controle de visão e mobilidade.",
        "winCondition": "Garantir controle de selva inimiga, abater alvos isolados e converter em Barão/torres.",
    },
]

_ARCHETYPE_NAME_BY_KEY: dict[str, str] = {a["key"]: a["name"] for a in _ARCHETYPES_META}


def _normalize_icon_url(raw: str) -> str:
    url = (raw or "").strip()
    if url.startswith("http://"):
        return "https://" + url.removeprefix("http://")
    return url


@lru_cache(maxsize=1)
def load_static_catalog() -> dict[str, Any]:
    """Carrega e indexa os campeões reais de data/champs.json e data/eixos.json."""
    champs_raw: dict[str, Any] = json.loads(_CHAMPS_PATH.read_text(encoding="utf-8"))
    eixos_raw: dict[str, Any] = json.loads(_EIXOS_PATH.read_text(encoding="utf-8"))
    eixos_map: dict[str, list[Any]] = eixos_raw.get("champions") or {}

    patch = "15.15.1"
    champions: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    by_numeric: dict[int, dict[str, Any]] = {}

    for key, entry in champs_raw.items():
        numeric_id = int(entry["id"])
        champ_key = str(entry.get("key") or key).strip()
        cid = champ_key.lower()
        name = str(entry.get("name") or champ_key).strip()
        icon_url = _normalize_icon_url(str(entry.get("icon") or ""))

        m_patch = _DDRAGON_PATCH_RE.search(icon_url)
        if m_patch:
            patch = m_patch.group(1)

        raw_positions = entry.get("positions") or []
        roles_pt = [_POS_TO_PT[p] for p in raw_positions if p in _POS_TO_PT]
        if not roles_pt:
            roles_pt = ["Meio"]

        vals = eixos_map.get(champ_key) or eixos_map.get(key)
        if vals and len(vals) == 10:
            engage, dive, poke, peel, split, pick, dmg, early, mid, late = vals
            tags = {
                "engage": int(engage),
                "dive": int(dive),
                "poke": int(poke),
                "peel": int(peel),
                "disengage": int(peel),
                "split": int(split),
                "pick": int(pick),
                "dmg": str(dmg).upper(),
                "early": int(early),
                "mid": int(mid),
                "late": int(late),
            }
        else:
            tags = {
                "engage": 2,
                "dive": 2,
                "poke": 2,
                "peel": 2,
                "disengage": 2,
                "split": 2,
                "pick": 2,
                "dmg": "AD",
                "early": 3,
                "mid": 3,
                "late": 3,
            }

        champ_obj = {
            "id": cid,
            "numericId": numeric_id,
            "key": champ_key,
            "name": name,
            "role": roles_pt[0],
            "roles": roles_pt,
            "iconUrl": icon_url,
            "tags": tags,
            "winRate": 50.0,
            "delta": 0.0,
        }
        champions.append(champ_obj)
        by_id[cid] = champ_obj
        by_id[name.lower()] = champ_obj
        by_id[str(numeric_id)] = champ_obj
        by_numeric[numeric_id] = champ_obj

    champions.sort(key=lambda c: c["name"])
    return {
        "patch": patch,
        "champions": champions,
        "by_id": by_id,
        "by_numeric": by_numeric,
    }


def _resolve_champ(token: Any, by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if token is None:
        return None
    key = str(token).strip().lower()
    if not key or key == "0":
        return None
    return by_id.get(key)


def _archetype_scores(champs: list[dict[str, Any]]) -> dict[str, float]:
    scores = {"dive": 0.0, "poke": 0.0, "peel": 0.0, "split": 0.0, "pick": 0.0}
    for c in champs:
        t = c["tags"]
        scores["dive"] += float(t["engage"]) * 0.9 + float(t["dive"]) * 1.1
        scores["poke"] += float(t["poke"]) * 2.0
        scores["peel"] += float(t["peel"]) * 2.0
        scores["split"] += float(t["split"]) * 2.0
        scores["pick"] += float(t["pick"]) * 2.0
    return scores


def _classify_side(champs: list[dict[str, Any]]) -> tuple[str, str, int, list[dict[str, Any]]]:
    if not champs:
        empty_bars = [
            {"key": a["key"], "label": a["name"], "value": 0} for a in _ARCHETYPES_META
        ]
        return "—", "", 0, empty_bars

    scores = _archetype_scores(champs)
    total = sum(scores.values())
    bars: list[dict[str, Any]] = []
    best_key = "dive"
    best_pct = -1.0

    for a in _ARCHETYPES_META:
        k = a["key"]
        pct = (100.0 * scores[k] / total) if total > 0 else 0.0
        bars.append({"key": k, "label": a["name"], "value": int(round(pct))})
        if pct > best_pct:
            best_pct = pct
            best_key = k

    # Confiança cresce conforme mais picks são travados e quanto mais dominante é o arquétipo
    conf = min(96, int(round(best_pct * (0.65 + 0.14 * len(champs)) + 10 * len(champs) * 0.4)))
    return _ARCHETYPE_NAME_BY_KEY[best_key], best_key, conf, bars


def evaluate_draft(
    draft: dict[str, Any],
    *,
    team_champ_stats: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Função pura que analisa picks/bans aliados e inimigos em tempo real."""
    cat = load_static_catalog()
    by_id: dict[str, dict[str, Any]] = cat["by_id"]
    all_champs: list[dict[str, Any]] = cat["champions"]
    champ_stats = team_champ_stats or {}

    ally_raw = draft.get("ally") or {}
    enemy_raw = draft.get("enemy") or {}

    ally_pick_slots = list(ally_raw.get("picks") or [])
    enemy_pick_slots = list(enemy_raw.get("picks") or [])
    ally_ban_slots = list(ally_raw.get("bans") or [])
    enemy_ban_slots = list(enemy_raw.get("bans") or [])

    ally_picks = [c for tok in ally_pick_slots if (c := _resolve_champ(tok, by_id)) is not None]
    enemy_picks = [c for tok in enemy_pick_slots if (c := _resolve_champ(tok, by_id)) is not None]
    ally_bans = [c for tok in ally_ban_slots if (c := _resolve_champ(tok, by_id)) is not None]
    enemy_bans = [c for tok in enemy_ban_slots if (c := _resolve_champ(tok, by_id)) is not None]

    taken_ids = {c["id"] for c in (ally_picks + enemy_picks + ally_bans + enemy_bans)}

    ally_type, ally_key, ally_conf, ally_bars = _classify_side(ally_picks)
    enemy_type, enemy_key, enemy_conf, enemy_bars = _classify_side(enemy_picks)

    ally_scores = _archetype_scores(ally_picks)
    enemy_scores = _archetype_scores(enemy_picks)

    # Perfil de dano e curva de poder (Early / Mid / Late)
    def _damage_counts(champs: list[dict[str, Any]]) -> dict[str, int]:
        cnt = {"AD": 0, "AP": 0, "TK": 0, "MX": 0}
        for c in champs:
            d = str(c["tags"].get("dmg") or "AD").upper()
            cnt[d] = cnt.get(d, 0) + 1
        return cnt

    def _avg_scaling(champs: list[dict[str, Any]]) -> tuple[float, float, float]:
        if not champs:
            return 0.0, 0.0, 0.0
        n = float(len(champs))
        return (
            sum(c["tags"]["early"] for c in champs) / n,
            sum(c["tags"]["mid"] for c in champs) / n,
            sum(c["tags"]["late"] for c in champs) / n,
        )

    ally_dmg = _damage_counts(ally_picks)
    enemy_dmg = _damage_counts(enemy_picks)
    a_early, a_mid, a_late = _avg_scaling(ally_picks)
    e_early, e_mid, e_late = _avg_scaling(enemy_picks)

    strengths: list[str] = []
    warnings: list[str] = []
    insights: list[dict[str, str]] = []

    if ally_picks:
        if ally_scores["dive"] >= 14:
            strengths.append("Forte potencial de Engage / Dive em lutas")
        if ally_scores["peel"] >= 12:
            strengths.append("Ótima proteção (Peel) e desengaje para carries")
        if ally_scores["poke"] >= 12:
            strengths.append("Alto dano de desgaste (Poke) pré-objetivos")
        if ally_scores["split"] >= 12:
            strengths.append("Pressão forte nas rotas laterais (Split Push)")
        if ally_scores["pick"] >= 14:
            strengths.append("Alto potencial de Pickoff e controle de visão")
        if ally_dmg["AD"] >= 1 and ally_dmg["AP"] >= 1 and len(ally_picks) >= 3:
            strengths.append("Perfil de dano misto (AD + AP equilibrado)")
        if a_late >= 4.0 and len(ally_picks) >= 3:
            strengths.append("Forte escalamento para o Late Game")
        elif a_early >= 3.8 and len(ally_picks) >= 3:
            strengths.append("Pressão forte no Early Game para snowball")

        if len(ally_picks) >= 3 and ally_dmg["AP"] == 0 and ally_dmg["MX"] == 0:
            warnings.append("Time 100% AD — inimigos podem acumular Armadura")
        if len(ally_picks) >= 3 and ally_dmg["AD"] == 0 and ally_dmg["MX"] == 0:
            warnings.append("Time 100% AP — inimigos podem acumular Resistência Mágica")
        if len(ally_picks) >= 3 and ally_dmg["TK"] == 0 and ally_scores["dive"] < 10:
            warnings.append("Pouca linha de frente (frontline/tanque)")
        if len(ally_picks) >= 3 and ally_scores["peel"] < 6:
            warnings.append("Pouco desengaje / proteção contra investidas")
        if len(ally_picks) >= 3 and ally_scores["dive"] < 8 and ally_scores["pick"] < 10:
            warnings.append("Baixa iniciação confiável para forçar lutas")

        insights.append(
            {
                "level": "ok",
                "text": f"Seu time tende a {ally_type} ({ally_conf}% de confiança com {len(ally_picks)} pick(s)).",
            }
        )

    # Insights em tempo real reagindo aos PICKS E BANS DO TIME INIMIGO
    if enemy_picks:
        insights.append(
            {
                "level": "info",
                "text": f"Inimigo encaminhando composição de {enemy_type} ({enemy_conf}% · {len(enemy_picks)} pick(s)).",
            }
        )
        if enemy_key == "dive" and ally_scores["peel"] < 10:
            insights.append(
                {
                    "level": "warn",
                    "text": "Inimigo montando Engage/Dive: priorize campeões com Peel/Desengaje (ex.: Braum, Janna, Poppy, Gragas).",
                }
            )
        elif enemy_key == "poke" and ally_scores["dive"] < 12:
            insights.append(
                {
                    "level": "warn",
                    "text": "Inimigo focado em Poke: busque Hard Engage para punir antes de sofrer desgaste (ex.: Nautilus, Vi, Ornn, Jarvan IV).",
                }
            )
        elif enemy_key == "split":
            insights.append(
                {
                    "level": "warn",
                    "text": "Inimigo com forte Split Push: garanta iniciação rápida 5v4 ou um duelista capaz de responder na side.",
                }
            )
        elif enemy_key == "pick":
            insights.append(
                {
                    "level": "warn",
                    "text": "Inimigo voltado a Pickoff: evite andar isolado e priorize frontline + controle de visão.",
                }
            )
        elif enemy_key == "peel":
            insights.append(
                {
                    "level": "info",
                    "text": "Inimigo com muito Peel/Desengaje: considere Poke ou Split Push em vez de forçar Dive direto.",
                }
            )

        if len(enemy_picks) >= 3 and e_late >= 4.0 and a_early >= 3.3:
            insights.append(
                {
                    "level": "info",
                    "text": "Composição inimiga escala muito forte no Late Game — acelere Vastilarvas, Dragões e torres no Early/Mid.",
                }
            )
        if len(enemy_picks) >= 3 and enemy_dmg["AD"] >= 3 and enemy_dmg["AP"] == 0:
            insights.append(
                {
                    "level": "ok",
                    "text": "Inimigo pesado em dano físico (AD): tanques de Armadura terão valor altíssimo.",
                }
            )

    if not ally_picks and not enemy_picks and (ally_bans or enemy_bans):
        insights.append(
            {
                "level": "info",
                "text": f"Fase de banimentos ativa ({len(ally_bans)} aliado(s) · {len(enemy_bans)} inimigo(s)). Aguardando primeiros picks.",
            }
        )

    # Identifica rotas ainda abertas no lado aliado
    free_roles: list[str] = []
    for idx in range(5):
        tok = ally_pick_slots[idx] if idx < len(ally_pick_slots) else ""
        if _resolve_champ(tok, by_id) is None:
            free_roles.append(_SLOT_ROLES_PT[idx])

    # Sugestões inteligentes combinando sinergia + counter ao inimigo + histórico real do time
    need_ap = len(ally_picks) >= 2 and ally_dmg["AP"] == 0
    need_ad = len(ally_picks) >= 2 and ally_dmg["AD"] == 0
    need_frontline = len(ally_picks) >= 2 and ally_dmg["TK"] == 0

    ranked: list[tuple[float, dict[str, Any], float, float]] = []
    for c in all_champs:
        if c["id"] in taken_ids:
            continue
        if free_roles and not any(r in free_roles for r in c["roles"]):
            continue

        t = c["tags"]
        # Base de conforto do time (se ja jogou com esse campeao na temporada)
        st = champ_stats.get(c["id"]) or champ_stats.get(c["key"].lower())
        base_wr = float(st["winRate"]) if st and st.get("games", 0) >= 2 else 50.0
        team_bonus = 0.0
        if st and st.get("games", 0) >= 2:
            team_bonus = (base_wr - 50.0) * 0.35 + min(6.0, float(st["games"]) * 0.6)

        score = 50.0 + team_bonus

        # Sinergia com o arquétipo aliado atual
        if ally_key == "dive":
            score += (t["engage"] + t["dive"]) * 1.4
        elif ally_key == "poke":
            score += t["poke"] * 2.6 + t["peel"] * 0.6
        elif ally_key == "peel":
            score += t["peel"] * 2.5
        elif ally_key == "split":
            score += t["split"] * 2.3 + t["peel"] * 0.5
        elif ally_key == "pick":
            score += t["pick"] * 2.4 + t["engage"] * 0.6

        # Counter direto ao arquétipo inimigo observado em tempo real!
        if enemy_key == "dive":
            score += t["peel"] * 2.8
        elif enemy_key == "poke":
            score += (t["engage"] + t["dive"]) * 1.7
        elif enemy_key == "peel":
            score += (t["poke"] + t["split"]) * 1.5
        elif enemy_key == "split":
            score += (t["engage"] + t["pick"]) * 1.6
        elif enemy_key == "pick":
            score += (t["peel"] + (3 if t["dmg"] == "TK" else 0)) * 1.8

        # Equilíbrio de dano e frontline
        if need_ap and t["dmg"] in ("AP", "MX"):
            score += 6.5
        if need_ad and t["dmg"] in ("AD", "MX"):
            score += 6.5
        if need_frontline and t["dmg"] == "TK":
            score += 5.5

        delta = round(max(0.5, min(12.0, (score - 50.0) * 0.25)), 1)
        display_wr = round(min(78.0, max(42.0, base_wr + delta * 0.4)), 1) if not st else round(base_wr, 1)
        ranked.append((score, c, display_wr, delta))

    ranked.sort(key=lambda item: (-item[0], item[1]["name"]))

    suggestions: list[dict[str, Any]] = []
    for _score, c, d_wr, d_delta in ranked[:5]:
        suggestions.append(
            {
                "id": c["id"],
                "key": c["key"],
                "name": c["name"],
                "role": c["role"],
                "iconUrl": c["iconUrl"],
                "winRate": d_wr,
                "delta": d_delta,
            }
        )

    return {
        "seq": draft.get("seq", 0),
        "allyType": ally_type,
        "allyTypeKey": ally_key,
        "confidence": ally_conf,
        "bars": ally_bars,
        "enemyType": enemy_type,
        "enemyTypeKey": enemy_key,
        "enemyConfidence": enemy_conf,
        "enemyBars": enemy_bars,
        "strengths": strengths[:5],
        "warnings": warnings[:5],
        "insights": insights[:5],
        "suggestions": suggestions,
    }


async def _load_team_draft_context(
    db: Database,
    *,
    team_id: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Carrega pool real do time, desempenho por arquetipo e matchups reais do PostgreSQL."""
    # 1) Pool consolidado do time na temporada mais recente
    champ_rows = await db.fetch(
        """
        SELECT LOWER(campeao_chave) AS cid,
               SUM(partidas)::int AS games,
               SUM(vitorias)::int AS wins
        FROM estatisticas_membro_campeao
        WHERE time_id = $1 AND escopo = 'geral'
        GROUP BY LOWER(campeao_chave)
        """,
        team_id,
    )
    team_champ_stats: dict[str, dict[str, Any]] = {}
    for r in champ_rows:
        g = int(r["games"] or 0)
        w = int(r["wins"] or 0)
        if g > 0:
            team_champ_stats[str(r["cid"])] = {
                "games": g,
                "wins": w,
                "winRate": round(100.0 * w / g, 1),
            }

    # 2) Estatisticas salvas de composicoes e matchups da temporada
    arch_by_name: dict[str, dict[str, Any]] = {}
    counters_out: list[dict[str, Any]] = []

    an_row = await db.fetchrow(
        """
        SELECT analise_json
        FROM estatisticas_time_temporada
        WHERE time_id = $1
        ORDER BY CASE WHEN temporada = 'all' THEN 1 ELSE 0 END ASC, temporada DESC
        LIMIT 1
        """,
        team_id,
    )
    if an_row and an_row["analise_json"]:
        raw = an_row["analise_json"]
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
        stats = data.get("stats") or {}

        comps = stats.get("compositions") or {}
        for item in list(comps.get("best") or []) + list(comps.get("worst") or []):
            lbl = str(item.get("label") or "")
            if lbl and lbl not in arch_by_name:
                # Extrai qtd de partidas do detail "3V / 1D · 4 partidas"
                m = re.search(r"(\d+)\s+partidas", str(item.get("detail") or ""))
                gms = int(m.group(1)) if m else 0
                arch_by_name[lbl] = {
                    "winRate": float(item.get("value") or 0.0),
                    "games": gms,
                }

        grouped_mu: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for mu in stats.get("matchups") or []:
            cname = str(mu.get("champion") or "")
            lane = str(mu.get("lane") or "")
            if cname:
                grouped_mu[(cname, lane)].append(
                    {
                        "vs": str(mu.get("vs") or ""),
                        "winRate": float(mu.get("winRate") or 0.0),
                        "gd15": int(mu.get("gd15") or 0),
                        "csd15": int(mu.get("csd15") or 0),
                        "games": int(mu.get("games") or 0),
                    }
                )
        for (cname, lane), mus in sorted(
            grouped_mu.items(), key=lambda kv: -sum(x["games"] for x in kv[1])
        )[:10]:
            counters_out.append({"champion": cname, "role": lane, "matchups": mus})

    return team_champ_stats, arch_by_name, counters_out


async def get_draft_catalog(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str = "",
) -> dict[str, Any]:
    """Devolve o catálogo real de campeões, ordem oficial, arquétipos e matchups do time."""
    cat = load_static_catalog()

    team_id: int | None = None
    if raw_team_id.strip():
        team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    else:
        active = await db.fetchval("SELECT time_ativo_id FROM usuarios WHERE id = $1", user_id)
        if active is not None:
            team_id = int(active)

    team_champ_stats: dict[str, dict[str, Any]] = {}
    arch_by_name: dict[str, dict[str, Any]] = {}
    counters_out: list[dict[str, Any]] = []

    if team_id is not None:
        team_champ_stats, arch_by_name, counters_out = await _load_team_draft_context(
            db, team_id=team_id
        )

    champions_out: list[dict[str, Any]] = []
    for c in cat["champions"]:
        st = team_champ_stats.get(c["id"])
        if st:
            wr = st["winRate"]
            champions_out.append({**c, "winRate": wr, "delta": round(wr - 50.0, 1)})
        else:
            champions_out.append(c)

    archetypes_out: list[dict[str, Any]] = []
    for meta in _ARCHETYPES_META:
        real_a = arch_by_name.get(meta["name"])
        archetypes_out.append(
            {
                "key": meta["key"],
                "name": meta["name"],
                "description": meta["description"],
                "winCondition": meta["winCondition"],
                "winRate": real_a["winRate"] if real_a else 0.0,
                "games": real_a["games"] if real_a else 0,
            }
        )

    return {
        "patch": cat["patch"],
        "order": OFFICIAL_DRAFT_ORDER,
        "champions": champions_out,
        "archetypes": archetypes_out,
        "counters": counters_out,
    }


async def analyze_team_draft(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
    draft_payload: dict[str, Any],
) -> dict[str, Any]:
    """Analisa o estado atual do draft (picks/bans aliados e inimigos) usando dados reais."""
    team_champ_stats: dict[str, dict[str, Any]] = {}
    clean_tid = (raw_team_id or "").strip()
    if clean_tid and clean_tid != "0":
        team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=clean_tid)
        team_champ_stats, _, _ = await _load_team_draft_context(db, team_id=team_id)

    return evaluate_draft(draft_payload, team_champ_stats=team_champ_stats)
