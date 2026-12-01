"""Portão, integridade e duplicata do upload Drive — sem API live, sem n8n."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

import pytest

from scripts.drive_resumable_upload import (
    MAX_LIST_PAGES,
    MIN_EVIDENCE_BYTES,
    RETRY_ATTEMPTS,
    RETRY_BASE_SECONDS,
    RETRY_CHUNK_NUM_RETRIES,
    RETRY_MAX_SECONDS,
    DriveUploadError,
    _drive_q,
    _persist_oauth_token,
    assert_local_size,
    assert_secret_outside_repo,
    build_plan,
    call_with_retry,
    fetch_metadata,
    find_existing_by_name,
    load_credentials,
    log_event,
    main,
    parse_args,
    remote_size_ok,
    resumable_upload,
    trash_file,
    upload_and_verify,
)

ROOT = Path(__file__).resolve().parents[1]
PARENT = "parent-id-teste"
REAL_OS34_ANTES = "1pYlbPeFcp2RyB1ZqEn9RNFBZ8Y7YccE-"


def _write_photo(tmp_path: Path, extra: int = 1, name: str = "antes.jpg") -> Path:
    photo = tmp_path / name
    photo.write_bytes(b"P" * (MIN_EVIDENCE_BYTES + extra))
    return photo


def _hex(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    return hashlib.md5(data).hexdigest(), hashlib.sha256(data).hexdigest()


def _meta(file_id: str, size: int, md5: str | None, *, name: str = "antes.jpg") -> dict:
    payload: dict = {
        "id": file_id,
        "name": name,
        "size": str(size),
        "mimeType": "image/jpeg",
    }
    if md5 is not None:
        payload["md5Checksum"] = md5
    return payload


def test_limiar_e_100kb_decimal():
    assert MIN_EVIDENCE_BYTES == 100_000


def test_recusa_ficheiro_menor_ou_igual_a_100kb(tmp_path: Path):
    stub = tmp_path / "mcp_stub.jpg"
    stub.write_bytes(b"\xff\xd8" + b"x" * 8_000)  # ~8 KB — típico do MCP
    with pytest.raises(DriveUploadError, match="Recusado"):
        assert_local_size(stub)
    exact = tmp_path / "exact.bin"
    exact.write_bytes(b"a" * MIN_EVIDENCE_BYTES)
    with pytest.raises(DriveUploadError, match="Recusado"):
        assert_local_size(exact)


def test_aceita_ficheiro_acima_de_100kb(tmp_path: Path):
    ok = tmp_path / "antes.jpg"
    ok.write_bytes(b"a" * (MIN_EVIDENCE_BYTES + 1))
    assert assert_local_size(ok) == MIN_EVIDENCE_BYTES + 1


def test_recusa_ficheiro_inexistente(tmp_path: Path):
    missing = tmp_path / "nao_existe.jpg"
    with pytest.raises(DriveUploadError, match="inexistente"):
        assert_local_size(missing)


def test_cli_dry_run_recusa_stub_sem_chamar_drive(tmp_path: Path, capsys):
    stub = tmp_path / "stub.jpg"
    stub.write_bytes(b"stub" * 200)
    rc = main(
        [
            "--parent",
            PARENT,
            "--file",
            str(stub),
            "--dry-run",
        ]
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "dry_run" in out
    assert "would_upload" in out
    assert "false" in out.lower()
    assert "n8n" in out
    assert PARENT in out
    assert REAL_OS34_ANTES not in out


def test_cli_dry_run_plano_ok_sem_upload(tmp_path: Path, capsys):
    photo = tmp_path / "antes.jpg"
    photo.write_bytes(b"P" * (MIN_EVIDENCE_BYTES + 50))
    rc = main(
        [
            "--parent",
            PARENT,
            "--file",
            str(photo),
            "--name",
            "OS-34_Antes_caixa_fusiveis.jpg",
            "--dry-run",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "OS-34_Antes_caixa_fusiveis.jpg" in out
    assert "resumable" in out
    assert '"written": false' in out
    assert PARENT in out
    assert REAL_OS34_ANTES not in out
    plan = build_plan("parent-id", photo, "foto.jpg")
    assert plan["would_upload"] is True
    assert plan["local_size"] == MIN_EVIDENCE_BYTES + 50
    assert plan["on_duplicate"] == "fail"


def test_recusa_credencial_dentro_do_clone():
    inside = Path(__file__).resolve().parents[1] / "would-be-secret.json"
    with pytest.raises(DriveUploadError, match="dentro do clone"):
        assert_secret_outside_repo(inside)


def test_remote_size_recusa_stub_sem_api():
    with pytest.raises(DriveUploadError, match="size"):
        remote_size_ok({"id": "abc", "size": "4096"})
    with pytest.raises(DriveUploadError, match="sem campo size"):
        remote_size_ok({"id": "abc"})
    assert remote_size_ok({"size": "100001"}) == 100_001


def test_upload_and_verify_lixeira_se_remoto_for_stub(tmp_path: Path):
    """Portão remoto sem libs Google e sem HTTP."""
    photo = tmp_path / "antes.jpg"
    photo.write_bytes(b"P" * (MIN_EVIDENCE_BYTES + 1))
    trashed: list[str] = []

    def fake_upload(_svc, _parent, _path, _name):
        return {"id": "file-stub", "name": "x.jpg"}

    def fake_meta(_svc, file_id):
        return {"id": file_id, "name": "x.jpg", "size": "8192"}

    def fake_trash(_svc, file_id):
        trashed.append(file_id)

    with pytest.raises(DriveUploadError, match="lixeira"):
        upload_and_verify(
            "parent-id",
            photo,
            uploader=fake_upload,
            metadata_fetcher=fake_meta,
            trasher=fake_trash,
        )
    assert trashed == ["file-stub"]


def test_fonte_nao_expoe_id_os34_nem_files_delete():
    source = (ROOT / "scripts" / "drive_resumable_upload.py").read_text(encoding="utf-8")
    assert "OS34_ANTES_FOLDER_ID" not in source
    assert REAL_OS34_ANTES not in source
    assert ".delete(" not in source


def test_help_nao_expoe_id_os34(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert REAL_OS34_ANTES not in out
    assert "OS34_ANTES_FOLDER_ID" not in out
    assert "--parent" in out
    assert "--on-duplicate" in out
    assert "fail" in out
    assert "skip" in out
    assert "replace" in out


def test_on_duplicate_padrao_e_fail():
    args = parse_args(["--parent", PARENT, "--file", "foto.jpg"])
    assert args.on_duplicate == "fail"
    assert args.parent == PARENT


@pytest.mark.parametrize("parent", ["", "   ", "\t", "parent id"])
def test_cli_parent_vazio_ou_com_espacos(parent, capsys):
    rc = main(["--parent", parent, "--file", "foto.jpg", "--dry-run"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "apenas o ID da pasta Drive" in err
    assert REAL_OS34_ANTES not in err


def test_cli_parent_url(capsys):
    rc = main(
        [
            "--parent",
            "https://drive.google.com/drive/folders/parent-id-teste",
            "--file",
            "foto.jpg",
            "--dry-run",
        ]
    )
    assert rc == 2
    err = capsys.readouterr().err
    assert "URL" in err
    assert "apenas o ID da pasta Drive" in err
    assert REAL_OS34_ANTES not in err


def test_cli_parent_formato_invalido(capsys):
    rc = main(["--parent", "abc", "--file", "foto.jpg", "--dry-run"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "formato" in err
    assert "apenas o ID da pasta Drive" in err


def test_upload_recusa_parent_url_sem_enviar(tmp_path: Path):
    photo = _write_photo(tmp_path)
    called: list = []

    def fake_upload(*args, **kwargs):
        called.append(args)
        return {"id": "nao-devia"}

    with pytest.raises(DriveUploadError, match="URL"):
        upload_and_verify(
            "https://drive.google.com/drive/folders/parent-id-teste",
            photo,
            uploader=fake_upload,
        )
    assert called == []


def test_cli_dry_run_on_duplicate_com_id_sintetico(tmp_path: Path, capsys):
    photo = _write_photo(tmp_path, extra=50)
    rc = main(
        [
            "--parent",
            PARENT,
            "--file",
            str(photo),
            "--on-duplicate",
            "skip",
            "--dry-run",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert '"on_duplicate": "skip"' in out
    assert REAL_OS34_ANTES not in out


def test_main_repassa_on_duplicate(tmp_path: Path, monkeypatch, capsys):
    photo = _write_photo(tmp_path)
    seen: dict = {}

    def fake_upload(parent, path, name=None, **kwargs):
        seen["parent"] = parent
        seen["on_duplicate"] = kwargs.get("on_duplicate")
        return {"ok": True, "id": "novo", "sha256_local": "abc"}

    monkeypatch.setattr(
        "scripts.drive_resumable_upload.upload_and_verify",
        fake_upload,
    )
    rc = main(
        [
            "--parent",
            PARENT,
            "--file",
            str(photo),
            "--on-duplicate",
            "replace",
        ]
    )
    assert rc == 0
    assert seen["parent"] == PARENT
    assert seen["on_duplicate"] == "replace"
    assert REAL_OS34_ANTES not in capsys.readouterr().out


def test_upload_ok_devolve_sha256_e_nao_lixeira(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=20)
    md5_local, sha256_local = _hex(photo)
    trashed: list[str] = []

    def fake_upload(_svc, _parent, _path, name):
        return {"id": "file-ok", "name": name}

    def fake_meta(_svc, file_id):
        return _meta(file_id, photo.stat().st_size, md5_local)

    result = upload_and_verify(
        PARENT,
        photo,
        uploader=fake_upload,
        metadata_fetcher=fake_meta,
        trasher=lambda _svc, file_id: trashed.append(file_id),
    )
    assert result["ok"] is True
    assert result["written"] is True
    assert result["id"] == "file-ok"
    assert result["size"] == photo.stat().st_size
    assert result["local_size"] == photo.stat().st_size
    assert result["sha256_local"] == sha256_local
    assert result["md5Checksum"] == md5_local
    assert result["duration_ms"] >= 0
    assert "throughput_bps" in result
    assert result["retry_count"] == 0
    assert trashed == []


def test_md5_divergente_vai_para_lixeira(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=3)
    trashed: list[str] = []

    def fake_meta(_svc, file_id):
        return _meta(file_id, photo.stat().st_size, "0" * 32)

    with pytest.raises(DriveUploadError, match="MD5"):
        upload_and_verify(
            PARENT,
            photo,
            uploader=lambda *_a: {"id": "file-md5"},
            metadata_fetcher=fake_meta,
            trasher=lambda _svc, file_id: trashed.append(file_id),
        )
    assert trashed == ["file-md5"]


def test_size_acima_do_limiar_mas_diferente_do_local(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=10)
    md5_local, _sha = _hex(photo)
    remote = photo.stat().st_size + 5_000
    assert remote > MIN_EVIDENCE_BYTES
    trashed: list[str] = []

    def fake_meta(_svc, file_id):
        return _meta(file_id, remote, md5_local)

    with pytest.raises(DriveUploadError, match="difere do local"):
        upload_and_verify(
            PARENT,
            photo,
            uploader=lambda *_a: {"id": "file-size"},
            metadata_fetcher=fake_meta,
            trasher=lambda _svc, file_id: trashed.append(file_id),
        )
    assert trashed == ["file-size"]


@pytest.mark.parametrize("checksum", [None, "", "   "])
def test_md5_ausente_vai_para_lixeira(tmp_path: Path, checksum):
    photo = _write_photo(tmp_path, extra=4)
    trashed: list[str] = []

    def fake_meta(_svc, file_id):
        return _meta(file_id, photo.stat().st_size, checksum)

    with pytest.raises(DriveUploadError, match="md5Checksum"):
        upload_and_verify(
            PARENT,
            photo,
            uploader=lambda *_a: {"id": "file-sem-md5"},
            metadata_fetcher=fake_meta,
            trasher=lambda _svc, file_id: trashed.append(file_id),
        )
    assert trashed == ["file-sem-md5"]


def test_duplicata_fail_nao_envia(tmp_path: Path):
    photo = _write_photo(tmp_path)
    log: list[tuple] = []

    def finder(_svc, _parent, _name):
        return [{"id": "ja-existe", "name": photo.name, "trashed": False}]

    with pytest.raises(DriveUploadError, match="já existe") as exc:
        upload_and_verify(
            PARENT,
            photo,
            duplicate_finder=finder,
            uploader=lambda *_a: log.append(("upload",)) or {"id": "novo"},
            trasher=lambda _svc, file_id: log.append(("trash", file_id)),
        )
    assert "ja-existe" in str(exc.value)
    assert log == []


def test_duplicata_skip_reporta_id_sem_upload(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=7)
    _md5, sha256_local = _hex(photo)
    log: list[tuple] = []

    def finder(_svc, _parent, _name):
        return [{"id": "ja-existe", "name": photo.name}]

    result = upload_and_verify(
        PARENT,
        photo,
        on_duplicate="skip",
        duplicate_finder=finder,
        uploader=lambda *_a: log.append(("upload",)) or {"id": "novo"},
        trasher=lambda _svc, file_id: log.append(("trash", file_id)),
    )
    assert log == []
    assert result["ok"] is True
    assert result["written"] is False
    assert result["skipped"] is True
    assert result["id"] == "ja-existe"
    assert result["existing_id"] == "ja-existe"
    assert result["sha256_local"] == sha256_local
    assert result["duration_ms"] >= 0
    assert result["throughput_bps"] is None


def test_duplicata_replace_lixeira_antes_do_upload(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=8, name="caixa.jpg")
    md5_local, sha256_local = _hex(photo)
    log: list[tuple] = []

    def finder(_svc, _parent, name):
        assert name == "caixa.jpg"
        return [
            {"id": "old-a", "name": "caixa.jpg"},
            {"id": "old-b", "name": "caixa.jpg"},
        ]

    def fake_upload(_svc, _parent, _path, name):
        log.append(("upload", name))
        return {"id": "file-novo", "name": name}

    def fake_meta(_svc, file_id):
        return _meta(file_id, photo.stat().st_size, md5_local, name="caixa.jpg")

    def fake_trash(_svc, file_id):
        log.append(("trash", file_id))

    result = upload_and_verify(
        PARENT,
        photo,
        name="caixa.jpg",
        on_duplicate="replace",
        duplicate_finder=finder,
        uploader=fake_upload,
        metadata_fetcher=fake_meta,
        trasher=fake_trash,
    )
    assert log == [("trash", "old-a"), ("trash", "old-b"), ("upload", "caixa.jpg")]
    assert result["id"] == "file-novo"
    assert result["written"] is True
    assert result["trashed_existing_ids"] == ["old-a", "old-b"]
    assert result["trashed_existing_id"] == "old-a"
    assert result["sha256_local"] == sha256_local


def test_erro_generico_de_api_aciona_lixeira(tmp_path: Path):
    photo = _write_photo(tmp_path)
    trashed: list[str] = []

    def fake_meta(_svc, _file_id):
        raise RuntimeError("falha de API")

    with pytest.raises(RuntimeError, match="falha de API"):
        upload_and_verify(
            PARENT,
            photo,
            uploader=lambda *_a: {"id": "file-rt"},
            metadata_fetcher=fake_meta,
            trasher=lambda _svc, file_id: trashed.append(file_id),
        )
    assert trashed == ["file-rt"]


def test_falha_dupla_na_lixeira_preserva_erro_original(tmp_path: Path):
    photo = _write_photo(tmp_path)
    tried: list[str] = []

    def fake_meta(_svc, _file_id):
        raise RuntimeError("falha original da API")

    def fake_trash(_svc, file_id):
        tried.append(file_id)
        raise RuntimeError("lixeira caiu")

    with pytest.raises(DriveUploadError, match="lixeira também falhou") as exc:
        upload_and_verify(
            PARENT,
            photo,
            uploader=lambda *_a: {"id": "file-rt"},
            metadata_fetcher=fake_meta,
            trasher=fake_trash,
        )
    assert tried == ["file-rt"]
    assert isinstance(exc.value.__cause__, RuntimeError)
    assert str(exc.value.__cause__) == "falha original da API"
    assert "lixeira caiu" in str(exc.value)
    assert "lixeira caiu" not in str(exc.value.__cause__)


def test_find_existing_flags_paginacao_e_trashed():
    pages = [
        {
            "files": [
                {"id": "a", "name": "foto.jpg", "trashed": False},
                {"id": "lixo", "name": "foto.jpg", "trashed": True},
            ],
            "nextPageToken": "t2",
        },
        {"files": [{"id": "b", "name": "foto.jpg", "trashed": False}]},
    ]
    calls: list[dict] = []

    class _Req:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            return self.payload

    class _Files:
        def list(self, **kwargs):
            calls.append(kwargs)
            return _Req(pages[len(calls) - 1])

    class _Svc:
        def files(self):
            return _Files()

    found = find_existing_by_name(_Svc(), PARENT, "foto.jpg")
    assert [item["id"] for item in found] == ["a", "b"]
    assert calls[0]["supportsAllDrives"] is True
    assert calls[0]["includeItemsFromAllDrives"] is True
    assert "trashed = false" in calls[0]["q"]
    assert "name = 'foto.jpg'" in calls[0]["q"]
    assert f"'{PARENT}' in parents" in calls[0]["q"]
    assert "pageToken" not in calls[0]
    assert calls[1]["pageToken"] == "t2"

    calls.clear()
    find_existing_by_name(_Svc(), PARENT, "a'b.jpg")
    assert r"name = 'a\'b.jpg'" in calls[0]["q"]


def test_trash_file_nao_chama_delete():
    calls: list[tuple] = []

    class _Update:
        def __init__(self, **kwargs):
            calls.append(("update", kwargs))

        def execute(self):
            return {}

    class _Files:
        def update(self, **kwargs):
            return _Update(**kwargs)

        def delete(self, **kwargs):
            calls.append(("delete", kwargs))
            raise AssertionError("files().delete é proibido")

    class _Svc:
        def files(self):
            return _Files()

    trash_file(_Svc(), "abc")
    assert calls == [
        (
            "update",
            {
                "fileId": "abc",
                "body": {"trashed": True},
                "supportsAllDrives": True,
            },
        )
    ]


def _oauth_env(monkeypatch, client: Path, token: Path) -> None:
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    monkeypatch.setenv("GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS", str(client))
    monkeypatch.setenv("GOOGLE_DRIVE_OAUTH_TOKEN", str(token))


def test_token_novo_grava_modo_0600(tmp_path: Path, monkeypatch):
    client = tmp_path / "client_secret.json"
    client.write_text("{}", encoding="utf-8")
    token = tmp_path / "subdir" / "drive_token.json"
    flow_calls: list[int] = []
    chmod_modes: list[tuple[Path, int]] = []
    real_chmod = os.chmod

    def spy_chmod(path, mode):
        chmod_modes.append((Path(path), mode))
        return real_chmod(path, mode)

    class _Creds:
        expired = False
        valid = True
        refresh_token = "r"

        def to_json(self):
            return '{"token": "new"}'

    class _Flow:
        def run_local_server(self, port=0):
            flow_calls.append(port)
            return _Creds()

    class _Installed:
        @staticmethod
        def from_client_secrets_file(_path, _scopes):
            return _Flow()

    monkeypatch.setattr("scripts.drive_resumable_upload.os.chmod", spy_chmod)
    monkeypatch.setattr(
        "scripts.drive_resumable_upload._google_modules",
        lambda: {
            "Request": lambda: object(),
            "Credentials": type("Credentials", (), {}),
            "service_account": None,
            "InstalledAppFlow": _Installed,
            "build": None,
            "MediaFileUpload": None,
        },
    )
    _oauth_env(monkeypatch, client, token)
    creds = load_credentials()
    assert creds.to_json() == '{"token": "new"}'
    assert flow_calls == [0]
    assert token.is_file()
    assert token.read_text(encoding="utf-8") == '{"token": "new"}'
    assert stat.S_IMODE(token.stat().st_mode) == 0o600
    assert (token, 0o600) in chmod_modes


def test_token_regravado_apos_refresh_com_0600(tmp_path: Path, monkeypatch):
    client = tmp_path / "client_secret.json"
    client.write_text("{}", encoding="utf-8")
    token = tmp_path / "drive_token.json"
    token.write_text('{"token": "old"}', encoding="utf-8")
    os.chmod(token, 0o644)
    flow_called = {"yes": False}

    class _Creds:
        def __init__(self):
            self.expired = True
            self.valid = False
            self.refresh_token = "r"
            self.refresh_calls = 0

        def refresh(self, _request):
            self.refresh_calls += 1
            self.expired = False
            self.valid = True

        def to_json(self):
            return '{"token": "refreshed"}'

    loaded = _Creds()

    class _Credentials:
        @staticmethod
        def from_authorized_user_file(_path, _scopes):
            return loaded

    class _Installed:
        @staticmethod
        def from_client_secrets_file(_path, _scopes):
            flow_called["yes"] = True
            raise AssertionError("refresh válido não abre browser")

    monkeypatch.setattr(
        "scripts.drive_resumable_upload._google_modules",
        lambda: {
            "Request": lambda: object(),
            "Credentials": _Credentials,
            "service_account": None,
            "InstalledAppFlow": _Installed,
            "build": None,
            "MediaFileUpload": None,
        },
    )
    _oauth_env(monkeypatch, client, token)
    creds = load_credentials()
    assert creds is loaded
    assert loaded.refresh_calls == 1
    assert flow_called["yes"] is False
    assert token.read_text(encoding="utf-8") == '{"token": "refreshed"}'
    assert stat.S_IMODE(token.stat().st_mode) == 0o600


def test_token_valido_nao_e_regravado(tmp_path: Path, monkeypatch):
    client = tmp_path / "client_secret.json"
    client.write_text("{}", encoding="utf-8")
    token = tmp_path / "drive_token.json"
    token.write_text('{"token": "still-valid"}', encoding="utf-8")
    os.chmod(token, 0o644)

    class _Creds:
        expired = False
        valid = True
        refresh_token = "r"

        def refresh(self, _request):
            raise AssertionError("token válido não refresca")

        def to_json(self):
            return '{"token": "rewritten"}'

    class _Credentials:
        @staticmethod
        def from_authorized_user_file(_path, _scopes):
            return _Creds()

    monkeypatch.setattr(
        "scripts.drive_resumable_upload._google_modules",
        lambda: {
            "Request": lambda: object(),
            "Credentials": _Credentials,
            "service_account": None,
            "InstalledAppFlow": type(
                "Flow",
                (),
                {
                    "from_client_secrets_file": staticmethod(
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            AssertionError("não abre browser")
                        )
                    )
                },
            ),
            "build": None,
            "MediaFileUpload": None,
        },
    )
    _oauth_env(monkeypatch, client, token)
    load_credentials()
    assert token.read_text(encoding="utf-8") == '{"token": "still-valid"}'
    assert stat.S_IMODE(token.stat().st_mode) == 0o644


def test_exemplos_path_b_sem_id_real_e_audit_os34_intacto():
    readme = (ROOT / "scripts" / "README.md").read_text(encoding="utf-8")
    ssot = (ROOT / "docs" / "drive-binary-upload.md").read_text(encoding="utf-8")
    allow = (ROOT / "docs" / "mcp-drive-allowlist.md").read_text(encoding="utf-8")
    assert "<DRIVE_FOLDER_ID>" in readme
    assert REAL_OS34_ANTES not in readme
    assert "0600" in readme
    assert "GOOGLE_DRIVE_OAUTH_TOKEN" in readme
    assert "headless" in readme
    assert "browser" in readme
    assert "Destino vivo — OS-34" in ssot
    assert "Audit **2026-09-04**" in ssot
    assert REAL_OS34_ANTES in ssot
    bash: list[str] = []
    in_fence = False
    fence_is_bash = False
    for line in ssot.splitlines():
        if line.startswith("```"):
            if not in_fence:
                fence_is_bash = "bash" in line
                in_fence = True
            else:
                in_fence = False
                fence_is_bash = False
            continue
        if in_fence and fence_is_bash:
            bash.append(line)
    blob = "\n".join(bash)
    assert "<DRIVE_FOLDER_ID>" in blob
    assert REAL_OS34_ANTES not in blob
    assert REAL_OS34_ANTES in allow
    assert "<DRIVE_FOLDER_ID>" in allow
    assert "Fluxos de erro" in ssot
    assert "Critérios de aceite" in ssot
    assert "3 tentativas" in ssot
    assert "0,25 s" in ssot
    assert "teto de 2 s" in ssot
    assert "duration_ms" in ssot
    assert "throughput_bps" in ssot
    cfg = json.loads((ROOT / "config" / "drive_ids.json").read_text(encoding="utf-8"))
    assert cfg["os34"]["folders"]["00_Antes"] == REAL_OS34_ANTES
    assert cfg["os34"]["notes"]["antes_audit_2026_09_04"].startswith("17 solid")
    audit = ssot.split("## Path A", 1)[0]
    assert REAL_OS34_ANTES in audit
    assert "17 solid" in audit
    assert "0 stubs" in audit


class _HttpStatus(Exception):
    def __init__(self, status: int, retry_after: float | None = None):
        super().__init__(f"http {status}")
        self.resp = type("Resp", (), {"status": status})()
        if retry_after is not None:
            self.retry_after = retry_after


class _JsonCreds:
    def __init__(self, payload: str):
        self.payload = payload

    def to_json(self) -> str:
        return self.payload


def _silence_sleep(monkeypatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "scripts.drive_resumable_upload._sleep",
        lambda seconds: sleeps.append(seconds),
    )
    return sleeps


def test_drive_q_escapa_barra_antes_da_aspa():
    assert _drive_q("a'b.jpg") == "a\\'b.jpg"
    assert _drive_q("a\\b") == "a\\\\b"
    assert _drive_q("a\\'b") == "a\\\\\\'b"
    with pytest.raises(DriveUploadError, match="controle"):
        _drive_q("a\nb")


def test_nome_com_controle_nao_envia(tmp_path: Path):
    photo = _write_photo(tmp_path)
    called: list = []
    with pytest.raises(DriveUploadError, match="controle"):
        upload_and_verify(
            PARENT,
            photo,
            name="a\nb.jpg",
            uploader=lambda *_a: called.append("up") or {"id": "x"},
        )
    assert called == []


def test_recusa_symlink_diretorio_vazio_e_fifo(tmp_path: Path):
    photo = _write_photo(tmp_path)
    link = tmp_path / "atalho.jpg"
    link.symlink_to(photo)
    with pytest.raises(DriveUploadError, match="symlink"):
        assert_local_size(link)
    called: list = []
    with pytest.raises(DriveUploadError, match="symlink"):
        upload_and_verify(
            PARENT,
            link,
            uploader=lambda *_a: called.append("up"),
        )
    assert called == []
    with pytest.raises(DriveUploadError, match="diretório"):
        assert_local_size(tmp_path)
    empty = tmp_path / "vazio.jpg"
    empty.write_bytes(b"")
    with pytest.raises(DriveUploadError, match="vazio"):
        assert_local_size(empty)
    fifo = tmp_path / "tubo"
    os.mkfifo(fifo)
    with pytest.raises(DriveUploadError, match="arquivo regular"):
        assert_local_size(fifo)


def test_cli_dry_run_recusa_symlink(tmp_path: Path, capsys):
    photo = _write_photo(tmp_path)
    link = tmp_path / "atalho.jpg"
    link.symlink_to(photo)
    rc = main(["--parent", PARENT, "--file", str(link), "--dry-run"])
    assert rc == 2
    out = capsys.readouterr().out
    assert "symlink" in out
    assert REAL_OS34_ANTES not in out


def test_retry_503_depois_sucesso(monkeypatch):
    sleeps = _silence_sleep(monkeypatch)
    calls = {"n": 0}

    def run():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _HttpStatus(503)
        return {"ok": True}

    assert call_with_retry(run, op="files.get") == {"ok": True}
    assert calls["n"] == 3
    assert sleeps == [RETRY_BASE_SECONDS, RETRY_BASE_SECONDS * 2]


def test_retry_403_e_file_not_found_nao_repetem(monkeypatch):
    sleeps = _silence_sleep(monkeypatch)
    calls = {"n": 0}

    def forbidden():
        calls["n"] += 1
        raise _HttpStatus(403)

    with pytest.raises(_HttpStatus):
        call_with_retry(forbidden, op="files.get")
    assert calls["n"] == 1
    assert sleeps == []

    def missing():
        calls["n"] += 1
        raise FileNotFoundError("sumiu")

    with pytest.raises(FileNotFoundError):
        call_with_retry(missing, op="files.get")
    assert calls["n"] == 2


def test_retry_429_respeita_teto(monkeypatch):
    sleeps = _silence_sleep(monkeypatch)
    calls = {"n": 0}

    def run():
        calls["n"] += 1
        if calls["n"] == 1:
            raise _HttpStatus(429, retry_after=9)
        return "ok"

    assert call_with_retry(run, op="files.list") == "ok"
    assert sleeps == [RETRY_MAX_SECONDS]


def test_retry_esgota_e_conexao_repete(monkeypatch):
    sleeps = _silence_sleep(monkeypatch)
    calls = {"n": 0}

    def always():
        calls["n"] += 1
        raise _HttpStatus(500)

    with pytest.raises(_HttpStatus):
        call_with_retry(always, op="files.update")
    assert calls["n"] == RETRY_ATTEMPTS
    assert len(sleeps) == RETRY_ATTEMPTS - 1

    def flaky():
        calls["n"] += 1
        if calls["n"] == RETRY_ATTEMPTS + 1:
            raise ConnectionError("reset")
        return "ok"

    assert call_with_retry(flaky, op="files.get") == "ok"


def test_files_get_retenta_execute_sem_segundo_get(monkeypatch):
    _silence_sleep(monkeypatch)

    class _Api:
        def __init__(self):
            self.gets = 0
            self.execs = 0

        def get(self, **_kwargs):
            self.gets += 1
            return self

        def execute(self):
            self.execs += 1
            if self.execs < 3:
                raise _HttpStatus(503)
            return {"id": "f", "size": "1"}

    class _Svc:
        def __init__(self):
            self.api = _Api()

        def files(self):
            return self.api

    svc = _Svc()
    meta = fetch_metadata(svc, "f")
    assert meta["id"] == "f"
    assert svc.api.gets == 1
    assert svc.api.execs == 3


def test_trash_retenta_execute_sem_segundo_update(monkeypatch):
    _silence_sleep(monkeypatch)

    class _Api:
        def __init__(self):
            self.updates = 0
            self.execs = 0

        def update(self, **kwargs):
            self.updates += 1
            assert kwargs["body"] == {"trashed": True}
            assert kwargs["supportsAllDrives"] is True
            return self

        def delete(self, **_kwargs):
            raise AssertionError("files().delete é proibido")

        def execute(self):
            self.execs += 1
            if self.execs == 1:
                raise _HttpStatus(503)
            return {}

    class _Svc:
        def __init__(self):
            self.api = _Api()

        def files(self):
            return self.api

    svc = _Svc()
    trash_file(svc, "abc")
    assert svc.api.updates == 1
    assert svc.api.execs == 2


def test_listagem_para_no_teto_de_paginas():
    class _Req:
        def __init__(self):
            self.n = 0

        def execute(self):
            self.n += 1
            return {"files": [], "nextPageToken": f"t{self.n}"}

    class _Files:
        def __init__(self):
            self.req = _Req()
            self.lists = 0

        def list(self, **_kwargs):
            self.lists += 1
            return self.req

    class _Svc:
        def __init__(self):
            self.api = _Files()

        def files(self):
            return self.api

    svc = _Svc()
    with pytest.raises(DriveUploadError, match="páginas"):
        find_existing_by_name(svc, PARENT, "foto.jpg")
    assert svc.api.lists == MAX_LIST_PAGES
    assert svc.api.req.n == MAX_LIST_PAGES


def test_token_atomico_ja_nasce_0600(tmp_path: Path, monkeypatch):
    token = tmp_path / "drive_token.json"
    token.write_text('{"token": "old"}', encoding="utf-8")
    os.chmod(token, 0o644)
    seen: dict = {}
    real_replace = os.replace

    def spy(src, dst):
        seen["mode"] = stat.S_IMODE(Path(src).stat().st_mode)
        seen["old"] = Path(dst).read_text(encoding="utf-8")
        return real_replace(src, dst)

    monkeypatch.setattr("scripts.drive_resumable_upload.os.replace", spy)
    old_umask = os.umask(0o777)
    try:
        _persist_oauth_token(token, _JsonCreds('{"token": "new"}'))
    finally:
        os.umask(old_umask)
    assert seen["mode"] == 0o600
    assert seen["old"] == '{"token": "old"}'
    assert token.read_text(encoding="utf-8") == '{"token": "new"}'
    assert stat.S_IMODE(token.stat().st_mode) == 0o600
    assert list(tmp_path.glob(".drive_token.json.tmp-*")) == []


def test_token_falha_de_escrita_nao_trunca(tmp_path: Path, monkeypatch):
    token = tmp_path / "drive_token.json"
    token.write_text('{"token": "old"}', encoding="utf-8")

    def boom(_fd, _payload):
        raise OSError("disco cheio")

    monkeypatch.setattr("scripts.drive_resumable_upload._write_all", boom)
    with pytest.raises(OSError, match="disco cheio"):
        _persist_oauth_token(token, _JsonCreds('{"token": "new"}'))
    assert token.read_text(encoding="utf-8") == '{"token": "old"}'
    assert list(tmp_path.glob(".drive_token.json.tmp-*")) == []


def test_corrida_em_fail_manda_o_novo_para_a_lixeira(tmp_path: Path):
    photo = _write_photo(tmp_path)
    md5_local, _sha = _hex(photo)
    state = {"n": 0}
    trashed: list[str] = []

    def finder(_svc, _parent, _name):
        state["n"] += 1
        if state["n"] == 1:
            return []
        return [
            {"id": "file-novo", "name": photo.name},
            {"id": "corrida", "name": photo.name},
        ]

    with pytest.raises(DriveUploadError, match="outro arquivo") as exc:
        upload_and_verify(
            PARENT,
            photo,
            on_duplicate="fail",
            duplicate_finder=finder,
            uploader=lambda *_a: {"id": "file-novo"},
            metadata_fetcher=lambda _svc, file_id: _meta(
                file_id, photo.stat().st_size, md5_local
            ),
            trasher=lambda _svc, file_id: trashed.append(file_id),
        )
    assert state["n"] == 2
    assert trashed == ["file-novo"]
    assert "corrida" in str(exc.value)


def test_replace_parcial_nao_envia_e_preserva_causa(tmp_path: Path):
    photo = _write_photo(tmp_path)
    log: list[str] = []

    def finder(_svc, _parent, _name):
        return [
            {"id": "old-a", "name": photo.name},
            {"id": "old-b", "name": photo.name},
        ]

    def trash(_svc, file_id):
        if file_id == "old-b":
            raise RuntimeError("lixeira caiu")
        log.append(file_id)

    with pytest.raises(DriveUploadError, match="Já na lixeira: old-a") as exc:
        upload_and_verify(
            PARENT,
            photo,
            on_duplicate="replace",
            duplicate_finder=finder,
            uploader=lambda *_a: log.append("upload") or {"id": "novo"},
            trasher=trash,
        )
    assert log == ["old-a"]
    assert isinstance(exc.value.__cause__, RuntimeError)
    assert str(exc.value.__cause__) == "lixeira caiu"


def test_replace_reporta_homonimo_posterior_sem_apagar_o_novo(tmp_path: Path):
    photo = _write_photo(tmp_path, extra=8, name="caixa.jpg")
    md5_local, sha256_local = _hex(photo)
    state = {"n": 0}
    trashed: list[str] = []

    def finder(_svc, _parent, name):
        state["n"] += 1
        if state["n"] == 1:
            return [{"id": "old-a", "name": name}]
        return [
            {"id": "old-a", "name": name},
            {"id": "file-novo", "name": name},
            {"id": "outro", "name": name},
        ]

    result = upload_and_verify(
        PARENT,
        photo,
        name="caixa.jpg",
        on_duplicate="replace",
        duplicate_finder=finder,
        uploader=lambda *_a: {"id": "file-novo"},
        metadata_fetcher=lambda _svc, file_id: _meta(
            file_id, photo.stat().st_size, md5_local, name="caixa.jpg"
        ),
        trasher=lambda _svc, file_id: trashed.append(file_id),
    )
    assert trashed == ["old-a"]
    assert result["id"] == "file-novo"
    assert result["concurrent_ids"] == ["outro"]
    assert result["sha256_local"] == sha256_local
    assert result["written"] is True


def test_recheck_que_falha_nao_apaga_arquivo_integro(tmp_path: Path):
    photo = _write_photo(tmp_path)
    md5_local, _sha = _hex(photo)
    state = {"n": 0}
    trashed: list[str] = []

    def finder(_svc, _parent, _name):
        state["n"] += 1
        if state["n"] == 1:
            return []
        raise RuntimeError("listagem caiu")

    result = upload_and_verify(
        PARENT,
        photo,
        on_duplicate="fail",
        duplicate_finder=finder,
        uploader=lambda *_a: {"id": "file-ok"},
        metadata_fetcher=lambda _svc, file_id: _meta(
            file_id, photo.stat().st_size, md5_local
        ),
        trasher=lambda _svc, file_id: trashed.append(file_id),
    )
    assert state["n"] == 2
    assert trashed == []
    assert result["id"] == "file-ok"
    assert result["duplicate_recheck"] == "failed"
    assert result["sha256_local"]


def test_log_redige_token(capsys):
    log_event(
        "probe",
        access_token="super-secret",
        note="prefixo ya29.ABCDEF_123 e Bearer abc.def e refresh_token=zzz",
    )
    err = capsys.readouterr().err
    assert "super-secret" not in err
    assert "ya29." not in err
    assert "abc.def" not in err
    assert "zzz" not in err
    assert "probe" in err
    assert "[redigido]" in err


def test_resumable_reusa_a_mesma_sessao(monkeypatch, tmp_path: Path):
    photo = _write_photo(tmp_path)
    calls: list = []

    class _Media:
        def __init__(self, *_args, **_kwargs):
            self.resumable = True
            calls.append("media")

    class _Request:
        def next_chunk(self, num_retries=0):
            calls.append(("chunk", num_retries))
            return None, {"id": "abc", "name": photo.name}

    class _Files:
        def create(self, **_kwargs):
            calls.append("create")
            return _Request()

    class _Svc:
        def files(self):
            return _Files()

    monkeypatch.setattr(
        "scripts.drive_resumable_upload._google_modules",
        lambda: {"MediaFileUpload": _Media},
    )
    result = resumable_upload(_Svc(), PARENT, photo, photo.name)
    assert result["id"] == "abc"
    assert calls.count("create") == 1
    assert ("chunk", RETRY_CHUNK_NUM_RETRIES) in calls
