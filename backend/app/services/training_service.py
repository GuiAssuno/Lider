"""Motor real de Treino Individual (Micro Play, Macro Play, Erros Explicados e Plano de Treino).

Combina TODO o histórico (Solo + Em Time) de TODAS as contas vinculadas (principal + secundárias)
de cada atleta do time, gera pontuações de Micro e Macro Play comparadas à referência da rota,
explica os erros recorrentes, o que pensar durante a partida e como treinar na prática.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from app.db import Database
from app.errors import AppError
from app.services import analysis_service, match_service, team_service
from app.services.riot_client import RiotClient

logger = logging.getLogger("lider.training")
_BRT = timezone(timedelta(hours=-3))

# Referências por rota (alvo sólido para evolução competitiva)
_ROLE_BENCHMARKS: dict[str, dict[str, float]] = {
    "Top": {
        "csPerMin": 6.8,
        "deathsPerGame": 4.8,
        "kda": 2.6,
        "dpm": 560.0,
        "visionPerMin": 0.75,
        "controlWards": 1.6,
        "kp": 45.0,
        "towerDmg": 3800.0,
        "objDmg": 6500.0,
        "gpm": 400.0,
    },
    "Jungle": {
        "csPerMin": 5.8,
        "deathsPerGame": 4.8,
        "kda": 3.0,
        "dpm": 470.0,
        "visionPerMin": 1.05,
        "controlWards": 2.5,
        "kp": 60.0,
        "towerDmg": 1800.0,
        "objDmg": 14500.0,
        "gpm": 385.0,
    },
    "Mid": {
        "csPerMin": 7.0,
        "deathsPerGame": 4.6,
        "kda": 3.0,
        "dpm": 620.0,
        "visionPerMin": 0.85,
        "controlWards": 1.8,
        "kp": 54.0,
        "towerDmg": 2800.0,
        "objDmg": 6500.0,
        "gpm": 410.0,
    },
    "ADC": {
        "csPerMin": 7.4,
        "deathsPerGame": 4.4,
        "kda": 3.2,
        "dpm": 660.0,
        "visionPerMin": 0.80,
        "controlWards": 1.5,
        "kp": 56.0,
        "towerDmg": 3800.0,
        "objDmg": 9000.0,
        "gpm": 425.0,
    },
    "Sup": {
        "csPerMin": 1.2,
        "deathsPerGame": 5.0,
        "kda": 3.2,
        "dpm": 250.0,
        "visionPerMin": 1.85,
        "controlWards": 4.0,
        "kp": 62.0,
        "towerDmg": 900.0,
        "objDmg": 3000.0,
        "gpm": 275.0,
    },
}


def _get_bench(role: str) -> dict[str, float]:
    return _ROLE_BENCHMARKS.get(role, _ROLE_BENCHMARKS["Mid"])


def _score_higher_better(value: float, benchmark: float) -> int:
    if benchmark <= 0:
        return 75
    ratio = value / benchmark
    # 1.0x benchmark = 75 pts; 1.25x = 95 pts; 0.6x = 40 pts
    raw = 75.0 + (ratio - 1.0) * 80.0
    return max(15, min(100, int(round(raw))))


def _score_lower_better(value: float, benchmark: float) -> int:
    if benchmark <= 0:
        return 75
    # value == benchmark -> 75; menor -> melhor; maior -> pior
    diff_ratio = (benchmark - value) / benchmark
    raw = 75.0 + diff_ratio * 75.0
    return max(15, min(100, int(round(raw))))


def _status_from_score(score: int) -> str:
    if score >= 78:
        return "strong"
    if score >= 58:
        return "ok"
    return "weak"


def evaluate_athlete_training(
    *,
    athlete: dict[str, Any],
    matches: list[dict[str, Any]],
) -> dict[str, Any]:
    """Função pura que analisa todas as partidas (Solo + Time, todas as contas) de um atleta.

    Produz notas de Micro Play, Macro Play, pontos fortes, erros explicados (por que acontece,
    o que pensar e como treinar), plano de treino, metas e séries de evolução.
    """
    role = str(athlete.get("role") or "Mid")
    bench = _get_bench(role)
    is_sup = role == "Sup"

    total_games = len(matches)
    if total_games == 0:
        return {
            "profile": {
                **athlete,
                "totalGames": 0,
                "soloGames": 0,
                "teamGames": 0,
                "wins": 0,
                "losses": 0,
                "winRate": 0.0,
                "recentWinRate": 0.0,
            },
            "scores": {
                "overall": 0,
                "micro": 0,
                "macro": 0,
                "radar": [
                    {"label": "Lane / Micro", "value": 0},
                    {"label": "Combate", "value": 0},
                    {"label": "Sobrevivência", "value": 0},
                    {"label": "Visão", "value": 0},
                    {"label": "Objetivos", "value": 0},
                    {"label": "Estruturas", "value": 0},
                ],
            },
            "microMetrics": [],
            "macroMetrics": [],
            "strengths": [],
            "weaknesses": [],
            "trainingPlan": [],
            "soloVsTeam": {
                "solo": {"games": 0, "wins": 0, "winRate": 0.0, "kda": 0.0, "csPerMin": 0.0, "visionPerMin": 0.0, "deathsAvg": 0.0},
                "team": {"games": 0, "wins": 0, "winRate": 0.0, "kda": 0.0, "csPerMin": 0.0, "visionPerMin": 0.0, "deathsAvg": 0.0},
            },
            "recentMatches": [],
            "goals": [],
            "evolution": [],
        }

    # --- Agregação de métricas (todas as partidas combinadas) ---
    wins = sum(1 for m in matches if m["win"])
    losses = total_games - wins
    win_rate = round(100.0 * wins / total_games, 1)

    recent_10 = matches[:10]
    recent_wr = round(100.0 * sum(1 for m in recent_10 if m["win"]) / len(recent_10), 1)

    tot_min = sum(max(1.0, float(m["durationSec"]) / 60.0) for m in matches)
    tot_k = sum(int(m["kills"]) for m in matches)
    tot_d = sum(int(m["deaths"]) for m in matches)
    tot_a = sum(int(m["assists"]) for m in matches)
    tot_cs = sum(int(m["farm"]) for m in matches)
    tot_gold = sum(int(m["gold"]) for m in matches)
    tot_dmg = sum(int(m["damageChamps"]) for m in matches)
    tot_tower = sum(int(m["damageStructures"]) for m in matches)
    tot_obj = sum(int(m["damageObjectives"]) for m in matches)
    tot_vis = sum(int(m["vision"]) for m in matches)
    tot_pinks = sum(int(m["controlWards"]) for m in matches)
    tot_kp = sum(float(m["kp"]) for m in matches)

    cs_min = round(tot_cs / tot_min, 2)
    deaths_avg = round(tot_d / total_games, 2)
    kda = round((tot_k + tot_a) / max(1.0, float(tot_d)), 2)
    dpm = round(tot_dmg / tot_min, 1)
    gpm = round(tot_gold / tot_min, 1)
    dmg_per_gold = round(tot_dmg / max(1.0, float(tot_gold)), 2)
    vis_min = round(tot_vis / tot_min, 2)
    pinks_avg = round(tot_pinks / total_games, 1)
    kp_avg = round(tot_kp / total_games, 1)
    tower_avg = int(round(tot_tower / total_games))
    obj_avg = int(round(tot_obj / total_games))

    gd15_vals = [int(m["gd15"]) for m in matches if m.get("gd15") is not None]
    csd15_vals = [int(m["csd15"]) for m in matches if m.get("csd15") is not None]
    avg_gd15 = int(round(sum(gd15_vals) / len(gd15_vals))) if gd15_vals else None
    avg_csd15 = round(sum(csd15_vals) / len(csd15_vals), 1) if csd15_vals else None

    # --- Pontuações de MICRO PLAY ---
    cs_score = 80 if is_sup else _score_higher_better(cs_min, bench["csPerMin"])
    surv_score = _score_lower_better(deaths_avg, bench["deathsPerGame"])
    kda_score = _score_higher_better(kda, bench["kda"])
    dpm_score = _score_higher_better(dpm, bench["dpm"])
    if avg_gd15 is not None:
        # 0 GD@15 = 70 pts, +500 = 88 pts, -500 = 52 pts
        lane_score = max(15, min(100, int(round(70.0 + (avg_gd15 / 500.0) * 18.0))))
    else:
        lane_score = int(round((cs_score + kda_score) / 2.0))

    micro_metrics: list[dict[str, Any]] = []
    if not is_sup:
        micro_metrics.append(
            {
                "key": "csPerMin",
                "label": "Farm (CS / min)",
                "value": cs_min,
                "unit": "/min",
                "benchmark": bench["csPerMin"],
                "benchmarkText": f"Meta {role}: {bench['csPerMin']:.1f}/min",
                "score": cs_score,
                "status": _status_from_score(cs_score),
            }
        )
    micro_metrics.extend(
        [
            {
                "key": "deathsPerGame",
                "label": "Mortes por partida",
                "value": deaths_avg,
                "unit": "",
                "benchmark": bench["deathsPerGame"],
                "benchmarkText": f"Meta {role}: ≤ {bench['deathsPerGame']:.1f}",
                "score": surv_score,
                "status": _status_from_score(surv_score),
                "lowerBetter": True,
            },
            {
                "key": "kda",
                "label": "KDA médio",
                "value": kda,
                "unit": "",
                "benchmark": bench["kda"],
                "benchmarkText": f"Meta {role}: ≥ {bench['kda']:.1f}",
                "score": kda_score,
                "status": _status_from_score(kda_score),
            },
            {
                "key": "dpm",
                "label": "Dano em campeões / min",
                "value": dpm,
                "unit": "/min",
                "benchmark": bench["dpm"],
                "benchmarkText": f"Meta {role}: {int(bench['dpm'])}/min · {dmg_per_gold:.2f} dano/ouro",
                "score": dpm_score,
                "status": _status_from_score(dpm_score),
            },
        ]
    )
    if avg_gd15 is not None:
        micro_metrics.append(
            {
                "key": "gd15",
                "label": "Vantagem aos 15 min (GD@15)",
                "value": avg_gd15,
                "unit": " ouro",
                "benchmark": 0,
                "benchmarkText": f"CSD@15: {avg_csd15:+.1f}" if avg_csd15 is not None else "Meta: ≥ 0 ouro",
                "score": lane_score,
                "status": _status_from_score(lane_score),
            }
        )

    # --- Pontuações de MACRO PLAY ---
    vis_score = _score_higher_better(vis_min, bench["visionPerMin"])
    pink_score = _score_higher_better(pinks_avg, bench["controlWards"])
    kp_score = _score_higher_better(kp_avg, bench["kp"])
    tower_score = _score_higher_better(float(tower_avg), bench["towerDmg"])
    obj_score = _score_higher_better(float(obj_avg), bench["objDmg"])
    gpm_score = _score_higher_better(gpm, bench["gpm"])

    macro_metrics: list[dict[str, Any]] = [
        {
            "key": "visionPerMin",
            "label": "Placar de Visão / min",
            "value": vis_min,
            "unit": "/min",
            "benchmark": bench["visionPerMin"],
            "benchmarkText": f"Meta {role}: {bench['visionPerMin']:.2f}/min",
            "score": vis_score,
            "status": _status_from_score(vis_score),
        },
        {
            "key": "controlWards",
            "label": "Sentinelas de Controle / jogo",
            "value": pinks_avg,
            "unit": "",
            "benchmark": bench["controlWards"],
            "benchmarkText": f"Meta {role}: ≥ {bench['controlWards']:.1f}/jogo",
            "score": pink_score,
            "status": _status_from_score(pink_score),
        },
        {
            "key": "kp",
            "label": "Participação em abates (KP%)",
            "value": kp_avg,
            "unit": "%",
            "benchmark": bench["kp"],
            "benchmarkText": f"Meta {role}: ≥ {bench['kp']:.0f}%",
            "score": kp_score,
            "status": _status_from_score(kp_score),
        },
        {
            "key": "towerDmg",
            "label": "Dano em estruturas / jogo",
            "value": tower_avg,
            "unit": "",
            "benchmark": int(bench["towerDmg"]),
            "benchmarkText": f"Meta {role}: ≥ {int(bench['towerDmg'])}",
            "score": tower_score,
            "status": _status_from_score(tower_score),
        },
        {
            "key": "objDmg",
            "label": "Dano em objetivos / jogo",
            "value": obj_avg,
            "unit": "",
            "benchmark": int(bench["objDmg"]),
            "benchmarkText": f"Meta {role}: ≥ {int(bench['objDmg'])}",
            "score": obj_score,
            "status": _status_from_score(obj_score),
        },
        {
            "key": "gpm",
            "label": "Ouro por minuto (GPM)",
            "value": gpm,
            "unit": "/min",
            "benchmark": bench["gpm"],
            "benchmarkText": f"Meta {role}: {int(bench['gpm'])}/min",
            "score": gpm_score,
            "status": _status_from_score(gpm_score),
        },
    ]

    micro_score = int(round(sum(m["score"] for m in micro_metrics) / max(1, len(micro_metrics))))
    macro_score = int(round(sum(m["score"] for m in macro_metrics) / max(1, len(macro_metrics))))
    overall_score = int(round(micro_score * 0.5 + macro_score * 0.5))

    radar = [
        {"label": "Lane / Micro", "value": int(round((cs_score + lane_score) / 2.0))},
        {"label": "Combate", "value": int(round((dpm_score + kda_score) / 2.0))},
        {"label": "Sobrevivência", "value": surv_score},
        {"label": "Visão", "value": int(round((vis_score + pink_score) / 2.0))},
        {"label": "Objetivos", "value": int(round((obj_score + kp_score) / 2.0))},
        {"label": "Estruturas", "value": tower_score},
    ]

    # --- Pontos Fortes ---
    strengths: list[dict[str, str]] = []
    if not is_sup and cs_score >= 78:
        strengths.append(
            {
                "category": "Micro Play",
                "title": "Excelente eficiência de farm (CS/min)",
                "metric": f"{cs_min:.1f} CS/min (meta {bench['csPerMin']:.1f})",
                "explanation": "Mantém coleta constante de tropas na fase de rotas e no meio de jogo, garantindo picos de item antes dos adversários.",
            }
        )
    if surv_score >= 78:
        strengths.append(
            {
                "category": "Micro Play",
                "title": "Ótima disciplina de posicionamento e sobrevivência",
                "metric": f"{deaths_avg:.1f} mortes/jogo · KDA {kda:.2f}",
                "explanation": "Evita mortes desnecessárias em lutas e rotações, preservando pressão no mapa e negando ouro de recompensa (shutdown) ao inimigo.",
            }
        )
    if dpm_score >= 78:
        strengths.append(
            {
                "category": "Micro Play",
                "title": "Alto impacto de dano nas lutas",
                "metric": f"{dpm:.0f} dano/min ({dmg_per_gold:.2f} dano por ouro)",
                "explanation": "Converte muito bem o ouro acumulado em pressão real nas lutas em equipe e escaramuças.",
            }
        )
    if avg_gd15 is not None and avg_gd15 >= 250:
        strengths.append(
            {
                "category": "Micro Play",
                "title": "Fase de rotas dominante aos 15 minutos",
                "metric": f"GD@15 médio de +{avg_gd15} ouro",
                "explanation": "Sai frequentemente na frente do oponente direto, abrindo prioridade para o caçador jogar por objetivos iniciais.",
            }
        )
    if vis_score >= 78:
        strengths.append(
            {
                "category": "Macro Play",
                "title": "Forte contribuição no controle de visão",
                "metric": f"{vis_min:.2f} visão/min · {pinks_avg:.1f} pinks/jogo",
                "explanation": "Ilumina entradas de selva e objetivos com consistência, dando segurança para o time avançar e criar pickoffs.",
            }
        )
    if kp_score >= 78:
        strengths.append(
            {
                "category": "Macro Play",
                "title": "Alta presença em lutas e rotações do time",
                "metric": f"{kp_avg:.0f}% de participação em abates",
                "explanation": "Acompanha o ritmo do time nos momentos decisivos, gerando superioridade numérica nas lutas.",
            }
        )
    if tower_score >= 78:
        strengths.append(
            {
                "category": "Macro Play",
                "title": "Boa conversão de vantagem em estruturas",
                "metric": f"{tower_avg} de dano médio em torres/jogo",
                "explanation": "Transforma pressão de rota e abates em barricadas e torres, acelerando o fechamento do mapa.",
            }
        )
    if obj_score >= 78:
        strengths.append(
            {
                "category": "Macro Play",
                "title": "Forte participação em objetivos neutros",
                "metric": f"{obj_avg} de dano médio em objetivos/jogo",
                "explanation": "Responde rápido a chamadas de Dragão, Vastilarvas, Arauto e Barão.",
            }
        )
    if not strengths:
        strengths.append(
            {
                "category": "Geral",
                "title": "Base equilibrada em construção",
                "metric": f"{win_rate:.1f}% WR em {total_games} partidas",
                "explanation": "Os números estão próximos da média em vários fundamentos. Atacar os 2 maiores gargalos abaixo trará salto imediato de performance.",
            }
        )

    # --- Pontos Fracos / Erros Explicados (O erro + Por que acontece + O que pensar + Como treinar) ---
    weaknesses: list[dict[str, Any]] = []

    if deaths_avg > bench["deathsPerGame"] * 1.08:
        sev = "danger" if deaths_avg >= bench["deathsPerGame"] * 1.28 else "warning"
        weaknesses.append(
            {
                "priority": 100 - surv_score,
                "severity": sev,
                "category": "Micro Play",
                "title": "Excesso de mortes e exposição desnecessária",
                "metricSummary": f"{deaths_avg:.1f} mortes/jogo (meta {role}: ≤ {bench['deathsPerGame']:.1f}) · KDA {kda:.2f}",
                "whatIsHappening": f"Você está morrendo em média {deaths_avg:.1f} vezes por partida. Cada morte entrega ouro, tempo fora do mapa (perda de XP/CS) e abre janelas de objetivo para o inimigo.",
                "whyItHappens": "Costuma ocorrer por avançar a onda sem visão do caçador/suporte inimigo, forçar trocas sem rastrear feitiços/ultimates adversárias ou permanecer na luta após já ter cumprido sua função.",
                "howToThink": "Antes de avançar além do meio da rota ou entrar em uma luta, pergunte: 'Onde está o caçador inimigo?', 'Qual habilidade deles pode me matar?' e 'Se eu morrer agora, qual objetivo perdemos?'.",
                "howToTrain": "Nas próximas 10 partidas (SoloQ ou time), defina um teto rígido de no máximo 4 mortes. A cada morte, diga em voz alta em 5 segundos o motivo real (ex.: 'sem visão do jungle', 'avancei sem Flash').",
            }
        )

    if not is_sup and cs_min < bench["csPerMin"] * 0.92:
        sev = "danger" if cs_min < bench["csPerMin"] * 0.80 else "warning"
        weaknesses.append(
            {
                "priority": 100 - cs_score,
                "severity": sev,
                "category": "Micro Play",
                "title": "Queda de farm (CS/min) reduzindo seus picos de item",
                "metricSummary": f"{cs_min:.1f} CS/min (meta {role}: ≥ {bench['csPerMin']:.1f}/min)",
                "whatIsHappening": f"Seu farm médio de {cs_min:.1f} CS/min fica abaixo da referência de {bench['csPerMin']:.1f}/min para {role}. A cada 15 tropas perdidas, você deixa cerca de 1 abate em ouro na mesa.",
                "whyItHappens": "Normalmente acontece por dois motivos: errar last hits sob torre nos primeiros 10 minutos ou parar de farmar rotas laterais após os 15 minutos ficando preso em 'ARAM no Mid'.",
                "howToThink": "Ouro garantido (onda de tropas) quase sempre vale mais do que ficar parado no Mid esperando uma luta sem objetivo nascendo. Pense em ciclos: 'Empurro a onda -> rotaciono/coloco visão -> volto para a próxima onda'.",
                "howToTrain": "1) Faça 10 minutos no Modo Treino antes de jogar buscando 80+ CS aos 10 min sem usar habilidades de waveclear. 2) Após os 14 min nas partidas, verifique o minimapa a cada 20s para coletar ondas que vão bater na sua torre.",
            }
        )

    if vis_min < bench["visionPerMin"] * 0.90 or pinks_avg < bench["controlWards"] * 0.72:
        sev = "danger" if vis_min < bench["visionPerMin"] * 0.72 else "warning"
        weaknesses.append(
            {
                "priority": 100 - int(round((vis_score + pink_score) / 2.0)),
                "severity": sev,
                "category": "Macro Play",
                "title": "Controle de visão abaixo do ideal para a função",
                "metricSummary": f"{vis_min:.2f} visão/min (meta {bench['visionPerMin']:.2f}) · {pinks_avg:.1f} Sentinelas de Controle/jogo",
                "whatIsHappening": "O mapa fica escuro nas transições para Dragão, Vastilarvas e Barão, aumentando a chance de você ou colegas tomarem emboscadas (pickoffs).",
                "whyItHappens": "Esquecer de comprar Sentinela de Controle ao voltar base com 75+ de ouro sobrando, segurar 2 cargas do amuleto (trinket) paradas ou colocar sentinelas em arbustos já controlados sem propósito.",
                "howToThink": "Regra dos 60 segundos: faltando 1 minuto para Dragão/Barão, pense 'Preciso resetar, comprar 1 Pink e empurrar a onda antes de caminhar com o time para o rio'. Nunca dê facecheck sem visão.",
                "howToTrain": "Crie o hábito obrigatório de comprar 1 Sentinela de Controle em quase toda volta à base a partir dos 6 minutos e nunca deixe o amuleto acumular 2 cargas por mais de 20 segundos.",
            }
        )

    if kp_avg < bench["kp"] * 0.90:
        sev = "danger" if kp_avg < bench["kp"] * 0.78 else "warning"
        weaknesses.append(
            {
                "priority": 100 - kp_score,
                "severity": sev,
                "category": "Macro Play",
                "title": "Baixa participação nas lutas e rotações (KP%)",
                "metricSummary": f"{kp_avg:.0f}% KP (meta {role}: ≥ {bench['kp']:.0f}%)",
                "whatIsHappening": f"Você participa de apenas {kp_avg:.0f}% dos abates da equipe, chegando atrasado em escaramuças ou ficando desconectado do tempo das lutas.",
                "whyItHappens": "Voltar base no momento errado (quando um objetivo está a 30s de nascer), empurrar rota lateral sem olhar se o time está prestes a lutar ou não olhar o minimapa durante trocas na selva próxima.",
                "howToThink": "Olhe o cronômetro de Dragão/Vastilarvas/Barão aos 1:15 antes de nascer: seu recall deve acontecer aos 0:50–1:00 para você chegar no rio junto do time, com vida cheia e itens comprados.",
                "howToTrain": "Configure um lembrete mental: toda vez que limpar uma onda de tropas, olhe o minimapa por 2 segundos e pergunte 'Meu caçador ou outra rota está perto de lutar? Consigo me mover primeiro?'.",
            }
        )

    if tower_avg < bench["towerDmg"] * 0.82 and not is_sup:
        weaknesses.append(
            {
                "priority": 100 - tower_score,
                "severity": "warning",
                "category": "Macro Play",
                "title": "Baixa conversão de pressão em torres e estruturas",
                "metricSummary": f"{tower_avg} dano em estruturas/jogo (meta {role}: ≥ {int(bench['towerDmg'])})",
                "whatIsHappening": "Mesmo quando vence trocas ou lutas, pouco dano é convertido em barricadas e torres — o que prolonga partidas ganhas e abre espaço para viradas.",
                "whyItHappens": "Perseguir abates sem valor após vencer uma luta ou dar recall imediato com onda grande perto da torre inimiga.",
                "howToThink": "Abate é meio, não fim. Sempre que eliminar o oponente ou vencer uma luta, pergunte imediatamente: 'Consigo levar barricada, torre ou tirar visão da selva antes de voltar base?'.",
                "howToTrain": "Após cada abate na fase de rotas, avalie em 3 segundos se é seguro empurrar a onda até a torre inimiga para pegar ao menos 1 barricada antes do recall.",
            }
        )

    if obj_avg < bench["objDmg"] * 0.80 and role in ("Jungle", "ADC", "Top", "Mid"):
        weaknesses.append(
            {
                "priority": 100 - obj_score,
                "severity": "warning",
                "category": "Macro Play",
                "title": "Baixa presença em objetivos neutros (Dragão / Barão / Vastilarvas)",
                "metricSummary": f"{obj_avg} dano em objetivos/jogo (meta {role}: ≥ {int(bench['objDmg'])})",
                "whatIsHappening": "Sua contribuição direta para derrubar Dragões, Vastilarvas e Barão está abaixo da referência da sua rota.",
                "whyItHappens": "Não preparar prioridade de rota antes do objetivo nascer, chegando atrasado ou deixando o caçador iniciar o objetivo sem cobertura.",
                "howToThink": "Prioridade de rota vem antes do objetivo: empurre a onda 30–40 segundos antes do objetivo nascer para forçar o inimigo a escolher entre perder farm ou chegar atrasado no rio.",
                "howToTrain": "Escolha 1 objetivo por jogo (ex.: primeiro Dragão ou Vastilarvas) para planejar o empurrão da rota 40s antes e rotacionar primeiro.",
            }
        )

    if dpm < bench["dpm"] * 0.85:
        weaknesses.append(
            {
                "priority": 100 - dpm_score,
                "severity": "warning",
                "category": "Micro Play",
                "title": "Baixo volume de dano em lutas (DPM)",
                "metricSummary": f"{dpm:.0f} dano/min (meta {role}: ≥ {int(bench['dpm'])}/min)",
                "whatIsHappening": "Seu dano por minuto está abaixo do esperado para a função, indicando excesso de cautela nas trocas ou janelas de ataque perdidas em teamfights.",
                "whyItHappens": "Hesitar em punir cooldowns inimigos na lane, ficar fora de alcance durante a luta ou cancelar ataques básicos ao se reposicionar (kiting).",
                "howToThink": "Em toda luta, identifique o alvo mais próximo que você pode bater com segurança enquanto mantém distância das habilidades de controle inimigas. Dano constante > esperar a jogada perfeita.",
                "howToTrain": "Pratique o ritmo de ataque-movimento (Attack-Move / 'A' + clique) e reveja 2 lutas de um replay recente observando quantos segundos ficou sem causar dano.",
            }
        )

    if avg_gd15 is not None and avg_gd15 <= -250:
        weaknesses.append(
            {
                "priority": 100 - lane_score + 5,
                "severity": "danger" if avg_gd15 <= -550 else "warning",
                "category": "Micro Play",
                "title": "Desvantagem recorrente na fase de rotas (GD@15 negativo)",
                "metricSummary": f"GD@15 médio de {avg_gd15} ouro" + (f" · CSD@15 {avg_csd15:+.1f}" if avg_csd15 is not None else ""),
                "whatIsHappening": "Você frequentemente termina os primeiros 15 minutos atrás em ouro/farm, entrando no meio de jogo sem prioridade.",
                "whyItHappens": "Trocas desfavoráveis nos níveis 1–3 (quando o inimigo pega nível 2 antes), recalls em ondas ruins (perdendo 1–2 ondas inteiras na torre) ou falta de respeito a matchups de early game forte.",
                "howToThink": "Controle os níveis chave (nível 2 na 2ª onda, nível 3 na 3ª, nível 6). Só dê recall depois de empurrar a onda até a torre inimiga (ou na onda de catapulta).",
                "howToTrain": "Assista aos primeiros 6 minutos de 2 derrotas recentes focando apenas em: 1) quem pegou nível 2 primeiro; 2) quantas tropas você perdeu em cada volta à base.",
            }
        )

    # Analisa campeões com maior concentração de derrotas do atleta
    champ_map: dict[str, dict[str, Any]] = {}
    for m in matches:
        ck = str(m["championName"] or m["championKey"] or "?")
        st = champ_map.setdefault(ck, {"name": ck, "games": 0, "wins": 0, "losses": 0})
        st["games"] += 1
        if m["win"]:
            st["wins"] += 1
        else:
            st["losses"] += 1

    bad_champs = sorted(
        [c for c in champ_map.values() if c["games"] >= 3 and (c["wins"] / c["games"]) < 0.40],
        key=lambda c: (-c["losses"], c["wins"] / c["games"]),
    )
    if bad_champs:
        bc = bad_champs[0]
        bc_wr = round(100.0 * bc["wins"] / bc["games"], 0)
        weaknesses.append(
            {
                "priority": 62,
                "severity": "warning",
                "category": "Micro Play",
                "title": f"Baixo aproveitamento com {bc['name']} ({bc['losses']} derrotas)",
                "metricSummary": f"{bc['wins']}V / {bc['losses']}D ({bc_wr:.0f}% WR em {bc['games']} jogos)",
                "whatIsHappening": f"{bc['name']} está drenando sua taxa de vitória ({bc_wr:.0f}% WR). Em jogos competitivos de time, esse pick tem gerado desvantagem recorrente.",
                "whyItHappens": "Pode ser falta de domínio dos limites de dano/matchups do campeão ou escolher o campeão em composições desfavoráveis.",
                "howToThink": "Antes de travar o campeão no draft, pergunte: 'Estou pegando por conforto real ou apenas por achar que dá counter?'. Priorize 3–4 campeões bem dominados (pool enxuta).",
                "howToTrain": f"Se quiser manter {bc['name']} na pool, faça um bloco focado de 10 partidas em SoloQ estudando os 3 matchups mais comuns; caso contrário, substitua temporariamente em jogos de time pelo seu melhor campeão.",
            }
        )

    weaknesses.sort(key=lambda w: -w["priority"])

    # --- Plano de Treino Prático + Metas acionáveis ---
    training_plan: list[dict[str, Any]] = []
    goals: list[dict[str, Any]] = []

    if not is_sup:
        goals.append(
            {
                "id": f"g_cs_{athlete['id']}",
                "title": f"Atingir {bench['csPerMin']:.1f} CS/min de média",
                "scope": "Micro Play",
                "current": round(cs_min, 1),
                "target": bench["csPerMin"],
                "unit": "CS/min",
                "done": cs_min >= bench["csPerMin"],
            }
        )
    goals.append(
        {
            "id": f"g_vis_{athlete['id']}",
            "title": f"Manter {bench['visionPerMin']:.2f} de Visão/min",
            "scope": "Macro Play",
            "current": round(vis_min, 2),
            "target": bench["visionPerMin"],
            "unit": "vis/min",
            "done": vis_min >= bench["visionPerMin"],
        }
    )
    goals.append(
        {
            "id": f"g_kp_{athlete['id']}",
            "title": f"Participar de {int(bench['kp'])}% dos abates (KP%)",
            "scope": "Macro Play",
            "current": round(kp_avg, 1),
            "target": bench["kp"],
            "unit": "%",
            "done": kp_avg >= bench["kp"],
        }
    )
    goals.append(
        {
            "id": f"g_pink_{athlete['id']}",
            "title": f"Comprar {bench['controlWards']:.1f} Sentinelas de Controle/jogo",
            "scope": "Macro Play",
            "current": round(pinks_avg, 1),
            "target": bench["controlWards"],
            "unit": "pinks",
            "done": pinks_avg >= bench["controlWards"],
        }
    )

    for idx_w, w in enumerate(weaknesses[:4], start=1):
        training_plan.append(
            {
                "step": idx_w,
                "category": w["category"],
                "focus": w["title"],
                "drill": w["howToTrain"],
                "mindset": w["howToThink"],
            }
        )

    # --- Solo vs. Em Equipe ---
    def _agg_slice(slice_m: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(slice_m)
        if n == 0:
            return {"games": 0, "wins": 0, "winRate": 0.0, "kda": 0.0, "csPerMin": 0.0, "visionPerMin": 0.0, "deathsAvg": 0.0}
        sw = sum(1 for x in slice_m if x["win"])
        sm = sum(max(1.0, float(x["durationSec"]) / 60.0) for x in slice_m)
        sk = sum(int(x["kills"]) for x in slice_m)
        sd = sum(int(x["deaths"]) for x in slice_m)
        sa = sum(int(x["assists"]) for x in slice_m)
        scs = sum(int(x["farm"]) for x in slice_m)
        sv = sum(int(x["vision"]) for x in slice_m)
        return {
            "games": n,
            "wins": sw,
            "winRate": round(100.0 * sw / n, 1),
            "kda": round((sk + sa) / max(1.0, float(sd)), 2),
            "csPerMin": round(scs / sm, 1),
            "visionPerMin": round(sv / sm, 2),
            "deathsAvg": round(sd / n, 1),
        }

    team_slice = [m for m in matches if m["isTeam"]]
    solo_slice = [m for m in matches if not m["isTeam"]]

    # --- Séries de Evolução (últimas até 12 partidas em ordem cronológica ASC) ---
    chrono = list(reversed(matches[:12]))
    def _series(vals: list[float]) -> list[float]:
        if not vals:
            return [0.0, 0.0]
        if len(vals) == 1:
            return [vals[0], vals[0]]
        return vals

    cs_pts = _series([round(m["farm"] / max(1.0, m["durationSec"] / 60.0), 1) for m in chrono])
    vis_pts = _series([round(m["vision"] / max(1.0, m["durationSec"] / 60.0), 2) for m in chrono])
    death_pts = _series([float(m["deaths"]) for m in chrono])
    kp_pts = _series([float(m["kp"]) for m in chrono])

    evolution = [
        {"key": "cs", "label": "Farm (CS / min)", "unit": "", "benchmark": bench["csPerMin"], "points": cs_pts},
        {"key": "vision", "label": "Visão / min", "unit": "", "benchmark": bench["visionPerMin"], "points": vis_pts},
        {"key": "deaths", "label": "Mortes por jogo", "unit": "", "benchmark": bench["deathsPerGame"], "points": death_pts, "lowerBetter": True},
        {"key": "kp", "label": "Participação (KP%)", "unit": "%", "benchmark": bench["kp"], "points": kp_pts},
    ]

    # --- Últimas 8 partidas do atleta com diagnóstico rápido por partida ---
    recent_out: list[dict[str, Any]] = []
    for m in matches[:8]:
        dur_m = max(1.0, float(m["durationSec"]) / 60.0)
        m_cs = round(m["farm"] / dur_m, 1)
        m_vis = round(m["vision"] / dur_m, 2)
        notes: list[str] = []
        if m["deaths"] >= int(round(bench["deathsPerGame"] + 2)):
            notes.append(f"Muitas mortes ({m['deaths']})")
        if not is_sup and m_cs < bench["csPerMin"] * 0.82:
            notes.append(f"CS baixo ({m_cs}/m)")
        if m_vis < bench["visionPerMin"] * 0.72:
            notes.append(f"Visão baixa ({m_vis}/m)")
        if not notes:
            notes.append("Boa execução geral" if m["win"] else "Números sólidos apesar da derrota")

        recent_out.append(
            {
                "id": m["matchId"],
                "date": m["date"],
                "queue": m["queue"],
                "isTeam": m["isTeam"],
                "accountNick": m["accountNick"],
                "championName": m["championName"],
                "championKey": m["championKey"],
                "championIcon": m["championIcon"],
                "win": m["win"],
                "kdaText": f"{m['kills']} / {m['deaths']} / {m['assists']}",
                "csPerMin": m_cs,
                "visionPerMin": m_vis,
                "kp": m["kp"],
                "note": " · ".join(notes),
            }
        )

    return {
        "profile": {
            **athlete,
            "totalGames": total_games,
            "soloGames": len(solo_slice),
            "teamGames": len(team_slice),
            "wins": wins,
            "losses": losses,
            "winRate": win_rate,
            "recentWinRate": recent_wr,
        },
        "scores": {
            "overall": overall_score,
            "micro": micro_score,
            "macro": macro_score,
            "radar": radar,
        },
        "microMetrics": micro_metrics,
        "macroMetrics": macro_metrics,
        "strengths": strengths[:5],
        "weaknesses": weaknesses[:6],
        "trainingPlan": training_plan,
        "soloVsTeam": {
            "solo": _agg_slice(solo_slice),
            "team": _agg_slice(team_slice),
        },
        "recentMatches": recent_out,
        "goals": goals,
        "evolution": evolution,
    }


async def _fetch_athlete_matches(
    db: Database,
    *,
    team_id: int,
    all_puuids: list[str],
    season_filter: str,
) -> list[dict[str, Any]]:
    if not all_puuids:
        return []
    rows = await db.fetch(
        """
        SELECT pp.partida_id,
               pp.atleta_puuid,
               a.nick AS account_nick,
               p.modo_jogo,
               p.inicio_em,
               p.duracao_seg,
               COALESCE(NULLIF(pp.campeao_chave, ''), c.chave, '') AS champ_key,
               COALESCE(NULLIF(pp.campeao_nome, ''), c.nome, 'Campeão') AS champ_name,
               COALESCE(NULLIF(pp.campeao_icone, ''), c.icone_url, '') AS champ_icon,
               pp.vitoria,
               pp.abates,
               pp.mortes,
               pp.assistencias,
               pp.participacao_abates,
               pp.farm,
               pp.ouro,
               pp.dano_campeoes,
               pp.dano_estruturas,
               pp.dano_objetivos,
               pp.visao,
               pp.sentinelas_controle,
               pp.gd_15,
               pp.csd_15,
               EXISTS (
                   SELECT 1 FROM partida_time_resumo ptr
                   WHERE ptr.partida_id = pp.partida_id AND ptr.time_id = $1
               ) AS is_team
        FROM partida_participantes pp
        JOIN partidas p ON p.id = pp.partida_id
        JOIN atletas a ON a.puuid = pp.atleta_puuid
        LEFT JOIN campeoes c ON c.id = pp.campeao_id
        WHERE pp.atleta_puuid = ANY($2::varchar[])
          AND ($3::text = '' OR p.temporada = $3::text)
        ORDER BY p.inicio_em DESC, p.id DESC
        """,
        team_id,
        all_puuids,
        season_filter,
    )
    out: list[dict[str, Any]] = []
    seen_match_ids: set[str] = set()
    for r in rows:
        mid = str(r["partida_id"])
        if mid in seen_match_ids:
            continue
        seen_match_ids.add(mid)
        dt: datetime = r["inicio_em"]
        out.append(
            {
                "matchId": mid,
                "accountNick": str(r["account_nick"] or ""),
                "queue": str(r["modo_jogo"] or "Partida"),
                "date": dt.astimezone(_BRT).strftime("%d/%m %H:%M"),
                "durationSec": int(r["duracao_seg"] or 1800),
                "championKey": str(r["champ_key"] or ""),
                "championName": str(r["champ_name"] or "Campeão"),
                "championIcon": str(r["champ_icon"] or ""),
                "win": bool(r["vitoria"]),
                "kills": int(r["abates"] or 0),
                "deaths": int(r["mortes"] or 0),
                "assists": int(r["assistencias"] or 0),
                "kp": int(r["participacao_abates"] or 0),
                "farm": int(r["farm"] or 0),
                "gold": int(r["ouro"] or 0),
                "damageChamps": int(r["dano_campeoes"] or 0),
                "damageStructures": int(r["dano_estruturas"] or 0),
                "damageObjectives": int(r["dano_objetivos"] or 0),
                "vision": int(r["visao"] or 0),
                "controlWards": int(r["sentinelas_controle"] or 0),
                "gd15": int(r["gd_15"]) if r["gd_15"] is not None else None,
                "csd15": int(r["csd_15"]) if r["csd_15"] is not None else None,
                "isTeam": bool(r["is_team"]),
            }
        )
    return out


async def get_training_report(
    db: Database,
    *,
    user_id: int,
    raw_team_id: str,
    player_id: str = "",
    season: str = "",
) -> dict[str, Any]:
    """Devolve o relatório real de Treino focado no atleta selecionado (todas as contas, Solo + Time)."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    season_key = analysis_service._normalize_season_key(season)
    season_filter = "" if season_key == "all" else season_key
    roster = await analysis_service._load_roster(db, team_id)

    if not roster:
        return {
            "teamId": str(team_id),
            "season": season_key,
            "availableSeasons": [match_service.current_season()],
            "athletes": [],
            "selectedPlayerId": "",
            "selectedAthlete": {},
            "goals": [],
            "evolution": [],
            "team": [],
            "players": [],
        }

    # Conta jogos por atleta para o seletor de atletas
    athletes_out: list[dict[str, Any]] = []
    req_pid = player_id.strip()
    selected_roster_item = roster[0]

    for m in roster:
        all_p = m.get("allPuuids", [m["puuid"]])
        cnt_row = await db.fetchrow(
            """
            SELECT COUNT(DISTINCT pp.partida_id)::int AS total_g,
                   COUNT(DISTINCT CASE WHEN EXISTS (
                       SELECT 1 FROM partida_time_resumo ptr
                       WHERE ptr.partida_id = pp.partida_id AND ptr.time_id = $1
                   ) THEN pp.partida_id END)::int AS team_g
            FROM partida_participantes pp
            JOIN partidas p ON p.id = pp.partida_id
            WHERE pp.atleta_puuid = ANY($2::varchar[])
              AND ($3::text = '' OR p.temporada = $3::text)
            """,
            team_id,
            all_p,
            season_filter,
        )
        tot_g = int(cnt_row["total_g"] or 0) if cnt_row else 0
        team_g = int(cnt_row["team_g"] or 0) if cnt_row else 0
        item = {
            "id": m["puuid"],
            "nick": m["nick"],
            "tag": m["tag"],
            "role": m["role"],
            "rank": m["rank"],
            "iconUrl": m.get("iconUrl", ""),
            "altAccounts": m.get("altAccounts", []),
            "totalGames": tot_g,
            "teamGames": team_g,
            "soloGames": max(0, tot_g - team_g),
        }
        athletes_out.append(item)
        if req_pid and req_pid in all_p:
            selected_roster_item = m

    selected_id = selected_roster_item["puuid"]
    selected_item_meta = next(a for a in athletes_out if a["id"] == selected_id)
    selected_matches = await _fetch_athlete_matches(
        db,
        team_id=team_id,
        all_puuids=selected_roster_item.get("allPuuids", [selected_id]),
        season_filter=season_filter,
    )
    report = evaluate_athlete_training(athlete=selected_item_meta, matches=selected_matches)
    available_seasons = await match_service.list_team_seasons(db, team_id)

    # Compatibilidade com Metas e Evolução + resumo de alertas
    team_alerts = [
        {
            "severity": w["severity"],
            "title": f"[{w['category']}] {w['title']}",
            "detail": w["metricSummary"],
        }
        for w in report["weaknesses"][:4]
    ]

    return {
        "teamId": str(team_id),
        "season": season_key,
        "seasonLabel": analysis_service._season_display_label(season_key),
        "availableSeasons": available_seasons,
        "athletes": athletes_out,
        "selectedPlayerId": selected_id,
        "selectedAthlete": report,
        "goals": report["goals"],
        "evolution": report["evolution"],
        "team": team_alerts,
        "players": [],
    }


async def sync_athlete_history_for_training(
    db: Database,
    riot_client: RiotClient,
    *,
    user_id: int,
    raw_team_id: str,
    player_id: str,
    season: str = "",
) -> dict[str, Any]:
    """Sincroniza partidas (Solo + Time) de TODAS as contas do atleta selecionado e retorna o relatório."""
    team_id = await team_service.ensure_team_owned(db, user_id=user_id, raw_team_id=raw_team_id)
    roster = await analysis_service._load_roster(db, team_id)
    clean_pid = player_id.strip()
    target = next((m for m in roster if clean_pid in m.get("allPuuids", [m["puuid"]])), None)
    if target is None:
        raise AppError(404, "Atleta não encontrado neste time.")

    # Executa sync seguro da temporada (inclui todas as contas principais + secundarias do time, solo + equipe)
    sync_result = await match_service.sync_team_matches(
        db,
        riot_client,
        user_id=user_id,
        raw_team_id=str(team_id),
        season=season,
        deep=True,
    )
    report = await get_training_report(
        db,
        user_id=user_id,
        raw_team_id=str(team_id),
        player_id=target["puuid"],
        season=season,
    )
    report["syncResult"] = sync_result
    return report
