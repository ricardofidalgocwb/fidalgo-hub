#!/usr/bin/env python3
"""Upload resumable para o Google Drive — evidência fotográfica.

Proibido: MCP Drive create_file / base64 (gera stub de 3–9 KB).
Aceite: arquivo local e remoto com size > 100 000 bytes, size remoto
igual ao local e MD5 igual a md5Checksum. O JSON inclui sha256_local.

Auth (nunca no git): ver scripts/README.md
  GOOGLE_APPLICATION_CREDENTIALS          service account JSON
  GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS       OAuth client secret JSON
  GOOGLE_DRIVE_OAUTH_TOKEN                token gravado fora do repo (modo 0600)

SSOT: docs/drive-binary-upload.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
import sys
from pathlib import Path
from typing import Any

# 100 KB decimal — o mesmo limiar do SSOT e do teste.
MIN_EVIDENCE_BYTES = 100_000

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"

# Chunk resumable tem de ser múltiplo de 256 KiB.
RESUMABLE_CHUNK_BYTES = 256 * 1024

ON_DUPLICATE_CHOICES = ("fail", "skip", "replace")

# ID de pasta Drive: base64url, sem URL. Aceita o ID sintético dos testes.
_PARENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,256}$")
_PARENT_HINT = "Passe apenas o ID da pasta Drive, sem URL."


class DriveUploadError(Exception):
    """Falha local (portão) ou remota (metadado / API)."""


def validate_parent_id(parent: str) -> str:
    """Recusa vazio, espaços e URL. Devolve o ID se o formato básico for válido."""
    if parent is None or str(parent).strip() == "":
        raise DriveUploadError(
            "Recusado: --parent vazio ou só com espaços. " + _PARENT_HINT
        )
    raw = str(parent)
    if any(ch.isspace() for ch in raw):
        raise DriveUploadError(
            "Recusado: --parent contém espaços. " + _PARENT_HINT
        )
    lowered = raw.lower()
    if (
        "://" in raw
        or "/" in raw
        or "?" in raw
        or "#" in raw
        or lowered.startswith("http:")
        or lowered.startswith("https:")
        or "drive.google.com" in lowered
        or "docs.google.com" in lowered
    ):
        raise DriveUploadError(
            "Recusado: --parent é uma URL completa. " + _PARENT_HINT
        )
    if _PARENT_ID_RE.fullmatch(raw) is None:
        raise DriveUploadError(
            "Recusado: --parent não tem o formato de um ID de pasta Drive. "
            + _PARENT_HINT
        )
    return raw


def assert_local_size(path: Path, min_bytes: int = MIN_EVIDENCE_BYTES) -> int:
    """Recusa ficheiro inexistente ou com size ≤ min_bytes. Não chama Drive."""
    if not path.is_file():
        raise DriveUploadError(f"Recusado: ficheiro inexistente: {path}")
    size = path.stat().st_size
    if size <= min_bytes:
        raise DriveUploadError(
            f"Recusado: {path} tem {size} bytes (≤ {min_bytes}). "
            "MCP create_file/base64 gera stubs de 3–9 KB. "
            "Use original de câmara > 100 KB (docs/drive-binary-upload.md)."
        )
    return size


def digest_file(path: Path) -> tuple[str, str]:
    """MD5 (comparável a md5Checksum) e SHA-256 locais, em hex minúsculo."""
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            md5.update(chunk)
            sha256.update(chunk)
    return md5.hexdigest(), sha256.hexdigest()


def remote_size_ok(metadata: dict[str, Any], min_bytes: int = MIN_EVIDENCE_BYTES) -> int:
    """Lê metadata['size'] e exige > min_bytes. Sem rede."""
    raw = metadata.get("size")
    if raw is None or raw == "":
        raise DriveUploadError(
            "Falha: metadado Drive sem campo size. Não aceitar como evidência."
        )
    try:
        size = int(raw)
    except (TypeError, ValueError) as exc:
        raise DriveUploadError(f"Falha: size Drive inválido: {raw!r}") from exc
    if size <= min_bytes:
        raise DriveUploadError(
            f"Falha: Drive size={size} bytes (≤ {min_bytes}). "
            "Stub ou truncado — mover para lixeira e repetir Path A/B."
        )
    return size


def assert_remote_integrity(
    metadata: dict[str, Any],
    local_size: int,
    md5_local: str,
    min_bytes: int = MIN_EVIDENCE_BYTES,
) -> int:
    """Exige size > limiar, size == local e MD5 igual. Sem rede."""
    remote_size = remote_size_ok(metadata, min_bytes=min_bytes)
    if remote_size != local_size:
        raise DriveUploadError(
            f"Falha: size Drive={remote_size} difere do local={local_size}."
        )
    raw_md5 = metadata.get("md5Checksum")
    remote_md5 = "" if raw_md5 is None else str(raw_md5).strip()
    if not remote_md5:
        raise DriveUploadError(
            "Falha: metadado Drive sem md5Checksum. Não aceitar como evidência."
        )
    if remote_md5.lower() != md5_local.lower():
        raise DriveUploadError(
            f"Falha: MD5 Drive {remote_md5!r} difere do MD5 local {md5_local}."
        )
    return remote_size


def _require_on_duplicate(mode: str) -> str:
    if mode not in ON_DUPLICATE_CHOICES:
        raise DriveUploadError(
            f"Recusado: --on-duplicate inválido ({mode!r}). "
            "Use fail, skip ou replace."
        )
    return mode


def build_plan(
    parent: str,
    path: Path,
    name: str | None = None,
    *,
    min_bytes: int = MIN_EVIDENCE_BYTES,
    on_duplicate: str = "fail",
) -> dict[str, Any]:
    """Plano de dry-run. Avalia o portão local; não chama a API."""
    display_name = name or path.name
    plan: dict[str, Any] = {
        "dry_run": True,
        "written": False,
        "n8n": False,
        "parent": parent,
        "file": str(path),
        "name": display_name,
        "min_bytes": min_bytes,
        "upload_type": "resumable",
        "mcp_create_file": False,
        "on_duplicate": on_duplicate,
    }
    try:
        size = assert_local_size(path, min_bytes=min_bytes)
    except DriveUploadError as exc:
        plan["ok"] = False
        plan["would_upload"] = False
        plan["local_size"] = path.stat().st_size if path.is_file() else None
        plan["error"] = str(exc)
        return plan
    plan["ok"] = True
    plan["would_upload"] = True
    plan["local_size"] = size
    plan["message"] = (
        f"Plano: resumable upload de {display_name} ({size} bytes) → pasta {parent}. "
        "Sem MCP. Sem n8n."
    )
    return plan


def _google_modules() -> dict[str, Any]:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise DriveUploadError(
            "Path B exige libs Google (não estão no requirements.txt do painel): "
            "pip install google-api-python-client google-auth "
            "google-auth-oauthlib google-auth-httplib2. "
            "Sem auth no git. Ver scripts/README.md."
        ) from exc
    return {
        "Request": Request,
        "service_account": service_account,
        "Credentials": Credentials,
        "InstalledAppFlow": InstalledAppFlow,
        "build": build,
        "MediaFileUpload": MediaFileUpload,
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def assert_secret_outside_repo(path: Path) -> Path:
    """Recusa JSON de credencial/token dentro do clone — nunca no git."""
    resolved = path.expanduser().resolve()
    try:
        resolved.relative_to(_repo_root())
    except ValueError:
        return resolved
    raise DriveUploadError(
        f"Recusado: credencial/token dentro do clone ({resolved}). "
        "Use um caminho fora do repo (ex.: ~/.config/fidalgo-hub/). "
        "Não commitar secrets."
    )


def _persist_oauth_token(token_path: Path, creds: Any) -> None:
    """Grava o token fora do repo e deixa o arquivo em modo 0600."""
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")
    os.chmod(token_path, 0o600)


def load_credentials() -> Any:
    """Service account (GOOGLE_APPLICATION_CREDENTIALS) ou OAuth local."""
    g = _google_modules()
    sa_path = (os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    if sa_path:
        path = assert_secret_outside_repo(Path(sa_path))
        if not path.is_file():
            raise DriveUploadError(
                f"GOOGLE_APPLICATION_CREDENTIALS não é um ficheiro: {path}"
            )
        return g["service_account"].Credentials.from_service_account_file(
            str(path), scopes=[DRIVE_SCOPE]
        )

    client_path = (os.environ.get("GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS") or "").strip()
    token_path_raw = (os.environ.get("GOOGLE_DRIVE_OAUTH_TOKEN") or "").strip()
    if client_path:
        client = assert_secret_outside_repo(Path(client_path))
        if not client.is_file():
            raise DriveUploadError(
                f"GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS não é um ficheiro: {client}"
            )
        token_path = assert_secret_outside_repo(
            Path(token_path_raw)
            if token_path_raw
            else Path.home() / ".config" / "fidalgo-hub" / "drive_token.json"
        )
        creds = None
        if token_path.is_file():
            creds = g["Credentials"].from_authorized_user_file(
                str(token_path), [DRIVE_SCOPE]
            )
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(g["Request"]())
            _persist_oauth_token(token_path, creds)
        if not creds or not creds.valid:
            flow = g["InstalledAppFlow"].from_client_secrets_file(
                str(client), [DRIVE_SCOPE]
            )
            creds = flow.run_local_server(port=0)
            _persist_oauth_token(token_path, creds)
        return creds

    raise DriveUploadError(
        "Sem credencial Drive. Defina GOOGLE_APPLICATION_CREDENTIALS "
        "ou GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS (+ GOOGLE_DRIVE_OAUTH_TOKEN). "
        "Não commitar JSON. Path A = drop manual no browser. "
        "Ver scripts/README.md."
    )


def _drive_service(creds: Any) -> Any:
    g = _google_modules()
    return g["build"]("drive", "v3", credentials=creds, cache_discovery=False)


def _guess_mime(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def trash_file(service: Any, file_id: str) -> None:
    """Move para a lixeira. Nunca files().delete."""
    service.files().update(
        fileId=file_id,
        body={"trashed": True},
        supportsAllDrives=True,
    ).execute()


def _drive_q(value: str) -> str:
    """Escapa valor para a query do Drive (aspas simples)."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def find_existing_by_name(service: Any, parent: str, name: str) -> list[dict[str, Any]]:
    """Arquivos vivos (trashed=false) com o mesmo nome na pasta destino."""
    query = (
        f"name = '{_drive_q(name)}' and "
        f"'{_drive_q(parent)}' in parents and "
        f"trashed = false"
    )
    found: list[dict[str, Any]] = []
    page_token: str | None = None
    seen_tokens: set[str] = set()
    while True:
        kwargs: dict[str, Any] = {
            "q": query,
            "spaces": "drive",
            "fields": "nextPageToken,files(id,name,trashed)",
            "pageSize": 100,
            "supportsAllDrives": True,
            "includeItemsFromAllDrives": True,
        }
        if page_token:
            kwargs["pageToken"] = page_token
        response = service.files().list(**kwargs).execute()
        if not isinstance(response, dict):
            break
        for item in response.get("files") or []:
            if isinstance(item, dict) and item.get("id") and not item.get("trashed"):
                found.append(item)
        next_token = response.get("nextPageToken")
        if not next_token or str(next_token) in seen_tokens:
            break
        seen_tokens.add(str(next_token))
        page_token = str(next_token)
    return found


