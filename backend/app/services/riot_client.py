"""Resolucao de contas Riot (Nick#Tag -> PUUID + maior elo) em modo fake ou real."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
import hashlib
import logging
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.errors import AppError

logger = logging.getLogger("lider.riot")

_REGION_TO_CLUSTER: dict[str, str] = {
    "BR": "americas",
    "NA": "americas",
    "LAN": "americas",
    "EUW": "europe",
    "EUNE": "europe",
    "KR": "asia",
}

_REGION_TO_PLATFORM: dict[str, str] = {
    "BR": "br1",
    "NA": "na1",
    "LAN": "la1",
    "EUW": "euw1",
    "EUNE": "eun1",
    "KR": "kr",
}

_TIER_ORDER: dict[str, int] = {
    "IRON": 1,
    "BRONZE": 2,
    "SILVER": 3,
    "GOLD": 4,
    "PLATINUM": 5,
    "EMERALD": 6,
    "DIAMOND": 7,
    "MASTER": 8,
    "GRANDMASTER": 9,
    "CHALLENGER": 10,
}

_TIER_PT: dict[str, str] = {
    "IRON": "Ferro",
    "BRONZE": "Bronze",
    "SILVER": "Prata",
    "GOLD": "Ouro",
    "PLATINUM": "Platina",
    "EMERALD": "Esmeralda",
    "DIAMOND": "Diamante",
    "MASTER": "Mestre",
    "GRANDMASTER": "Grão-Mestre",
    "CHALLENGER": "Desafiante",
}

_APEX_TIERS = {"MASTER", "GRANDMASTER", "CHALLENGER"}
_DIVISION_ORDER: dict[str, int] = {"IV": 1, "III": 2, "II": 3, "I": 4}
_RANKED_QUEUES = {"RANKED_SOLO_5x5", "RANKED_FLEX_SR"}


def pick_highest_rank(entries: list[dict]) -> str:
    """Retorna o maior elo (Solo/Duo ou Flex) formatado em portugues, ex.: 'Diamante II'."""
    best_score: tuple[int, int, int] = (0, 0, -1)
    best_label = ""

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        queue = str(entry.get("queueType") or "")
        if queue and queue not in _RANKED_QUEUES:
            continue

        tier = str(entry.get("tier") or "").upper()
        tier_rank = _TIER_ORDER.get(tier, 0)
        if tier_rank == 0:
            continue

        division = str(entry.get("rank") or "").upper()
        div_rank = 4 if tier in _APEX_TIERS else _DIVISION_ORDER.get(division, 0)
        lp = int(entry.get("leaguePoints") or 0)

        score = (tier_rank, div_rank, lp)
        if score > best_score:
            best_score = score
            tier_pt = _TIER_PT[tier]
            if tier in _APEX_TIERS:
                best_label = f"{tier_pt} {lp} LP" if lp > 0 else tier_pt
            elif division:
                best_label = f"{tier_pt} {division}"
            else:
                best_label = tier_pt

    return best_label or "Sem elo"


@dataclass(frozen=True)
class RiotAccount:
    puuid: str
    nick: str
    tag: str
    region: str
    level: int = 1
    icon_url: str = ""
    highest_rank: str = ""


class RiotClient:
    """Resolve Nick#Tag em PUUID e (em modo real) busca o maior elo via league-v4.

    - RIOT_MODE=fake: gera um PUUID deterministico a partir de Nick#Tag (sem rede).
    - RIOT_MODE=real: consulta account-v1 + league-v4 da Riot API via HTTPS.
    """

    def __init__(
        self,
        *,
        mode: str = "fake",
        api_key: str = "",
        timeout_seconds: float = 10.0,
    ) -> None:
        self.mode = mode
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self._dd_version: str = ""
        # Controle dinamico dos cabecalhos X-App-Rate-Limit / X-App-Rate-Limit-Count da Riot
        self._window_remaining: dict[int, int] = {}
        self._exhausted_until: float = 0.0

    async def _get_ddragon_version(self, client: httpx.AsyncClient) -> str:
        """Obtém e faz cache da versão mais recente do Data Dragon para suportar ícones novos."""
        if self._dd_version:
            return self._dd_version
        try:
            resp = await client.get("https://ddragon.leagueoflegends.com/api/versions.json", timeout=4.0)
            if resp.status_code == 200:
                versions = resp.json()
                if isinstance(versions, list) and versions and isinstance(versions[0], str):
                    self._dd_version = versions[0].strip()
                    return self._dd_version
        except Exception:  # pragma: no cover - fallback seguro offline
            pass
        self._dd_version = "15.15.1"
        return self._dd_version

    async def _fetch_summoner_profile(
        self,
        client: httpx.AsyncClient,
        *,
        puuid: str,
        region: str,
    ) -> tuple[int, str]:
        """Consulta summoner-v4 por PUUID para obter nível e ícone atual da conta (melhor esforço)."""
        platform = _REGION_TO_PLATFORM.get(region.upper(), "br1")
        url = (
            f"https://{platform}.api.riotgames.com/lol/summoner/v4/summoners/"
            f"by-puuid/{quote(puuid, safe='')}"
        )
        try:
            resp = await client.get(url, headers={"X-Riot-Token": self.api_key})
            self._observe_rate_headers(resp.headers)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    level = max(1, int(data.get("summonerLevel") or 1))
                    icon_id = int(data.get("profileIconId") or 0)
                    icon_url = ""
                    if icon_id >= 0:
                        dd_ver = await self._get_ddragon_version(client)
                        icon_url = f"https://ddragon.leagueoflegends.com/cdn/{dd_ver}/img/profileicon/{icon_id}.png"
                    return level, icon_url
        except Exception as exc:  # pragma: no cover - erro transitorio de rede
            logger.warning("Nao foi possivel obter summoner-v4 para %s: %s", puuid, exc)
        return 1, ""

    def _observe_rate_headers(self, headers: httpx.Headers) -> float:
        """Lê os cabeçalhos de rate-limit da Riot e devolve pausa curta recomendada (segundos)."""
        raw_limit = headers.get("X-App-Rate-Limit", "")
        raw_count = headers.get("X-App-Rate-Limit-Count", "")
        if not raw_limit or not raw_count:
            return 0.0

        limits: dict[int, int] = {}
        for token in raw_limit.split(","):
            parts = token.strip().split(":")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                limits[int(parts[1])] = int(parts[0])

        pause_sec = 0.0
        for token in raw_count.split(","):
            parts = token.strip().split(":")
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                win = int(parts[1])
                cnt = int(parts[0])
                lim = limits.get(win)
                if lim is not None:
                    rem = max(0, lim - cnt)
                    self._window_remaining[win] = rem
                    if win <= 2 and rem <= 3:
                        pause_sec = max(pause_sec, 1.05)
                    elif win >= 60 and rem <= 6:
                        # Quase no teto da janela de 2 minutos: segura novas rajadas por ~22s
                        self._exhausted_until = max(self._exhausted_until, time.monotonic() + 22.0)
        return pause_sec

    def quota_status(self, min_long_window_remaining: int = 8) -> tuple[bool, int]:
        """Indica se ainda há folga segura na janela de 2 min da Riot API e segundos de espera."""
        now = time.monotonic()
        if now < self._exhausted_until:
            return False, max(1, int(round(self._exhausted_until - now)))
        for win, rem in self._window_remaining.items():
            if win >= 60 and rem < min_long_window_remaining:
                return False, 20
        return True, 0

    async def resolve_account(
        self,
        nick: str,
        tag: str,
        region: str = "BR",
    ) -> RiotAccount:
        clean_nick = nick.strip()
        clean_tag = tag.strip().lstrip("#")
        clean_region = region.strip().upper() or "BR"

        if self.mode == "fake":
            return self._resolve_fake(clean_nick, clean_tag, clean_region)
        return await self._resolve_real(clean_nick, clean_tag, clean_region)

    @staticmethod
    def _resolve_fake(nick: str, tag: str, region: str) -> RiotAccount:
        # PUUID deterministico baseado em nick#tag (independente de maiusculas/minusculas),
        # cabendo no limite VARCHAR(78) da Riot.
        seed = f"{nick.lower()}#{tag.lower()}".encode("utf-8")
        digest = hashlib.sha256(seed).hexdigest()
        puuid = f"fake_{digest}"
        icon_id = 1 + (int(digest[:4], 16) % 28)
        level = 50 + (int(digest[4:6], 16) % 300)
        return RiotAccount(
            puuid=puuid,
            nick=nick,
            tag=tag,
            region=region,
            level=level,
            icon_url=f"https://ddragon.leagueoflegends.com/cdn/15.15.1/img/profileicon/{icon_id}.png",
            highest_rank="",
        )

    async def _fetch_highest_rank(
        self,
        client: httpx.AsyncClient,
        *,
        puuid: str,
        region: str,
    ) -> str:
        """Consulta league-v4 (melhor esforco: nunca bloqueia o cadastro do time)."""
        platform = _REGION_TO_PLATFORM.get(region, "br1")
        url = (
            f"https://{platform}.api.riotgames.com/lol/league/v4/entries/"
            f"by-puuid/{quote(puuid, safe='')}"
        )
        try:
            resp = await client.get(url, headers={"X-Riot-Token": self.api_key})
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, list):
                    return pick_highest_rank(payload)
        except Exception as exc:  # pragma: no cover - erro transitorio de rede
            logger.warning("Nao foi possivel obter elo em league-v4 para %s: %s", puuid, exc)
        return ""

    async def _resolve_real(self, nick: str, tag: str, region: str) -> RiotAccount:
        if not self.api_key:
            raise AppError(
                503,
                "Serviço da Riot indisponível: chave da API não configurada no servidor.",
            )

        cluster = _REGION_TO_CLUSTER.get(region, "americas")
        encoded_nick = quote(nick, safe="")
        encoded_tag = quote(tag, safe="")
        url = (
            f"https://{cluster}.api.riotgames.com/riot/account/v1/accounts/"
            f"by-riot-id/{encoded_nick}/{encoded_tag}"
        )

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.get(url, headers={"X-Riot-Token": self.api_key})
                if response.status_code == 404:
                    raise AppError(404, f"Conta Riot {nick}#{tag} não encontrada.")
                if response.status_code == 429:
                    raise AppError(
                        429,
                        "Limite de consultas à Riot API atingido. Tente novamente em instantes.",
                    )
                if response.status_code in (401, 403):
                    raise AppError(502, "Falha de autenticação do servidor com a Riot API.")
                if response.status_code >= 400:
                    raise AppError(502, "Erro ao consultar a Riot API.")

                data = response.json()
                puuid = str(data.get("puuid", "")).strip()
                if not puuid:
                    raise AppError(502, "Resposta inesperada da Riot API.")

                highest_rank, (level, icon_url) = await asyncio.gather(
                    self._fetch_highest_rank(client, puuid=puuid, region=region),
                    self._fetch_summoner_profile(client, puuid=puuid, region=region),
                )
        except AppError:
            raise
        except httpx.TimeoutException as exc:
            raise AppError(504, "Tempo esgotado ao consultar a Riot API.") from exc
        except httpx.HTTPError as exc:
            raise AppError(502, "Não foi possível comunicar com a Riot API.") from exc

        return RiotAccount(
            puuid=puuid,
            nick=str(data.get("gameName") or nick),
            tag=str(data.get("tagLine") or tag),
            region=region,
            level=level,
            icon_url=icon_url,
            highest_rank=highest_rank,
        )

    async def resolve_by_puuid(
        self,
        puuid: str,
        region: str = "BR",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> RiotAccount | None:
        """Busca o Nick#Tag ATUAL, nível, ícone de invocador e maior elo diretamente pelo PUUID."""
        clean_puuid = puuid.strip()
        clean_region = region.strip().upper() or "BR"
        if self.mode != "real" or not self.api_key or not clean_puuid or clean_puuid.startswith("fake_"):
            return None

        cluster = _REGION_TO_CLUSTER.get(clean_region, "americas")
        acc_url = f"https://{cluster}.api.riotgames.com/riot/account/v1/accounts/by-puuid/{quote(clean_puuid, safe='')}"

        async def _run(http_client: httpx.AsyncClient) -> RiotAccount | None:
            try:
                acc_resp = await http_client.get(acc_url, headers={"X-Riot-Token": self.api_key})
                self._observe_rate_headers(acc_resp.headers)
                if acc_resp.status_code != 200:
                    return None
                acc_data = acc_resp.json()
                game_name = str(acc_data.get("gameName") or "").strip()
                tag_line = str(acc_data.get("tagLine") or "").strip()
                if not game_name:
                    return None
                highest_rank, (level, icon_url) = await asyncio.gather(
                    self._fetch_highest_rank(http_client, puuid=clean_puuid, region=clean_region),
                    self._fetch_summoner_profile(http_client, puuid=clean_puuid, region=clean_region),
                )
                return RiotAccount(
                    puuid=clean_puuid,
                    nick=game_name,
                    tag=tag_line or clean_region,
                    region=clean_region,
                    level=level,
                    icon_url=icon_url,
                    highest_rank=highest_rank,
                )
            except Exception as exc:  # pragma: no cover - melhor esforco
                logger.warning("Falha ao atualizar identidade por PUUID (%s): %s", clean_puuid, exc)
                return None

        if client is not None:
            return await _run(client)
        async with self.session() as own_client:
            return await _run(own_client)

    async def refresh_identities_batch(
        self,
        puuid_regions: list[tuple[str, str]],
        *,
        max_concurrency: int = 4,
    ) -> dict[str, RiotAccount]:
        """Atualiza Nick#Tag, ícone, nível e elo em lote por PUUID respeitando a cota da Riot."""
        if self.mode != "real" or not self.api_key or not puuid_regions:
            return {}
        ok_quota, _w = self.quota_status(min_long_window_remaining=12)
        if not ok_quota:
            return {}

        dedup: dict[str, str] = {}
        for uid, reg in puuid_regions:
            if uid and not uid.startswith("fake_") and uid not in dedup:
                dedup[uid] = reg or "BR"
        if not dedup:
            return {}

        sem = asyncio.Semaphore(max(1, max_concurrency))
        out: dict[str, RiotAccount] = {}
        async with self.session() as client:
            async def _one(u: str, r: str) -> None:
                async with sem:
                    acc = await self.resolve_by_puuid(u, r, client=client)
                    if acc is not None:
                        out[u] = acc

            await asyncio.gather(*(_one(u, r) for u, r in dedup.items()))
        return out

    # --------------------------------------------------------- Match-v5 ------
    @asynccontextmanager
    async def session(self) -> AsyncIterator[httpx.AsyncClient]:
        """Reaproveita conexoes TLS (Keep-Alive) durante sincronizacoes e buscas em lote."""
        limits = httpx.Limits(max_connections=12, max_keepalive_connections=10)
        async with httpx.AsyncClient(timeout=self.timeout_seconds, limits=limits) as client:
            yield client

    async def _get_json_with_retry(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> Any:
        if not self.api_key:
            raise AppError(
                503,
                "Serviço da Riot indisponível: chave da API não configurada no servidor.",
            )

        for attempt in range(3):
            resp = await client.get(
                url,
                params=params,
                headers={"X-Riot-Token": self.api_key},
            )
            short_pause = self._observe_rate_headers(resp.headers)
            if resp.status_code == 429:
                retry_raw = float(resp.headers.get("Retry-After", "4") or 4)
                self._exhausted_until = max(self._exhausted_until, time.monotonic() + min(retry_raw, 60.0))
                if attempt < 2 and retry_raw <= 8.0:
                    await asyncio.sleep(max(0.6, retry_raw))
                    continue
                raise AppError(
                    429,
                    "Limite de consultas à Riot API atingido. Os dados já baixados foram salvos; aguarde alguns segundos para continuar.",
                )
            if short_pause > 0:
                await asyncio.sleep(short_pause)
            if resp.status_code == 404:
                return None
            if resp.status_code in (401, 403):
                raise AppError(
                    502,
                    "Chave da Riot API inválida ou expirada (chaves RGAPI de dev expiram em 24h).",
                )
            if resp.status_code >= 400:
                raise AppError(502, f"Erro ao consultar a Riot API (HTTP {resp.status_code}).")
            return resp.json()
        return None

    async def fetch_match_ids(
        self,
        puuid: str,
        *,
        region: str = "BR",
        count: int = 100,
        start: int = 0,
        queue: int | None = None,
        start_time: int | None = None,
        end_time: int | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> list[str]:
        cluster = _REGION_TO_CLUSTER.get(region.upper(), "americas")
        url = (
            f"https://{cluster}.api.riotgames.com/lol/match/v5/matches/"
            f"by-puuid/{quote(puuid, safe='')}/ids"
        )
        query_params: dict[str, Any] = {
            "start": max(0, int(start)),
            "count": min(max(1, int(count)), 100),
        }
        if queue is not None:
            query_params["queue"] = int(queue)
        if start_time is not None and start_time > 0:
            query_params["startTime"] = int(start_time)
        if end_time is not None and end_time > 0:
            query_params["endTime"] = int(end_time)

        try:
            if client is not None:
                data = await self._get_json_with_retry(client, url, params=query_params)
                return [str(x) for x in (data or []) if x]
            async with self.session() as own_client:
                data = await self._get_json_with_retry(own_client, url, params=query_params)
                return [str(x) for x in (data or []) if x]
        except AppError:
            raise
        except httpx.TimeoutException as exc:
            raise AppError(504, "Tempo esgotado ao buscar histórico na Riot API.") from exc
        except httpx.HTTPError as exc:
            raise AppError(502, "Não foi possível comunicar com a Riot API.") from exc

    async def fetch_match_detail_only(
        self,
        match_id: str,
        *,
        region: str = "BR",
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any] | None:
        """Busca apenas o JSON principal da partida (1 requisição — ideal para partidas solo)."""
        cluster = _REGION_TO_CLUSTER.get(region.upper(), "americas")
        detail_url = f"https://{cluster}.api.riotgames.com/lol/match/v5/matches/{quote(match_id, safe='')}"
        try:
            if client is not None:
                data = await self._get_json_with_retry(client, detail_url)
                return data if isinstance(data, dict) else None
            async with self.session() as own_client:
                data = await self._get_json_with_retry(own_client, detail_url)
                return data if isinstance(data, dict) else None
        except AppError:
            raise
        except httpx.TimeoutException as exc:
            raise AppError(504, "Tempo esgotado ao baixar partida na Riot API.") from exc
        except httpx.HTTPError as exc:
            raise AppError(502, "Não foi possível comunicar com a Riot API.") from exc

    async def fetch_match_bundle(
        self,
        match_id: str,
        *,
        region: str = "BR",
        client: httpx.AsyncClient | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Busca detalhe + timeline em paralelo reutilizando a mesma sessao HTTPS."""
        cluster = _REGION_TO_CLUSTER.get(region.upper(), "americas")
        encoded_id = quote(match_id, safe="")
        detail_url = f"https://{cluster}.api.riotgames.com/lol/match/v5/matches/{encoded_id}"
        timeline_url = f"{detail_url}/timeline"

        async def _run(http_client: httpx.AsyncClient) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
            detail, timeline = await asyncio.gather(
                self._get_json_with_retry(http_client, detail_url),
                self._get_json_with_retry(http_client, timeline_url),
            )
            if not isinstance(detail, dict):
                return None, None
            return detail, (timeline if isinstance(timeline, dict) else None)

        try:
            if client is not None:
                return await _run(client)
            async with self.session() as own_client:
                return await _run(own_client)
        except AppError:
            raise
        except httpx.TimeoutException as exc:
            raise AppError(504, "Tempo esgotado ao baixar detalhes da partida na Riot API.") from exc
        except httpx.HTTPError as exc:
            raise AppError(502, "Não foi possível comunicar com a Riot API.") from exc

    async def fetch_rank_by_puuid(
        self,
        puuid: str,
        *,
        region: str = "BR",
        client: httpx.AsyncClient | None = None,
    ) -> str:
        if self.mode != "real" or not self.api_key:
            return ""
        if client is not None:
            return await self._fetch_highest_rank(client, puuid=puuid, region=region.upper())
        async with self.session() as own_client:
            return await self._fetch_highest_rank(own_client, puuid=puuid, region=region.upper())

    async def fetch_ranks_batch(
        self,
        puuids: list[str],
        *,
        region: str = "BR",
        max_concurrency: int = 5,
    ) -> dict[str, str]:
        """Busca elos de varios jogadores em paralelo com limite seguro de concorrencia."""
        if self.mode != "real" or not self.api_key or not puuids:
            return {}
        sem = asyncio.Semaphore(max(1, max_concurrency))
        unique = list(dict.fromkeys(p for p in puuids if p and not p.startswith("fake_")))
        out: dict[str, str] = {}

        async with self.session() as client:
            async def _one(uid: str) -> None:
                async with sem:
                    rank = await self._fetch_highest_rank(client, puuid=uid, region=region.upper())
                    if rank:
                        out[uid] = rank

            await asyncio.gather(*(_one(uid) for uid in unique))
        return out
