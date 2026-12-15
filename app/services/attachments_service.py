"""Serviço compartilhado de validação, decodificação e resposta HTTP de anexos."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Mapping
from urllib.parse import quote

from fastapi import HTTPException, Response

MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB por arquivo

PROTOCOL_ATTACHMENT_TYPES: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}

CHAT_ATTACHMENT_TYPES: dict[str, str] = {
    **PROTOCOL_ATTACHMENT_TYPES,
    "text/plain": ".txt",
    "text/csv": ".csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}

INLINE_PREVIEW_TYPES = frozenset({
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
})

OOXML_TYPES = frozenset({
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
})


@dataclass(frozen=True)
class AttachmentProfile:
    allowed_types: Mapping[str, str]
    max_bytes: int
    invalid_type_message: str
    max_size_message: str
    invalid_magic_message: str


PROTOCOL_ATTACHMENT_PROFILE = AttachmentProfile(
    allowed_types=PROTOCOL_ATTACHMENT_TYPES,
    max_bytes=MAX_ATTACHMENT_BYTES,
    invalid_type_message="Tipo de arquivo não permitido. Envie apenas PDF ou imagens (PNG, JPG, WebP, GIF).",
    max_size_message="Cada anexo pode ter no máximo 5 MB.",
    invalid_magic_message="O conteúdo do arquivo não corresponde a um PDF ou imagem válida.",
)

CHAT_ATTACHMENT_PROFILE = AttachmentProfile(
    allowed_types=CHAT_ATTACHMENT_TYPES,
    max_bytes=MAX_ATTACHMENT_BYTES,
    invalid_type_message=(
        "Tipo de arquivo não permitido no chat. Envie PDF, imagens (PNG, JPG, WebP, GIF), "
        "TXT, CSV ou documentos Office (DOCX, XLSX, PPTX)."
    ),
    max_size_message="Cada arquivo pode ter no máximo 5 MB.",
    invalid_magic_message="O conteúdo do arquivo não corresponde ao formato informado.",
)


def sanitize_filename(raw_name: str, default_ext: str = "") -> str:
    """Normaliza o nome do arquivo removendo diretórios e caracteres de controle/perigosos."""
    name = Path((raw_name or "").replace("\\", "/")).name
    name = re.sub(r'[\x00-\x1f"\\/:*?<>|]+', "_", name).strip(". ")
    if not name:
        return f"anexo{default_ext}"
    return name[:200]


def validate_magic_bytes(content_type: str, data: bytes) -> bool:
    """Verifica a assinatura binária (magic bytes) ou UTF-8 válido para texto."""
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type in {"image/jpeg", "image/jpg"}:
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if content_type == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if content_type in OOXML_TYPES:
        return data.startswith(b"PK\x03\x04")
    if content_type in {"text/plain", "text/csv"}:
        if b"\x00" in data[:8192]:
            return False
        try:
            data[:65536].decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    return False


def decode_attachment(anexo, *, profile: AttachmentProfile) -> tuple[str, str, bytes]:
    """Decodifica anexo base64, valida tipo, tamanho e magic bytes conforme o perfil."""
    ctype = (anexo.content_type or "").split(";")[0].strip().lower()
    if ctype == "image/jpg":
        ctype = "image/jpeg"
    if ctype not in profile.allowed_types:
        raise HTTPException(400, profile.invalid_type_message)

    raw_b64 = anexo.conteudo_base64.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        data = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(400, "Conteúdo do anexo inválido (base64 corrompido).") from exc
    if not data:
        raise HTTPException(400, "O arquivo anexado está vazio.")
    if len(data) > profile.max_bytes:
        raise HTTPException(400, profile.max_size_message)
    if not validate_magic_bytes(ctype, data):
        raise HTTPException(400, profile.invalid_magic_message)

    filename = sanitize_filename(anexo.nome_arquivo, profile.allowed_types[ctype])
    return filename, ctype, data


def decode_protocol_attachment(anexo) -> tuple[str, str, bytes]:
    """Valida e decodifica um anexo de protocolo."""
    return decode_attachment(anexo, profile=PROTOCOL_ATTACHMENT_PROFILE)


def decode_chat_attachment(anexo) -> tuple[str, str, bytes]:
    """Valida e decodifica um anexo do chat interno."""
    return decode_attachment(anexo, profile=CHAT_ATTACHMENT_PROFILE)


def build_attachment_response(
    content: bytes,
    *,
    content_type: str,
    nome_arquivo: str,
    download: bool = False,
    inline_types: frozenset[str] | None = None,
) -> Response:
    """Constrói resposta HTTP segura (nosniff, CSP sandbox e Content-Disposition RFC 5987)."""
    can_inline = True if inline_types is None else (content_type in inline_types)
    disposition = "inline" if (not download and can_inline) else "attachment"
    safe_name = sanitize_filename(nome_arquivo, "")
    ascii_name = safe_name.encode("ascii", "ignore").decode("ascii").strip() or "anexo"
    return Response(
        content=content,
        media_type=content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": (
                f'{disposition}; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(safe_name, safe='')}"
            ),
            # Impede execução de scripts caso o arquivo seja aberto direto na origem da API.
            "Content-Security-Policy": "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; sandbox",
            "Cache-Control": "private, max-age=300",
        },
    )