def _duplicate_ids(found: Any, name: str) -> list[str]:
    if not found:
        return []
    items = found.get("files", []) if isinstance(found, dict) else found
    ids: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("trashed"):
            continue
        item_name = item.get("name")
        if item_name is not None and item_name != name:
            continue
        file_id = item.get("id")
        if file_id:
            ids.append(str(file_id))
    return ids


def fetch_metadata(service: Any, file_id: str) -> dict[str, Any]:
    return (
        service.files()
        .get(
            fileId=file_id,
            fields="id,name,size,mimeType,md5Checksum,parents",
            supportsAllDrives=True,
        )
        .execute()
    )


def resumable_upload(
    service: Any,
    parent: str,
    path: Path,
    name: str,
) -> dict[str, Any]:
    """MediaFileUpload resumable — não é multipart/base64 de uma vez."""
    g = _google_modules()
    media = g["MediaFileUpload"](
        str(path),
        mimetype=_guess_mime(path),
        resumable=True,
        chunksize=RESUMABLE_CHUNK_BYTES,
    )
    if not getattr(media, "resumable", False):
        raise DriveUploadError("MediaFileUpload não está em modo resumable.")
    request = service.files().create(
        body={"name": name, "parents": [parent]},
        media_body=media,
        fields="id,name,size,mimeType,md5Checksum,parents",
        supportsAllDrives=True,
    )
    response: dict[str, Any] | None = None
    while response is None:
        _status, response = request.next_chunk()
    if not response or not response.get("id"):
        raise DriveUploadError("Upload resumable sem id de ficheiro.")
    return response


