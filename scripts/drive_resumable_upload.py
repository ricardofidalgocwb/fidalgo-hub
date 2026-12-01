#!/usr/bin/env python3
"""Upload resumable para o Google Drive — evidência fotográfica.

Proibido: MCP Drive create_file / base64 (gera stub de 3–9 KB).
Aceite: arquivo regular local (não symlink, não diretório) e remoto com
size > 100 000 bytes, size remoto igual ao local e MD5 igual a
md5Checksum. O JSON inclui sha256_local, duration_ms e throughput_bps.

Auth (nunca no git): ver scripts/README.md
  GOOGLE_APPLICATION_CREDENTIALS          service account JSON
  GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS       OAuth client secret JSON
  GOOGLE_DRIVE_OAUTH_TOKEN                token atômico fora do repo (modo 0600)

SSOT: docs/drive-binary-upload.md
"""

from __future__ import annotations

import argparse
import contextvars
import hashlib
import json
import mimetypes
import os
import re
import secrets
import stat
import sys
import time
from pathlib import Path
from typing import Any, Callable

# 100 KB decimal — o mesmo limiar do SSOT e do teste.
MIN_EVIDENCE_BYTES = 100_000

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"

# Chunk resumable tem de ser múltiplo de 256 KiB.
RESUMABLE_CHUNK_BYTES = 256 * 1024

ON_DUPLICATE_CHOICES = ("fail", "skip", "replace")

# ID de pasta Drive: base64url, sem URL. Aceita o ID sintético dos testes.
_PARENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,256}$")
_PARENT_HINT = "Passe apenas o ID da pasta Drive, sem URL."

# Retry só em chamada idempotente ou no mesmo upload resumable.
# Não repetir files().create: a primeira tentativa pode ter gravado.
RETRY_ATTEMPTS = 3
RETRY_BASE_SECONDS = 0.25
RETRY_MAX_SECONDS = 2.0
RETRY_CHUNK_NUM_RETRIES = 3
TRANSIENT_HTTP_STATUS = frozenset({429, 500, 502, 503, 504})
MAX_LIST_PAGES = 20

_SECRET_VALUE = re.compile(
    r"(?:ya29\.[0-9A-Za-z_\-]+"
    r"|1//[0-9A-Za-z_\-]+"
    r"|Bearer\s+\S+"
    r"|(?:access_token|refresh_token|client_secret|id_token)=[^&\s]+)",
    re.IGNORECASE,
)
_SENSITIVE_KEY = re.compile(
    r"token|secret|authorization|password|credential|cookie",
    re.IGNORECASE,
)

_retry_count: contextvars.ContextVar[int] = contextvars.ContextVar(
    "drive_upload_retry_count",
    default=0,
)


class DriveUploadError(Exception):
    """Falha local (portão) ou remota (metadado / API)."""


def _sleep(seconds: float) -> None:
    """Ponto único de espera. Testes trocam isto e não dormem de verdade."""
    time.sleep(seconds)


def _scrub(value: Any) -> Any:
    """Tira tokens de um valor antes de ir para stderr."""
    if isinstance(value, str):
        return _SECRET_VALUE.sub("[redigido]", value)
    if isinstance(value, dict):
        cleaned: dict[Any, Any] = {}
        for key, item in value.items():
            if _SENSITIVE_KEY.search(str(key)):
                cleaned[key] = "[redigido]"
            else:
                cleaned[key] = _scrub(item)
        return cleaned
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


def log_event(event: str, **fields: Any) -> None:
    """Uma linha JSON em stderr. Nunca inclui corpo de token nem segredo."""
    payload: dict[str, Any] = {"event": event}
    for key, value in fields.items():
        if _SENSITIVE_KEY.search(str(key)):
            payload[key] = "[redigido]"
        else:
            payload[key] = _scrub(value)
    try:
        print(json.dumps(payload, ensure_ascii=False, default=str), file=sys.stderr)
    except Exception:
        return


