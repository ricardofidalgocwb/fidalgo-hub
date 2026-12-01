"""Portão, integridade e duplicata do upload Drive — sem API live, sem n8n."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest

from scripts.drive_resumable_upload import (
    MIN_EVIDENCE_BYTES,
    DriveUploadError,
    assert_local_size,
    assert_secret_outside_repo,
    build_plan,
    find_existing_by_name,
    load_credentials,
    main,
    parse_args,
    remote_size_ok,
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