def upload_and_verify(
    parent: str,
    path: Path,
    name: str | None = None,
    *,
    min_bytes: int = MIN_EVIDENCE_BYTES,
    service: Any | None = None,
    uploader: Any | None = None,
    metadata_fetcher: Any | None = None,
    trasher: Any | None = None,
    on_duplicate: str = "fail",
    duplicate_finder: Any | None = None,
) -> dict[str, Any]:
    """Portão local → duplicata → upload resumable → size/MD5 → lixeira se falhar.

    Hooks (`uploader` / `metadata_fetcher` / `trasher` / `duplicate_finder`)
    existem para teste sem libs Google e sem API live. Sem `duplicate_finder`,
    a consulta real só roda no caminho de produção (sem `uploader` injetado).
    """
    parent = validate_parent_id(parent)
    mode = _require_on_duplicate(on_duplicate)
    local_size = assert_local_size(path, min_bytes=min_bytes)
    md5_local, sha256_local = digest_file(path)
    display_name = name or path.name
    svc = service
    if svc is None and uploader is None:
        svc = _drive_service(load_credentials())

    finder = duplicate_finder
    if finder is None and uploader is None:
        finder = find_existing_by_name
    existing_ids: list[str] = []
    if finder is not None:
        existing_ids = _duplicate_ids(finder(svc, parent, display_name), display_name)

    do_trash = trasher or trash_file
    trashed_existing_ids: list[str] = []
    if existing_ids and mode == "fail":
        joined = ", ".join(existing_ids)
        raise DriveUploadError(
            f"Recusado: já existe '{display_name}' na pasta {parent} (id={joined}). "
            "Upload não iniciado. Use --on-duplicate skip ou replace."
        )
    if existing_ids and mode == "skip":
        listed = ", ".join(existing_ids)
        return {
            "ok": True,
            "dry_run": False,
            "written": False,
            "skipped": True,
            "n8n": False,
            "id": existing_ids[0],
            "existing_id": existing_ids[0],
            "existing_ids": existing_ids,
            "name": display_name,
            "parent": parent,
            "local_size": local_size,
            "sha256_local": sha256_local,
            "upload_type": "resumable",
            "on_duplicate": "skip",
            "message": (
                f"Já existe '{display_name}' na pasta (id={listed}). "
                "Upload não realizado."
            ),
        }
    if existing_ids and mode == "replace":
        for existing_id in existing_ids:
            do_trash(svc, existing_id)
            trashed_existing_ids.append(existing_id)

    file_id: str | None = None
    try:
        created = (uploader or resumable_upload)(svc, parent, path, display_name)
        new_id = created.get("id") if isinstance(created, dict) else None
        if not new_id:
            raise DriveUploadError("Upload resumable sem id de ficheiro.")
        file_id = str(new_id)
        meta = (metadata_fetcher or fetch_metadata)(svc, file_id)
        remote_size = assert_remote_integrity(
            meta, local_size, md5_local, min_bytes=min_bytes
        )
    except Exception as exc:
        # Qualquer falha depois do id remoto: tenta a lixeira e preserva a causa.
        if file_id:
            try:
                do_trash(svc, file_id)
            except Exception as trash_exc:
                raise DriveUploadError(
                    f"Falha após upload (id={file_id}); "
                    f"a lixeira também falhou: {trash_exc}"
                ) from exc
        raise

    result: dict[str, Any] = {
        "ok": True,
        "dry_run": False,
        "written": True,
        "n8n": False,
        "id": file_id,
        "name": meta.get("name") or display_name,
        "parent": parent,
        "local_size": local_size,
        "size": remote_size,
        "sha256_local": sha256_local,
        "mimeType": meta.get("mimeType"),
        "md5Checksum": meta.get("md5Checksum"),
        "upload_type": "resumable",
        "on_duplicate": mode,
    }
    if trashed_existing_ids:
        result["trashed_existing_ids"] = list(trashed_existing_ids)
        result["trashed_existing_id"] = trashed_existing_ids[0]
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Upload resumable Drive com portão > 100 KB, size exato e MD5. "
            "Proibido MCP create_file. Sem n8n."
        )
    )
    parser.add_argument(
        "--parent",
        required=True,
        help=(
            "ID da pasta de destino no Drive. Obrigatório, sem valor padrão. "
            "Passe somente o ID, sem URL e sem espaços."
        ),
    )
    parser.add_argument("--file", required=True, help="Caminho local do ficheiro")
    parser.add_argument(
        "--name",
        default=None,
        help="Nome no Drive (padrão: basename de --file)",
    )
    parser.add_argument(
        "--on-duplicate",
        choices=ON_DUPLICATE_CHOICES,
        default="fail",
        help=(
            "Se já existir arquivo com o mesmo nome na pasta (trashed=false): "
            "fail (padrão; não envia), skip (não envia e reporta o id) ou "
            "replace (move o existente para a lixeira e envia o novo)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Só imprime o plano. Não chama Drive.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    path = Path(args.file).expanduser()
    try:
        parent = validate_parent_id(args.parent)
    except DriveUploadError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.dry_run:
        plan = build_plan(
            parent, path, args.name, on_duplicate=args.on_duplicate
        )
        print("=== Drive upload — dry-run (sem API, sem n8n, sem MCP) ===")
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return 0 if plan.get("ok") else 2
    try:
        result = upload_and_verify(
            parent,
            path,
            args.name,
            on_duplicate=args.on_duplicate,
        )
    except DriveUploadError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