def _http_status(exc: BaseException) -> int | None:
    resp = getattr(exc, "resp", None)
    status = getattr(resp, "status", None)
    if status is None and isinstance(resp, dict):
        status = resp.get("status")
    if status is None:
        status = getattr(exc, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _retry_after_seconds(exc: BaseException) -> float | None:
    raw = getattr(exc, "retry_after", None)
    if raw is None:
        resp = getattr(exc, "resp", None)
        headers = None
        if isinstance(resp, dict):
            raw = resp.get("retry-after")
        else:
            headers = getattr(resp, "headers", None) if resp is not None else None
        if raw is None and isinstance(headers, dict):
            raw = headers.get("Retry-After") or headers.get("retry-after")
    try:
        if raw is None or raw == "":
            return None
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return min(value, RETRY_MAX_SECONDS)


def _is_transient(exc: BaseException) -> bool:
    """429/5xx e queda de rede. 401/403/404 e erro local não repetem."""
    if isinstance(exc, DriveUploadError):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    status = _http_status(exc)
    return status in TRANSIENT_HTTP_STATUS


def _backoff_seconds(attempt: int, exc: BaseException) -> float:
    hinted = _retry_after_seconds(exc)
    if hinted is not None:
        return hinted
    delay = RETRY_BASE_SECONDS * (2 ** (attempt - 1))
    return min(RETRY_MAX_SECONDS, delay)


def call_with_retry(fn: Callable[[], Any], *, op: str) -> Any:
    """Até RETRY_ATTEMPTS no total. Não cria arquivo: só envolve a chamada dada."""
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt >= RETRY_ATTEMPTS or not _is_transient(exc):
                raise
            delay = _backoff_seconds(attempt, exc)
            _retry_count.set(_retry_count.get() + 1)
            log_event(
                "retry",
                op=op,
                attempt=attempt,
                max_attempts=RETRY_ATTEMPTS,
                sleep_ms=int(delay * 1000),
                status=_http_status(exc),
                error_type=type(exc).__name__,
            )
            _sleep(delay)
    raise AssertionError("retry esgotado sem exceção")  # pragma: no cover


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


def validate_drive_name(name: str) -> str:
    """Recusa nome vazio ou com caractere de controle (quebra a query e o log)."""
    if name is None or str(name).strip() == "":
        raise DriveUploadError(
            "Recusado: nome vazio no Drive. Informe --name ou use um arquivo com nome."
        )
    raw = str(name)
    if raw != raw.strip():
        raise DriveUploadError(
            "Recusado: o nome no Drive não pode começar ou terminar com espaço."
        )
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise DriveUploadError(
            "Recusado: o nome no Drive contém caractere de controle. "
            "Use um nome simples, sem quebra de linha."
        )
    if raw in {".", ".."}:
        raise DriveUploadError("Recusado: nome de arquivo inválido.")
    return raw


def _open_regular(path: Path) -> tuple[int, int]:
    """Abre um arquivo regular sem seguir symlink. O fd fica com o chamador.

    O tipo é lido com lstat antes do open para não bloquear em FIFO.
    """
    if path.is_symlink():
        raise DriveUploadError(
            f"Recusado: {path} é um symlink. Passe o arquivo regular, sem link."
        )
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise DriveUploadError(f"Recusado: ficheiro inexistente: {path}") from exc
    except OSError as exc:
        raise DriveUploadError(
            f"Recusado: não foi possível ler {path} ({exc.strerror or exc})."
        ) from exc
    if stat.S_ISDIR(info.st_mode):
        raise DriveUploadError(
            f"Recusado: {path} é um diretório, não um arquivo de evidência."
        )
    if not stat.S_ISREG(info.st_mode):
        raise DriveUploadError(f"Recusado: {path} não é um arquivo regular.")
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags)
    except FileNotFoundError as exc:
        raise DriveUploadError(f"Recusado: ficheiro inexistente: {path}") from exc
    except OSError as exc:
        raise DriveUploadError(
            f"Recusado: não foi possível abrir {path} como arquivo regular "
            f"({exc.strerror or exc})."
        ) from exc
    try:
        info = os.fstat(fd)
    except Exception:
        os.close(fd)
        raise
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise DriveUploadError(f"Recusado: {path} não é um arquivo regular.")
    return fd, info.st_size


