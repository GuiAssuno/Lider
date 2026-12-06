"""Validação real e recodificação do logo do time (Etapa 4).

Regra de ouro: não confiar em nada que veio do cliente. Extensão e Content-Type
são ignorados; o formato é o que o Pillow detecta no conteúdo.
"""

from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import AppError

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
MIN_SIDE_PX = 64
MAX_SIDE_PX = 4000
MAX_PIXELS = MAX_SIDE_PX * MAX_SIDE_PX

# Proteção global contra "imagens bomba": acima disso o Pillow recusa a decodificação.
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def process_logo(data: bytes, *, size_px: int = 512) -> bytes:
    """Valida e devolve o logo recodificado em PNG quadrado `size_px` x `size_px`.

    - Aceita só PNG, JPEG e WebP (recusa SVG, GIF e qualquer outra coisa).
    - Recusa dimensões absurdas (bomba de descompressão) ou pequenas demais.
    - Aplica a rotação EXIF, pega só o 1º quadro de animações e descarta metadados.
    - Preenche (sem cortar) em fundo transparente, preservando o escudo inteiro.
    - Saída em PNG otimizado: compatível nativamente com Qt 6 sem plugins extras.
    """
    if not data:
        raise AppError(400, "Arquivo vazio.")

    # 1) Identifica o formato e confere a integridade (verify consome a imagem).
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = (probe.format or "").upper()
            width, height = probe.size
            if fmt not in ALLOWED_FORMATS:
                raise AppError(400, "Formato não suportado. Use PNG, JPG ou WebP.")
            if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE_PX:
                raise AppError(400, f"Imagem grande demais. Use no máximo {MAX_SIDE_PX} × {MAX_SIDE_PX} px.")
            if min(width, height) < MIN_SIDE_PX:
                raise AppError(400, f"Imagem pequena demais. Use pelo menos {MIN_SIDE_PX} × {MIN_SIDE_PX} px.")
            probe.verify()
    except AppError:
        raise
    except Image.DecompressionBombError as exc:
        raise AppError(400, f"Imagem grande demais. Use no máximo {MAX_SIDE_PX} × {MAX_SIDE_PX} px.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise AppError(400, "Arquivo não é uma imagem válida.") from exc

    # 2) Reabre para processar (necessário após verify()).
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.seek(0)  # animações: só o primeiro quadro
            img = ImageOps.exif_transpose(img)  # foto de celular "deitada"
            img = img.convert("RGBA")  # descarta paleta/EXIF/ICC e normaliza transparência
            canvas = ImageOps.pad(
                img,
                (size_px, size_px),
                method=Image.Resampling.LANCZOS,
                color=(0, 0, 0, 0),
                centering=(0.5, 0.5),
            )
            out = io.BytesIO()
            canvas.save(out, format="PNG", optimize=True, compress_level=6)
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise AppError(400, "Não foi possível processar a imagem.") from exc
