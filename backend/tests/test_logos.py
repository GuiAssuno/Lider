"""Testes de integracao: upload do logo do time (Etapa 4)."""

from __future__ import annotations

import io

import httpx
from PIL import Image
import pytest

_TEAM_BODY = {
    "name": "Raven Esports",
    "tag": "RVN",
    "members": [{"nick": "Alpha", "tag": "BR1"}, {"nick": "Beta", "tag": "BR1"}],
}


def _image_bytes(fmt: str = "PNG", size: tuple[int, int] = (300, 150), color=(200, 30, 30, 255)) -> bytes:
    mode = "RGBA" if fmt in ("PNG", "WEBP") else "RGB"
    img = Image.new(mode, size, color if mode == "RGBA" else color[:3])
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


async def _setup(client: httpx.AsyncClient, email: str) -> tuple[dict[str, str], str]:
    nick = email.split("@", 1)[0]
    reg = await client.post(
        "/auth/register",
        json={"email": email, "password": "Password123", "nick": nick, "tag": "BR1"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['accessToken']}"}
    created = await client.post("/teams", headers=headers, json=_TEAM_BODY)
    assert created.status_code == 201
    return headers, created.json()["team"]["id"]


async def _upload(client, headers, team_id, data: bytes, filename: str = "logo.png", ctype: str = "image/png"):
    return await client.post(
        f"/teams/{team_id}/logo",
        headers=headers,
        files={"file": (filename, data, ctype)},
    )


def _media_path(url: str) -> str:
    assert url.startswith("http://testserver/media/logos/")
    return url.removeprefix("http://testserver")


@pytest.mark.asyncio
async def test_upload_reencodes_to_square_webp_and_lists_url(client: httpx.AsyncClient) -> None:
    headers, team_id = await _setup(client, "logo@lider.gg")

    resp = await _upload(client, headers, team_id, _image_bytes("JPEG", (800, 400)), "foto.jpg", "image/jpeg")
    assert resp.status_code == 200, resp.text
    url = resp.json()["logoPath"]
    assert resp.json()["teamId"] == team_id
    assert url.endswith(".png")

    # Arquivo servido, recodificado em PNG 512x512 (preenchimento, sem corte)
    served = await client.get(_media_path(url))
    assert served.status_code == 200
    assert "immutable" in served.headers.get("cache-control", "")
    img = Image.open(io.BytesIO(served.content))
    assert img.format == "PNG"
    assert img.size == (512, 512)
    assert img.convert("RGBA").getpixel((256, 10))[3] == 0  # faixa transparente do preenchimento

    # A listagem devolve a URL pública
    listed = await client.get("/teams", headers=headers)
    assert listed.json()["teams"][0]["logoPath"] == url

    # Editar o time sem trocar o logo preserva a URL (logoPath enviado é ignorado)
    edited = await client.put(
        f"/teams/{team_id}",
        headers=headers,
        json={**_TEAM_BODY, "name": "Raven Prime", "logoPath": "https://malicioso.example/x.png"},
    )
    assert edited.status_code == 200
    assert edited.json()["team"]["logoPath"] == url


@pytest.mark.asyncio
async def test_replacing_logo_deletes_old_file_and_delete_team_cleans_up(client: httpx.AsyncClient) -> None:
    headers, team_id = await _setup(client, "troca@lider.gg")

    first = (await _upload(client, headers, team_id, _image_bytes("PNG"))).json()["logoPath"]
    second_resp = await _upload(client, headers, team_id, _image_bytes("WEBP", color=(0, 0, 255, 255)), "l.webp", "image/webp")
    assert second_resp.status_code == 200
    second = second_resp.json()["logoPath"]
    assert second != first

    assert (await client.get(_media_path(first))).status_code == 404
    assert (await client.get(_media_path(second))).status_code == 200

    deleted = await client.delete(f"/teams/{team_id}", headers=headers)
    assert deleted.status_code == 200
    assert (await client.get(_media_path(second))).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("data", "filename", "ctype", "expected_status"),
    [
        (b"isto nao e uma imagem", "falso.png", "image/png", 400),
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "x.svg", "image/svg+xml", 400),
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "corrompido.png", "image/png", 400),
        (None, "gif.gif", "image/gif", 400),        # GIF recusado
        (None, "mini.png", "image/png", 400),       # pequena demais
        (None, "bomba.png", "image/png", 400),      # pixels demais
        (b"\x00" * (2 * 1024 * 1024 + 10), "grande.png", "image/png", 413),
    ],
)
async def test_upload_rejects_invalid_files(client, data, filename, ctype, expected_status) -> None:
    headers, team_id = await _setup(client, f"inv{abs(hash(filename)) % 10_000}@lider.gg")
    if data is None:
        if filename == "gif.gif":
            data = _image_bytes("GIF", (200, 200))
        elif filename == "mini.png":
            data = _image_bytes("PNG", (32, 32))
        else:
            data = _image_bytes("PNG", (5000, 5000))  # cor sólida comprime para poucos KB

    resp = await _upload(client, headers, team_id, data, filename, ctype)
    assert resp.status_code == expected_status, resp.text
    assert resp.json()["message"]

    listed = await client.get("/teams", headers=headers)
    assert listed.json()["teams"][0]["logoPath"] == ""


@pytest.mark.asyncio
async def test_upload_requires_auth_and_ownership(client: httpx.AsyncClient) -> None:
    headers_a, team_a = await _setup(client, "donoa@lider.gg")
    headers_b, _ = await _setup(client, "donob@lider.gg")

    no_auth = await client.post(
        f"/teams/{team_a}/logo",
        files={"file": ("l.png", _image_bytes(), "image/png")},
    )
    assert no_auth.status_code == 401

    other_owner = await _upload(client, headers_b, team_a, _image_bytes())
    assert other_owner.status_code == 404
    assert other_owner.json() == {"message": "Time não encontrado."}

    listed_a = await client.get("/teams", headers=headers_a)
    assert listed_a.json()["teams"][0]["logoPath"] == ""
