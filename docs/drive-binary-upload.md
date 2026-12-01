# Upload binário no Drive — regra SSOT

**Status:** ferramenta unpublished. **Não publicar site. Não ativar n8n. Sem placeholder stub.**

Agentes de Operações, Entrega e Comunicação leem este arquivo antes de qualquer foto de evidência (G-FOTO / Passaporte Digital / Antes).

---

## Proibição dura — MCP Drive

**Proibido** usar Google Drive MCP `create_file` (ou qualquer upload em base64 via MCP) para imagem ou vídeo que vá servir de evidência.

O MCP trunca o binário e grava um **stub** de ~3–9 KB. Isso **não** é foto. COM-PDF-02 (PR 12, texto) e o Passaporte / G-FOTO recusam stub.

Não inventar arquivo. Não commitar credencial. Não escrever no Notion a partir deste fluxo. Não disparar webhook n8n.

---

## Aceite só peso real

Depois do drop, o arquivo no Drive tem de ter **`size` > 100 000 bytes** (metadado `files.get`, campo `size`).

| Resultado | Ação |
|---|---|
| `size` ≤ 100 000 | **Recusar.** É stub ou lixo. Não embutir, não citar como prova. |
| `size` > 100 000 | Aceitável como evidência (ainda falta o Ricardo / mesa validar o conteúdo). |

Cem kilobytes aqui = **100 000 bytes** (decimal), não 102 400. O script e o teste usam o mesmo limiar.

---

## Destino vivo — OS-34 / `00_Antes`

Pasta: **`00_Antes`**  
ID Drive (público, não é secret): `1pYlbPeFcp2RyB1ZqEn9RNFBZ8Y7YccE-`

Audit **2026-09-04** (America/Sao_Paulo): `00_Antes` tem **17 solid** e **0 stubs**; caixa `AIW3138_00_Antes_10_caixa_fusiveis_print_zap.png` ~2.8 MB. Inbox `00_Cliente_envia` vazia de ficheiros. IDs e catálogo de tipagem: [`config/drive_ids.json`](../config/drive_ids.json). COM-PDF-02 embed fotográfico continua **HOLD** até follow-up explícito — slots no HTML seguem AUSENTE. Allowlist MCP: [`docs/mcp-drive-allowlist.md`](mcp-drive-allowlist.md).

---

## Path A — preferido (até existir auth do script)

Ricardo faz o drop **manual no browser** direto em `00_Antes`.

1. Abrir a pasta no Drive (conta que já tem acesso).
2. Enviar os JPEG/PNG/MP4 originais da câmera (não export MCP, não screenshot de stub).
3. Conferir tamanho na UI ou em *Detalhes* — cada arquivo **> 100 KB**.
4. Só então avisar Comunicação / Entrega que o drop existe.

Path A não precisa de service account, OAuth, n8n nem agente. É o caminho certo enquanto o Path B não tiver credencial local do Ricardo.

---

## Path B — script resumable (local)

Script: [`scripts/drive_resumable_upload.py`](../scripts/drive_resumable_upload.py). Auth e variáveis: [`scripts/README.md`](../scripts/README.md).

Usa a API Drive **resumable** (`uploadType=resumable` / `MediaFileUpload(resumable=True)`). **Não** é single-shot base64. **Não** passa pelo MCP.

```bash
# Recusa local se o arquivo tiver ≤ 100 KB (exit ≠ 0). Sem rede.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --dry-run

# Upload de verdade (exige credencial local — ver scripts/README.md)
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --name "OS-34_Antes_caixa_fusiveis.jpg"
```

Depois do upload o script busca metadados e exige `size` > 100 000 **e** `size` igual ao arquivo local. Calcula o MD5 local e exige o mesmo valor em `md5Checksum`. Se o size divergir, se `md5Checksum` faltar ou divergir, ou se qualquer erro ocorrer depois que o arquivo remoto já existe, **move o arquivo para a lixeira do Drive** e sai com erro (a causa original é preservada mesmo se a lixeira falhar). O JSON de sucesso inclui `sha256_local`, `duration_ms`, `throughput_bps` e `retry_count`. Sem stub no lugar da prova.

