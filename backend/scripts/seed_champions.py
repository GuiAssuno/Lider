"""Popula (ou atualiza) as tabelas `campeoes` e `campeao_tags` a partir de data/.

Fontes padrao:
    - data/champs.json  (id numerico, chave, nome, icone Data Dragon, patch)
    - data/eixos.json   (engage, dive, poke, peel, split, pick, dmg, early, mid, late)

Uso (a partir da pasta backend/):
    python scripts/seed_champions.py
    python scripts/seed_champions.py --test
    python scripts/seed_champions.py --url postgresql://lider:lider@127.0.0.1:5433/lider
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import re
import sys

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import asyncpg

from app.config import get_settings

DEFAULT_CHAMPS_PATH = REPO_ROOT / "data" / "champs.json"
DEFAULT_EIXOS_PATH = REPO_ROOT / "data" / "eixos.json"

_EXPECTED_SCHEMA = ["engage", "dive", "poke", "peel", "split", "pick", "dmg", "early", "mid", "late"]
_DDRAGON_PATCH_RE = re.compile(r"/cdn/([^/]+)/img/")


def _normalize_icon_url(raw: str) -> str:
    url = (raw or "").strip()
    if url.startswith("http://"):
        return "https://" + url.removeprefix("http://")
    return url


def _extract_patch(entry: dict) -> str:
    icon = str(entry.get("icon") or "")
    match = _DDRAGON_PATCH_RE.search(icon)
    if match:
        return match.group(1)
    return str(entry.get("patchLastChanged") or "")


def load_champion_datasets(
    champs_path: Path = DEFAULT_CHAMPS_PATH,
    eixos_path: Path = DEFAULT_EIXOS_PATH,
) -> tuple[list[tuple], list[tuple], list[str]]:
    """Valida e prepara as linhas para `campeoes` e `campeao_tags`."""
    champs_raw: dict = json.loads(champs_path.read_text(encoding="utf-8"))
    eixos_raw: dict = json.loads(eixos_path.read_text(encoding="utf-8"))

    schema = eixos_raw.get("_schema")
    if schema != _EXPECTED_SCHEMA:
        raise ValueError(
            f"Esquema inesperado em {eixos_path.name}: esperado {_EXPECTED_SCHEMA}, recebido {schema}"
        )

    champions_rows: list[tuple] = []
    key_to_id: dict[str, int] = {}

    for key, entry in champs_raw.items():
        champ_id = int(entry["id"])
        champ_key = str(entry.get("key") or key).strip()
        champ_name = str(entry.get("name") or champ_key).strip()
        icon_url = _normalize_icon_url(str(entry.get("icon") or ""))
        patch = _extract_patch(entry)

        champions_rows.append((champ_id, champ_key, champ_name, icon_url, patch))
        key_to_id[key] = champ_id
        key_to_id[champ_key] = champ_id

    tags_rows: list[tuple] = []
    missing_in_champs: list[str] = []

    for champ_key, values in eixos_raw.get("champions", {}).items():
        if len(values) != 10:
            raise ValueError(f"Campeao '{champ_key}' em {eixos_path.name} deve ter 10 valores.")
        champ_id = key_to_id.get(champ_key)
        if champ_id is None:
            missing_in_champs.append(champ_key)
            continue

        engage, dive, poke, peel, split, pick, dmg, early, mid, late = values
        tags_rows.append(
            (
                champ_id,
                int(engage),
                int(dive),
                int(poke),
                int(peel),
                int(split),
                int(pick),
                str(dmg).upper(),
                int(early),
                int(mid),
                int(late),
            )
        )

    return champions_rows, tags_rows, sorted(missing_in_champs)


async def seed_champions(
    database_url: str,
    *,
    champs_path: Path = DEFAULT_CHAMPS_PATH,
    eixos_path: Path = DEFAULT_EIXOS_PATH,
) -> tuple[int, int, list[str]]:
    champions_rows, tags_rows, missing = load_champion_datasets(champs_path, eixos_path)

    conn = await asyncpg.connect(database_url)
    try:
        async with conn.transaction():
            await conn.executemany(
                """
                INSERT INTO campeoes (id, chave, nome, icone_url, patch, atualizado_em)
                VALUES ($1, $2, $3, $4, $5, NOW())
                ON CONFLICT (id) DO UPDATE SET
                    chave = EXCLUDED.chave,
                    nome = EXCLUDED.nome,
                    icone_url = EXCLUDED.icone_url,
                    patch = EXCLUDED.patch,
                    atualizado_em = NOW()
                """,
                champions_rows,
            )
            await conn.executemany(
                """
                INSERT INTO campeao_tags (
                    campeao_id, engage, dive, poke, peel, split, pick, dmg, early, mid, late
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (campeao_id) DO UPDATE SET
                    engage = EXCLUDED.engage,
                    dive = EXCLUDED.dive,
                    poke = EXCLUDED.poke,
                    peel = EXCLUDED.peel,
                    split = EXCLUDED.split,
                    pick = EXCLUDED.pick,
                    dmg = EXCLUDED.dmg,
                    early = EXCLUDED.early,
                    mid = EXCLUDED.mid,
                    late = EXCLUDED.late
                """,
                tags_rows,
            )
    finally:
        await conn.close()

    return len(champions_rows), len(tags_rows), missing


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Popula as tabelas campeoes e campeao_tags a partir de data/champs.json e data/eixos.json."
    )
    parser.add_argument("--url", help="URL de conexao PostgreSQL (sobrepoe .env).")
    parser.add_argument("--test", action="store_true", help="Usa TEST_DATABASE_URL em vez de DATABASE_URL.")
    parser.add_argument("--champs", type=Path, default=DEFAULT_CHAMPS_PATH, help="Caminho para champs.json.")
    parser.add_argument("--eixos", type=Path, default=DEFAULT_EIXOS_PATH, help="Caminho para eixos.json.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    settings = get_settings()
    if args.url:
        db_url = args.url
    elif args.test:
        db_url = settings.test_database_url
    else:
        db_url = settings.database_url

    champs_count, tags_count, missing = asyncio.run(
        seed_champions(db_url, champs_path=args.champs, eixos_path=args.eixos)
    )
    print(f"[OK] {champs_count} campeoes sincronizados em `campeoes`.")
    print(f"[OK] {tags_count} registros sincronizados em `campeao_tags`.")
    if missing:
        print(
            "[AVISO] Presentes em eixos.json mas ausentes em champs.json (ignorados): "
            + ", ".join(missing)
        )


if __name__ == "__main__":
    main()