def _reject_small(path: Path, size: int, min_bytes: int) -> None:
    if size == 0:
        raise DriveUploadError(
            f"Recusado: {path} está vazio (0 bytes). "
            "MCP create_file/base64 gera stubs de 3–9 KB. "
            "Use original de câmara > 100 KB (docs/drive-binary-upload.md)."
        )
    if size <= min_bytes:
        raise DriveUploadError(
            f"Recusado: {path} tem {size} bytes (≤ {min_bytes}). "
            "MCP create_file/base64 gera stubs de 3–9 KB. "
            "Use original de câmara > 100 KB (docs/drive-binary-upload.md)."
        )


def _hash_fd(fd: int) -> tuple[str, str]:
    md5 = hashlib.md5()
    sha256 = hashlib.sha256()
    while True:
        chunk = os.read(fd, 1024 * 1024)
        if not chunk:
            break
        md5.update(chunk)
        sha256.update(chunk)
    return md5.hexdigest(), sha256.hexdigest()


def assert_local_size(path: Path, min_bytes: int = MIN_EVIDENCE_BYTES) -> int:
    """Recusa symlink, diretório, inexistente ou size ≤ min_bytes. Sem rede."""
    fd, size = _open_regular(path)
    os.close(fd)
    _reject_small(path, size, min_bytes)
    return size


def digest_file(path: Path) -> tuple[str, str]:
    """MD5 (comparável a md5Checksum) e SHA-256 locais, em hex minúsculo."""
    fd, _size = _open_regular(path)
    try:
        return _hash_fd(fd)
    finally:
        os.close(fd)


def read_local_evidence(
    path: Path,
    min_bytes: int = MIN_EVIDENCE_BYTES,
) -> tuple[int, str, str]:
    """Size e hashes do mesmo fd. Não segue symlink."""
    fd, size = _open_regular(path)
    try:
        _reject_small(path, size, min_bytes)
        md5_local, sha256_local = _hash_fd(fd)
    finally:
        os.close(fd)
    return size, md5_local, sha256_local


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


def _metrics(started: float, local_size: int, *, written: bool) -> dict[str, Any]:
    elapsed_ms = max(int((time.perf_counter() - started) * 1000), 0)
    throughput = None
    if written and elapsed_ms > 0:
        throughput = int(local_size * 1000 / elapsed_ms)
    return {
        "duration_ms": elapsed_ms,
        "throughput_bps": throughput,
        "retry_count": _retry_count.get(),
    }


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