Se já existir arquivo com o mesmo nome e `trashed=false` na pasta, `--on-duplicate` decide: `fail` (padrão; não envia), `skip` (não envia e reporta o id) ou `replace` (move o existente para a lixeira e envia o novo; nunca `files.delete`).

Dry-run **só imprime o plano** (pasta, nome, bytes locais, se passaria no portão). Não chama a API. O ID da pasta no comando é o placeholder `<DRIVE_FOLDER_ID>`. O ID real de OS-34 `00_Antes` fica na seção de audit acima e em `config/drive_ids.json` — não é default do CLI.

---

## Fluxos de erro

Stdout leva um único JSON de resultado. Stderr leva a frase humana e, quando há operação, linhas JSON (`event`, sem corpo de token). `ya29…`, `Bearer` e `refresh_token` são redigidos.

| Situação | O que o script faz | O que o operador faz |
|---|---|---|
| Arquivo local ≤ 100 KB, vazio, symlink, diretório ou FIFO | Não chama o Drive. Exit 2. Dry-run também recusa. | Enviar o original da câmera, caminho do arquivo regular, sem link. |
| `--parent` vazio, com espaço ou URL | Não chama o Drive. Pede só o ID da pasta. | Copiar o ID, não a URL. O ID de audit da OS-34 continua na seção acima e em `config/drive_ids.json`. |
| `size` remoto ≤ 100 KB, `size` ≠ local, ou `md5Checksum` ausente/divergente | Move o arquivo **novo** para a lixeira e falha. A causa original permanece. | Não usar o id. Repetir o Path B com o mesmo arquivo local, ou fazer o Path A. |
| Duplicata com `--on-duplicate fail` (padrão) | Não envia. O erro traz o id que já está na pasta. | Escolher `skip` se aquele arquivo serve, ou `replace` se o novo é a evidência certa. |
| Duplicata com `skip` | Não envia. JSON com `written: false`, `skipped: true` e o id existente. Exit 0. | Seguir com esse id. Não há arquivo novo. |
| Duplicata com `replace` | Move **cada** homônimo `trashed=false` para a lixeira e só então envia. O JSON traz `trashed_existing_id`. | Se a lixeira falhar no meio, o upload não começa. Os que já foram para a lixeira ficam lá; o erro traz a causa original. |
| Homônimo aparece durante o `fail` | O arquivo novo, mesmo íntegro, vai para a lixeira. | Esperar e repetir. Não ficam dois vivos por causa deste comando. |
| Homônimo aparece durante o `replace` | O novo permanece. `concurrent_ids` lista o que surgiu depois. | Conferir os ids. O script não apaga um arquivo que não viu na consulta inicial. |
| Rede, 429 ou 5xx em list/get/update | Até 3 tentativas na mesma chamada, com espera. Não abre outro create. | Se esgotar, ler `event=retry` e `event=upload_fail` no stderr e repetir o comando. |
| Chunk do upload resumable falha | A biblioteca repete o chunk na **mesma** sessão (`num_retries`). | Não lançar o comando de novo em paralelo: duas sessões criam dois arquivos. |
| Lixeira falha depois de um upload ruim | Exit 2. A mensagem diz que a lixeira também falhou. `__cause__` é o erro original. | Abrir o Drive, achar o id e mover para a lixeira na mão. Não dar o id como evidência. |
| Consulta final de duplicata falha, mas o arquivo passou em size e MD5 | O arquivo **fica**. JSON traz `duplicate_recheck: "failed"`. | Conferir na pasta se ficou um único nome antes de citar o id. |

---

## Exemplos operacionais

O placeholder `<DRIVE_FOLDER_ID>` não é um ID real. Não há default no CLI.

```bash
# Plano. Recusa stub, vazio, symlink e diretório. Sem rede.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --dry-run

# Upload. Falha se o nome já existir.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --name "OS-34_Antes_caixa_fusiveis.jpg"

# O nome já está na pasta e deve ser mantido.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --name "OS-34_Antes_caixa_fusiveis.jpg" \
  --on-duplicate skip

# O nome já está na pasta e o arquivo local é o que vale.
python scripts/drive_resumable_upload.py \
  --parent "<DRIVE_FOLDER_ID>" \
  --file /caminho/local/antes_caixa_fusiveis.jpg \
  --name "OS-34_Antes_caixa_fusiveis.jpg" \
  --on-duplicate replace
```

