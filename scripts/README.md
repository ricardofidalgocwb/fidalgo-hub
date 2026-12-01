# scripts/ — ferramentas locais unpublished

Nada daqui publica site, escreve Notion ou liga n8n. Auth **nunca** vai para o git.

## `drive_evidence_audit.py`

Audit **dry-only** do portão stub vs solid. Não chama a API Drive. Exige `--manifest` JSON (`{name,size,id}`).

Classifica `size` ≤ 100 000 como stub e `size` > 100 000 como solid. Confronta nomes com o catálogo de tipagem em [`config/drive_ids.json`](../config/drive_ids.json). Exit ≠ 0 se houver stub ou size inválido; lacuna de tipagem só é reportada.

```bash
python scripts/drive_evidence_audit.py --manifest /tmp/antes.json
```

Allowlist MCP: [`docs/mcp-drive-allowlist.md`](../docs/mcp-drive-allowlist.md).

## `drive_resumable_upload.py`

Upload **resumable** para o Google Drive (não MCP, não base64). Regra SSOT: [`docs/drive-binary-upload.md`](../docs/drive-binary-upload.md).

Portão duro: o caminho tem de ser um **arquivo regular**. Symlink, diretório, FIFO e arquivo vazio são recusados. Arquivo local **≤ 100 000 bytes** também (exit ≠ 0). Depois do upload, `files.get` tem de devolver `size` > 100 000 **e** `size` igual ao arquivo local, e `md5Checksum` igual ao MD5 do arquivo local. Se o size divergir, se `md5Checksum` faltar ou divergir, ou se qualquer erro ocorrer depois que o arquivo remoto já tem `id`, o script move esse arquivo para a lixeira e falha. A causa original permanece na exceção mesmo quando a própria lixeira falha. O JSON de sucesso inclui `sha256_local`, `duration_ms`, `throughput_bps` (bytes por segundo) e `retry_count`.

Antes de criar, o script consulta a pasta destino por arquivo com o mesmo nome e `trashed=false` (`supportsAllDrives=true`, `includeItemsFromAllDrives=true`). `--on-duplicate` define o que fazer:

| Valor | Efeito |
|---|---|
| `fail` (padrão) | Não envia. Erro com o id já existente. |
| `skip` | Não envia. Reporta o id já existente (`written` falso). |
| `replace` | Move o existente para a lixeira via `trash_file` (nunca `files.delete`) e envia o novo. O JSON registra o id movido para a lixeira. Se o upload novo falhar a verificação, o anterior permanece na lixeira. Se a lixeira falhar no meio, o upload **não** começa e a causa original fica preservada. |

`fail` consulta de novo depois do upload. Se outro homônimo apareceu no meio, o arquivo novo vai para a lixeira. `replace` não apaga um homônimo que surgiu depois da consulta: só lista `concurrent_ids` no JSON.

### Dependências (só Path B)

O portão de tamanho e o `--dry-run` rodam com as deps do Hub (`requirements.txt`). Upload ao vivo precisa extra:

```bash
pip install google-api-python-client google-auth google-auth-oauthlib google-auth-httplib2
```

Não commitar esses wheels nem JSON de credencial.

### Auth — escolha uma, local only

**Não** commite os JSON. **Não** cole o conteúdo no chat. Coloque o caminho no `.env` (já no `.gitignore`) ou exporte no shell.

#### Opção 1 — service account

```bash
export GOOGLE_APPLICATION_CREDENTIALS="$HOME/.config/fidalgo-hub/drive-sa.json"
```

A pasta destino (`00_Antes` ou outra) precisa estar **compartilhada** com o e-mail da service account (`client_email` no JSON), com permissão de editor. Sem esse share o upload falha; o script não inventa ACL.

#### Opção 2 — OAuth (cliente instalado + token)

```bash
export GOOGLE_DRIVE_OAUTH_CLIENT_SECRETS="$HOME/.config/fidalgo-hub/client_secret.json"
export GOOGLE_DRIVE_OAUTH_TOKEN="$HOME/.config/fidalgo-hub/drive_token.json"
```

Na primeira corrida **com browser** o script abre o fluxo OAuth local e grava o token **só** em `GOOGLE_DRIVE_OAUTH_TOKEN` (fora do repo). A gravação é atômica: o JSON vai para um arquivo temporário criado já com permissão `0600` (`chmod 600`: apenas o dono lê e escreve) e só então substitui o token anterior. Uma falha no meio **não** trunca o token que já estava no disco. A mesma troca com `0600` acontece quando o token é regravado depois de `creds.refresh(...)`. Escopo: `https://www.googleapis.com/auth/drive.file`.

Leitura (`files.list` / `files.get`) e lixeira (`files.update`) repetem erro transitório **429 / 500 / 502 / 503 / 504** e queda de rede, no máximo 3 tentativas, com espera crescente. Isso **não** abre um segundo `files().create`. O detalhe da política, dos fluxos de erro e do log em stderr está em [`docs/drive-binary-upload.md`](../docs/drive-binary-upload.md).

Em ambiente headless (sem browser) esse fluxo não abre. Gere o token numa máquina com browser e copie o arquivo para o caminho de `GOOGLE_DRIVE_OAUTH_TOKEN` na máquina que vai rodar o upload. Não commite o token.

`GOOGLE_APPLICATION_CREDENTIALS` ganha se as duas opções estiverem definidas.

### Uso

```bash
# Plano apenas — não chama Drive. Recusa se o arquivo local for stub (≤ 100 KB).
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file ./foto.jpg \
  --dry-run

# Upload resumable (auth obrigatória). --on-duplicate padrão = fail.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file ./foto.jpg \
  --name "OS-34_Antes_caixa_fusiveis.jpg"
```

`--parent` é obrigatório e não tem valor padrão. Passe **somente** o ID da pasta Drive (`<DRIVE_FOLDER_ID>`), nunca a URL completa e nunca um valor vazio ou com espaços. Os IDs de audit, inclusive OS-34 `00_Antes`, continuam em [`config/drive_ids.json`](../config/drive_ids.json) e na seção de audit de [`docs/drive-binary-upload.md`](../docs/drive-binary-upload.md). `--name` é opcional; o padrão é o basename do `--file`.

### O que não fazer

- Não apontar `GOOGLE_APPLICATION_CREDENTIALS` para um arquivo dentro do clone.
- Não usar MCP `create_file` “para testar”.
- Não ligar n8n para compensar a falta de auth.
- Não passar a URL da pasta em `--parent`.
- Não apagar duplicata com `files.delete` — o caminho é a lixeira.