def _write_all(fd: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("gravação do token não avançou")
        view = view[written:]


def _fsync_dir(directory: Path) -> None:
    """Melhor esforço: o rename já aconteceu. Falha aqui não apaga o token."""
    try:
        dir_fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        try:
            os.fsync(dir_fd)
        except OSError:
            return
    finally:
        os.close(dir_fd)


def _persist_oauth_token(token_path: Path, creds: Any) -> None:
    """Grava o token num temporário 0600 e troca no lugar. Não trunca o anterior."""
    token_path.parent.mkdir(parents=True, exist_ok=True)
    payload = creds.to_json().encode("utf-8")
    tmp_path = token_path.parent / (
        f".{token_path.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    )
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        _write_all(fd, payload)
        os.fsync(fd)
    except Exception:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    os.close(fd)
    try:
        os.replace(tmp_path, token_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    os.chmod(token_path, 0o600)
    _fsync_dir(token_path.parent)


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
    """Move para a lixeira. Nunca files().delete. O update é idempotente."""
    request = service.files().update(
        fileId=file_id,
        body={"trashed": True},
        supportsAllDrives=True,
    )
    call_with_retry(request.execute, op="files.update")
    log_event("trash", file_id=file_id)


def _drive_q(value: str) -> str:
    """Escapa \\ e ' para a query do Drive. Recusa caractere de controle."""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise DriveUploadError(
            "Recusado: nome ou ID com caractere de controle não entra na query do Drive."
        )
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
    pages = 0
    while True:
        pages += 1
        if pages > MAX_LIST_PAGES:
            raise DriveUploadError(
                f"Falha: a listagem de duplicatas passou de {MAX_LIST_PAGES} páginas. "
                "Interrompido para não varrer a pasta sem limite."
            )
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
        request = service.files().list(**kwargs)
        response = call_with_retry(request.execute, op="files.list")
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
    request = service.files().get(
        fileId=file_id,
        fields="id,name,size,mimeType,md5Checksum,parents",
        supportsAllDrives=True,
    )
    meta = call_with_retry(request.execute, op="files.get")
    if not isinstance(meta, dict):
        raise DriveUploadError("Falha: metadado Drive inválido.")
    return meta


def resumable_upload(
    service: Any,
    parent: str,
    path: Path,
    name: str,
) -> dict[str, Any]:
    """Uma sessão resumable. O retry de chunk não chama files().create de novo."""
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
        _status, response = request.next_chunk(num_retries=RETRY_CHUNK_NUM_RETRIES)
    if not response or not response.get("id"):
        raise DriveUploadError("Upload resumable sem id de ficheiro.")
    return response


def _upload_and_verify_body(
    parent: str,
    path: Path,
    name: str | None,
    *,
    min_bytes: int,
    service: Any | None,
    uploader: Any | None,
    metadata_fetcher: Any | None,
    trasher: Any | None,
    on_duplicate: str,
    duplicate_finder: Any | None,
) -> dict[str, Any]:
    started = time.perf_counter()
    parent = validate_parent_id(parent)
    mode = _require_on_duplicate(on_duplicate)
    local_size, md5_local, sha256_local = read_local_evidence(path, min_bytes=min_bytes)
    display_name = validate_drive_name(name or path.name)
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
        result = {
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
        result.update(_metrics(started, local_size, written=False))
        log_event(
            "duplicate_skip",
            existing_id=existing_ids[0],
            count=len(existing_ids),
            duration_ms=result["duration_ms"],
        )
        return result
    if existing_ids and mode == "replace":
        try:
            for existing_id in existing_ids:
                do_trash(svc, existing_id)
                trashed_existing_ids.append(existing_id)
        except Exception as exc:
            done = ", ".join(trashed_existing_ids) or "(nenhum)"
            raise DriveUploadError(
                "Falha ao mover duplicata para a lixeira. "
                f"Já na lixeira: {done}. Upload não iniciado."
            ) from exc

    file_id: str | None = None
    recheck_failed = False
    concurrent_ids: list[str] = []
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
        if finder is not None:
            try:
                after_ids = _duplicate_ids(
                    finder(svc, parent, display_name),
                    display_name,
                )
            except Exception as exc:
                recheck_failed = True
                log_event(
                    "duplicate_recheck_failed",
                    error_type=type(exc).__name__,
                    file_id=file_id,
                )
            else:
                known = set(existing_ids)
                known.add(file_id)
                concurrent_ids = [item for item in after_ids if item not in known]
                if concurrent_ids and mode == "fail":
                    joined = ", ".join(concurrent_ids)
                    raise DriveUploadError(
                        f"Recusado: outro arquivo '{display_name}' apareceu durante "
                        f"o upload (id={joined}). O envio novo id={file_id} vai "
                        "para a lixeira."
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
    result.update(_metrics(started, local_size, written=True))
    if trashed_existing_ids:
        result["trashed_existing_ids"] = list(trashed_existing_ids)
        result["trashed_existing_id"] = trashed_existing_ids[0]
    if concurrent_ids:
        result["concurrent_ids"] = concurrent_ids
    if recheck_failed:
        result["duplicate_recheck"] = "failed"
    log_event(
        "upload_ok",
        file_id=file_id,
        bytes=local_size,
        duration_ms=result["duration_ms"],
        retry_count=result["retry_count"],
    )
    return result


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
    O retry de list/get/update não passa por esses hooks.
    """
    _retry_count.set(0)
    try:
        return _upload_and_verify_body(
            parent,
            path,
            name,
            min_bytes=min_bytes,
            service=service,
            uploader=uploader,
            metadata_fetcher=metadata_fetcher,
            trasher=trasher,
            on_duplicate=on_duplicate,
            duplicate_finder=duplicate_finder,
        )
    except Exception as exc:
        log_event(
            "upload_fail",
            error_type=type(exc).__name__,
            message=_scrub(str(exc))[:500],
        )
        raise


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
