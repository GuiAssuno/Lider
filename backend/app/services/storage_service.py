"""Armazenamento de arquivos (logos) atrás de uma interface única.

Hoje: pasta local servida pela API em /media (desenvolvimento).
Depois: trocar por S3/R2 + CDN implementando os mesmos métodos, sem mexer nas rotas.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import uuid

# Só aceitamos chaves geradas por nós (.png novas e .webp legadas para limpeza).
_KEY_PATTERN = re.compile(r"^logos/[0-9a-f]{32}\.(?:png|webp)$")


class LocalLogoStorage:
    def __init__(self, root_dir: str | Path, public_base_url: str) -> None:
        self.root = Path(root_dir).resolve()
        self.public_base_url = public_base_url.rstrip("/")
        (self.root / "logos").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_valid_key(key: str) -> bool:
        return bool(_KEY_PATTERN.match(key or ""))

    def save(self, data: bytes) -> str:
        """Grava com nome aleatório e devolve a chave relativa (ex.: logos/<hex>.png)."""
        key = f"logos/{uuid.uuid4().hex}.png"
        final_path = self.root / key
        tmp_path = final_path.with_suffix(".tmp")
        tmp_path.write_bytes(data)
        os.replace(tmp_path, final_path)  # atômico: nunca expõe arquivo pela metade
        return key

    def delete(self, key: str | None) -> None:
        if not key or not self.is_valid_key(key):
            return
        try:
            (self.root / key).unlink(missing_ok=True)
        except OSError:
            # Falha ao apagar não deve quebrar a requisição; vira arquivo órfão
            # para uma rotina de limpeza futura.
            pass

    def public_url(self, key: str | None) -> str:
        if not key:
            return ""
        if key.startswith(("http://", "https://")):
            return key  # valor legado já absoluto
        return f"{self.public_base_url}/{key}"
