"""Testes de integracao: autenticacao, sessao, refresh de uso unico e conta Riot."""

from __future__ import annotations

import httpx
import pytest


def _register_payload(email: str, nick: str = "Nicktag", tag: str = "BR1") -> dict[str, str]:
    return {"email": email, "password": "Password123", "nick": nick, "tag": tag, "region": "BR"}


@pytest.mark.asyncio
async def test_register_links_riot_account_and_login_flow(client: httpx.AsyncClient) -> None:
    resp = await client.post("/auth/register", json=_register_payload("Coach@Lider.gg", "Coach", "BR1"))
    assert resp.status_code == 201
    data = resp.json()
    assert data["accessToken"]
    assert data["refreshToken"]
    # Cadastro já vincula o PUUID: não há passo extra de vínculo.
    assert data["needsLink"] is False
    assert data["profile"]["email"] == "coach@lider.gg"
    assert data["profile"]["nick"] == "Coach"
    assert data["profile"]["tag"] == "BR1"
    assert data["profile"]["region"] == "BR"

    # E-mail repetido (case-insensitive), mesmo com outra conta Riot
    dup = await client.post("/auth/register", json=_register_payload("coach@lider.gg", "Outro", "BR1"))
    assert dup.status_code == 409
    assert dup.json() == {"message": "E-mail já cadastrado."}

    # Login só com e-mail e senha devolve o perfil Riot já vinculado
    login = await client.post(
        "/auth/login",
        json={"email": "coach@lider.gg", "password": "Password123"},
    )
    assert login.status_code == 200
    assert login.json()["needsLink"] is False
    assert login.json()["profile"]["nick"] == "Coach"

    # Mensagem idêntica para e-mail inexistente e senha errada
    wrong_pass = await client.post(
        "/auth/login",
        json={"email": "coach@lider.gg", "password": "SenhaErrada"},
    )
    unknown_email = await client.post(
        "/auth/login",
        json={"email": "naoexiste@lider.gg", "password": "Password123"},
    )
    assert wrong_pass.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_pass.json() == unknown_email.json() == {"message": "E-mail ou senha inválidos."}


@pytest.mark.asyncio
async def test_register_requires_riot_account(client: httpx.AsyncClient) -> None:
    missing = await client.post(
        "/auth/register",
        json={"email": "semnick@lider.gg", "password": "Password123"},
    )
    assert missing.status_code == 422
    assert "message" in missing.json()

    blank = await client.post("/auth/register", json=_register_payload("blank@lider.gg", "   ", "BR1"))
    assert blank.status_code == 422


@pytest.mark.asyncio
async def test_riot_account_can_only_belong_to_one_user(client: httpx.AsyncClient) -> None:
    first = await client.post("/auth/register", json=_register_payload("a@lider.gg", "Faker", "KR1"))
    assert first.status_code == 201

    # Mesmo Nick#Tag (PUUID) em outro e-mail -> recusado, e o e-mail não fica criado
    second = await client.post("/auth/register", json=_register_payload("b@lider.gg", "faker", "kr1"))
    assert second.status_code == 409
    assert second.json() == {"message": "Esta conta Riot já está vinculada a outro usuário."}
    login_b = await client.post("/auth/login", json={"email": "b@lider.gg", "password": "Password123"})
    assert login_b.status_code == 401

    # Trocar o vínculo para uma conta Riot já usada também é recusado
    other = await client.post("/auth/register", json=_register_payload("c@lider.gg", "Caps", "EUW"))
    headers = {"Authorization": f"Bearer {other.json()['accessToken']}"}
    relink = await client.put(
        "/me/riot-account",
        headers=headers,
        json={"nick": "Faker", "tag": "KR1", "region": "BR"},
    )
    assert relink.status_code == 409


@pytest.mark.asyncio
async def test_refresh_rotation_and_reuse_detection(client: httpx.AsyncClient) -> None:
    reg = await client.post("/auth/register", json=_register_payload("sessao@lider.gg", "Sessao"))
    assert reg.status_code == 201
    rt1 = reg.json()["refreshToken"]

    # Primeira rotação funciona
    r1 = await client.post("/auth/refresh", json={"refreshToken": rt1})
    assert r1.status_code == 200
    rt2 = r1.json()["refreshToken"]
    assert rt2 != rt1

    # Reutilizar rt1 falha e revoga toda a cadeia (incluindo rt2)
    reuse = await client.post("/auth/refresh", json={"refreshToken": rt1})
    assert reuse.status_code == 401
    assert "message" in reuse.json()

    after_revoke = await client.post("/auth/refresh", json={"refreshToken": rt2})
    assert after_revoke.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_token_and_returns_204(client: httpx.AsyncClient) -> None:
    reg = await client.post("/auth/register", json=_register_payload("logout@lider.gg", "Logout"))
    rt = reg.json()["refreshToken"]

    out = await client.post("/auth/logout", json={"refreshToken": rt})
    assert out.status_code == 204
    assert out.content == b""

    retry = await client.post("/auth/refresh", json={"refreshToken": rt})
    assert retry.status_code == 401


@pytest.mark.asyncio
async def test_me_and_update_riot_account(client: httpx.AsyncClient) -> None:
    reg = await client.post("/auth/register", json=_register_payload("riot@lider.gg", "Nicktag"))
    token = reg.json()["accessToken"]
    headers = {"Authorization": f"Bearer {token}"}

    me_before = await client.get("/me", headers=headers)
    assert me_before.status_code == 200
    assert me_before.json()["needsLink"] is False
    assert me_before.json()["profile"]["nick"] == "Nicktag"

    # Edição de perfil: troca o vínculo para outra conta Riot
    linked = await client.put(
        "/me/riot-account",
        headers=headers,
        json={"nick": "NovoNick", "tag": "BR2", "region": "BR"},
    )
    assert linked.status_code == 200
    body = linked.json()
    assert body["needsLink"] is False
    assert body["profile"]["nick"] == "NovoNick"
    assert body["profile"]["tag"] == "BR2"

    me_after = await client.get("/me", headers=headers)
    assert me_after.status_code == 200
    assert me_after.json()["profile"]["nick"] == "NovoNick"