Sucesso em stdout (campos que importam para o aceite):

```json
{
  "ok": true,
  "written": true,
  "id": "<FILE_ID>",
  "local_size": 250000,
  "size": 250000,
  "sha256_local": "<hex>",
  "md5Checksum": "<hex>",
  "duration_ms": 800,
  "throughput_bps": 312500,
  "retry_count": 0
}
```

`throughput_bps` é bytes por segundo. Fica `null` quando não houve upload (`skip`) ou quando a duração ficou abaixo de 1 ms.

---

## Critérios de aceite

Checklist do Path B. Itens marcados com teste estão cobertos por `tests/test_drive_resumable_upload.py` sem rede.

- [ ] `--parent` é obrigatório, sem ID padrão, e URL / vazio / espaços saem com exit 2 e a frase "apenas o ID da pasta Drive".
- [ ] Nenhum comando copiável deste arquivo usa o ID real da OS-34. A seção de audit acima conserva esse ID.
- [ ] Arquivo ≤ 100 000 bytes, vazio, symlink, diretório ou FIFO não gera `files.create`.
- [ ] Sucesso só com `size` remoto > 100 000, `size` igual ao local e `md5Checksum` igual ao MD5 local.
- [ ] Divergência de size ou MD5, ou `md5Checksum` ausente, move o arquivo novo para a lixeira.
- [ ] `fail` não envia se o nome já existe (`trashed=false`). `skip` devolve o id e `written: false`. `replace` usa lixeira, nunca `files.delete`, e registra o id movido.
- [ ] Mais de um homônimo entra na mesma decisão: `fail`/`skip` listam os ids; `replace` tenta a lixeira de todos antes de criar.
- [ ] Erro genérico depois do `file_id` tenta a lixeira. Se a lixeira também falha, a causa original continua em `__cause__`.
- [ ] JSON de sucesso tem `sha256_local`, `duration_ms`, `throughput_bps` e `retry_count`.
- [ ] Stderr não contém access token (`ya29…`) nem `refresh_token`.
- [ ] Token OAuth no disco fica em modo `0600` e a troca não apaga o token anterior se a escrita falhar.
- [ ] `python3 -m pytest -q` passa, inclusive a suíte que já existia antes deste refinamento.

---

## Retry e observabilidade

Política fixa no script, sem variável de ambiente:

- **3 tentativas** no total para `files.list`, `files.get` e `files.update` (a lixeira).
- Entra de novo só em **429, 500, 502, 503 e 504**, `TimeoutError` e `ConnectionError`.
- Não entra de novo em 401, 403, 404, erro de disco ou `DriveUploadError`.
- Espera **0,25 s**, depois o dobro, com **teto de 2 s**. Se a resposta trouxer `Retry-After`, usa esse valor até o mesmo teto.
- A listagem de duplicatas para em **20 páginas**.
- O chunk resumable repete dentro da **mesma** sessão (`next_chunk(num_retries=3)`). Isso **não abre outro `files().create`**.
- `retry_count` no JSON conta essas repetições de list/get/update, não o retry interno do chunk.
- Cada retry escreve uma linha `{"event":"retry",...}` em stderr, com `op`, `attempt`, `status` e `error_type`. Sem corpo de resposta e sem token.
- `upload_ok`, `duplicate_skip`, `trash` e `upload_fail` seguem o mesmo formato.

Não há backend de métricas. Duração e vazão ficam no JSON de stdout desta execução.

---

## O que este repo não faz

- Não clona nem commita JSON de service account / OAuth / token.
- Não escreve Notion.
- Não publica site (Heros / Eletro / proposta).
- Não liga n8n (`N8N_AVANCAR_ENABLED` permanece 0).
- Não gera placeholder, stock, render nem ID de stub antigo.

Embed em COM-PDF-02 = **PR posterior**, só com arquivos reais já no Drive.
