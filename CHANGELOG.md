## Changelog - Fidalgo Hub

Todos as mudanças notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/),
e este projeto adere ao [Semantic Versioning](https://semver.org/lang/pt-BR/).

---

## [Unreleased] - Refinamento do upload Drive resumable (PR #37, unpublished)

### Alterado
- `scripts/drive_resumable_upload.py`: arquivo de evidência tem de ser regular. Symlink, diretório, FIFO e arquivo vazio são recusados antes de qualquer rede. Size e hashes saem do mesmo descritor, sem seguir link.
- Token OAuth passa a ser gravado num temporário criado em `0600` e só então substitui o arquivo anterior. Falha no meio não trunca o token que já existia.
- `files.list`, `files.get` e `files.update` repetem 429/5xx e queda de rede (3 tentativas, espera 0,25 s em dobro, teto 2 s). O chunk resumable repete na mesma sessão. Não há segundo `files().create`.
- `fail` confere de novo depois do upload e manda o arquivo novo para a lixeira se outro homônimo apareceu. `replace` registra `concurrent_ids` e não apaga esse estranho. Lixeira parcial de duplicata não inicia o upload.
- Query de duplicata escapa `\` antes de `'`, recusa caractere de controle e para em 20 páginas.
- JSON de sucesso/skip inclui `duration_ms`, `throughput_bps` e `retry_count`. Stderr ganha uma linha JSON por evento, com token redigido.
- `docs/drive-binary-upload.md`: fluxos de erro, exemplos com `<DRIVE_FOLDER_ID>`, critérios de aceite, retry e métricas. A seção de audit da OS-34 não muda. `config/drive_ids.json` não muda.

### Adicionado
- Testes offline para escape, symlink/diretório/vazio/FIFO, token atômico, retry, corrida de duplicata, lixeira parcial, log sem segredo e uma única sessão resumable.

---

## [Unreleased] - Hardening upload Drive resumable P0+P1 (unpublished)

### Alterado
- `scripts/drive_resumable_upload.py`: `--parent` obrigatório, sem ID padrão da OS-34 e sem o ID no `--help`. Validação local recusa vazio, espaços, URL e formato que não seja o ID da pasta. Depois do upload exige `size` > 100 000, `size` igual ao arquivo local e MD5 local igual a `md5Checksum` (ausente ou divergente vai para a lixeira). O JSON inclui `sha256_local`.
- `--on-duplicate {fail,skip,replace}` (padrão `fail`) consulta duplicata com o mesmo nome e `trashed=false` antes de criar (`supportsAllDrives` e `includeItemsFromAllDrives`). `replace` usa `trash_file`, nunca `files.delete`, e registra o id movido para a lixeira.
- Qualquer exceção depois que o `file_id` remoto já existe tenta a lixeira e relança preservando a causa original, inclusive se a própria lixeira falhar.
- Token OAuth é regravado depois de `creds.refresh(...)` e fica com permissão `0600` sempre que o arquivo de token é gravado.
- Exemplos copiáveis de comando Path B em `scripts/README.md`, `docs/drive-binary-upload.md`, `README.md` e `docs/mcp-drive-allowlist.md` usam `<DRIVE_FOLDER_ID>`. A seção de audit da OS-34 em `docs/drive-binary-upload.md` permanece. `config/drive_ids.json` não muda.

### Adicionado
- `tests/test_drive_resumable_upload.py`: MD5 divergente, size acima do limiar mas diferente do local, `md5Checksum` ausente, caminho feliz com `sha256_local`, duplicata `fail`/`skip`/`replace`, `RuntimeError` de API acionando a lixeira, falha dupla da lixeira com a causa original, token `0600` e regravação após `refresh`, `--parent` vazio e URL, regressão de CLI com ID sintético. Suíte offline, sem rede.
- Sem n8n, sem escrita no Notion, sem publish e sem secrets no git. Lote `--dir` / `--os` / `--subpasta` fica para uma PR futura.

---

## [Unreleased] - Apparel moodboard 13/13 + mock HTML unpublished (HUB-apparel-heros-1709)

### Adicionado
- `apparel/moodboard/`: 13 JPG cite-only (bytes exactos) + INDEX-TEE-UNI + MANIFEST · Drive `1YOk5ImGO1mwQB-qPpjQQclQ_zgWPjIGg`
- Mock HTML 8 TEE + 2 UNI (peito · Gold `#C9A227` · banner unpublished · Drive cite) · Variante ≠ Mestra

### Alterado
- Guarda pytest: sizes exactos + HTML sem preço. Sem Hotmart / domínio / n8n Active. Merge = Founder

---

## [Unreleased] - Scaffold prompts + tubo 3D + apparel unpublished (HUB-tubo-3d-pesquisa-1709 · HUB-apparel-heros-1709)

### Adicionado
- `prompts/`: biblioteca rascunho N0-A | F-P0 | GEN-F | 3D | CI (`P-N0-*` · `P-FP-*` · `P-GF-*` · `P-3D-*` · `P-CI-*`), 5 eixos, estilo base + negativo, voz Oliver, Gold `#C9A227`
- `docs/3d-pipeline/`: tubo Pesquisa/VIS → Ops tip ≥100KB → TEC PASS|HOLD → ACE → ENT unpublished → APR; briefs 3D-CH|MO|EL-P0 (COM+TEC); pastas placeholder sem binário
- `docs/automacao/ci-3d-prompts-rascunho.md`: CI GitHub draft only · **n8n Active STOP**
- `apparel/`: SKUs TEE/HOOD/JKT/PANT/UNI; bible v1.1 **8 TEE + 2 UNI** (Fusca·Brasília·Variante cultural·Kombi); Variante ≠ Mestra T3
- Guarda `tests/test_prompts_3d_scaffold.py`

### Alterado
- Sem publish / sem domínio / sem Hotmart / sem preço no ar / sem n8n Active. Merge = Founder

---

## [Unreleased] - F-P0-1 bandeja PASS soft unpublished (HUB-bancar-executar-1709)

### Adicionado
- Tipada F-P0-1 bandeja `F-P0_bandeja_bateria_SRC-cip1-TAB-400-730.jpg` (196594, Drive `1kp2ky01vPcJEXSa_YLsu9ZHBW1IylHka`) no player + badge soft
- Guarda pytest: bytes exactos; Drive ID fora do miolo; massa F-P0-5 continua GAP

### Alterado
- Slot antigo `1qgrDeJIZ…` não entra. Sem YouTube / Hotmart / domínio. Merge = Founder

---

## [Unreleased] - GEN-F Fusca gênese e-book unpublished (HUB-ebook-fusca-genesis-1709)

### Adicionado
- `docs/propostas/COM-PDF-GEN-F-fusca/`: 1º e-book digital GEN-F (HTML+print CSS+PDF), caps GEN-F1…F5, Gold v1.1, UNPUBLISHED / noindex
- Tipadas byte-exact: H1 KdF+1946 · Cap.2 AUR/cocc · N0 caixa 8/12 + dínamo/alt. Gaps família/Anchieta = HOLD textual
- Guarda `tests/test_com_pdf_gen_f.py` (5 caps · cânon 1968/1996 · sem R$/Hotmart · bytes exactos)

### Alterado
- Camada gênese cultural (≠ N0 elétrico · ≠ Cap.2 tinware sozinho). TEC cânon PASS. ACE inventário. Hotmart STOP. Sem site até OK Founder

---

## [Unreleased] - Cap.2 / Fusca F-P0-1…6 player unpublished (HUB-bancar-executar-1709)

### Adicionado
- `sites/heros-custom/aulas/cap2/`: índice F-P0-1…6 + uma página por aula com player placeholder («vídeo em elaboração · unpublished») e arco O quê → Por quê → Como → Cheque → Erro comum → Próximo
- TEC PASS no player: F-P0-2 pans (407659) · F-P0-4 fuel (747961) · F-P0-3 tinware Cap.2 AUR+cocc+prefix BD. F-P0-1/5/6 still textual (FAIL/HOLD)
- F-P0-5: N0 caixa/dínamo/alt cite only no miolo — sem tipada massa FAIL
- Narrador unpublished (persona) **Oliver** no player F-P0-1…6 e N0 A1–A6 + índices
- Guarda `tests/test_fp0_aulas_player.py`

### Alterado
- IA Aulas: sub-nav **N0 | Cap.2 / Passaporte P0**. Header **Aulas** intacto. Sem embed real / sem YouTube / sem Hotmart / sem domínio. Merge = Founder

---

## [Unreleased] - N0 A1–A6 player/páginas unpublished (HUB-videoaula-roteiros-p0-1309)

### Adicionado
- `sites/heros-custom/aulas/`: índice A1–A6 + uma página por aula com player placeholder («vídeo em elaboração · unpublished») e arco O quê → Por quê → Como → Cheque → Erro comum → Próximo
- Tipadas A3 (dínamo + alternador) e A4 (caixa 8 + 12) copiadas byte-exact do pack N0; legendas humanas
- Guarda `tests/test_n0_aulas_player.py`

### Alterado
- IA Heros Custom: link **Aulas** no header/footer (home + siblings). Sem embed real / sem YouTube / sem Hotmart / sem domínio. Merge = Founder

---

## [Unreleased] - N0 + Cap.2 tom instrutivo global unpublished (HUB-ebook-tom-instrutivo-1309)

### Adicionado
- N0: 6 aulas ACE (Energia zero → Multímetro parado) com arco COM o quê → por quê → como → cheque → erro comum → próximo
- Cap.2: Blocos A–D (Type 1 · prefixo · fluxo ar/óleo · checklist motor) no mesmo arco
- Guardas pytest de tom (sem R$/NAP/OS/Path/Staff no miolo; legendas humanas sem Drive ID)

### Alterado
- Framing N0 + Cap.2: aluno global («você»), legendas humanas, «duas OS» → dois serviços, próximo sem código interno
- Tipadas byte-exact intactas. Quiz anti-spoiler + write+3Q + mito intactos. Sem site / sem publish / sem Hotmart
- COM soft OK PR#27: quiz N0 sem «valor de OS»; Cap.2 opção sem «padrão OS»; legendas sem «Acervo»

---

## [Unreleased] - HA-PART P0 catalog slots unpublished (Heros Custom)

### Adicionado
- `sites/heros-custom/pecas/`: 10 tipadas elétricas ACE Mestra (bobina · distrib · tampa · cabos · WR8AC · regulador · arranque · chave · B+ · malha). Soft visível em 0002 / 0031. Sem Loja no HTML
- Guarda `tests/test_ha_part_p0_catalog.py` (bytes exactos + noindex + bans de Loja)

### Alterado
- IA + Peças (index + siblings). Sem publish / sem domínio / sem Hotmart. preço Loja = VEN+Founder depois

---

## [Unreleased] - Cap.2 Interativo P1 write-line + 3 perguntas abertas (unpublished)

### Adicionado
- Cap.2 §5 ponte / Motor: linha em branco N0 (`.write`) — `Aponte no bay: prefixo no bloco · ventoinha/correia · 1 lata que fecha o fluxo · aletas visíveis.`
- 3 perguntas abertas (1 frase) após a tabela «Ponte para a bancada», cada uma com `.write`. Fora da zona do quiz. Sem Ω / torque / PN inventado

### Alterado
- `print.css`: `.write` + `.qblock` (padrão N0). Guarda pytest leve. Sem site / sem publish / sem Hotmart. T1 only
- TEC soft (didático PASS): torque **não** entra no miolo; elétrica continua ponte N0 (não prova Cap.2); write+3Q = identificação/critério (prefixo · bay · lata · aletas · óleo térmico)

---

## [Unreleased] - Heros Custom MVP landing agendamento + clube + vagas (unpublished)

### Adicionado
- `sites/heros-custom/`: landing MVP (Início) com hero de agendamento, cinco CTAs, jornada Agendar → Vistoria → Execução → Entrega, secção Clube & curadoria e formulário estático WhatsApp/`mailto:`
- Hub Serviços alinhado às cinco portas; Como com Notion OS + Passaporte (sem Trello ERP, sem NF automática, sem portal 2026)
- Guarda pytest ENT `tests/test_heros_custom_site.py` (5 CTAs, NAP 439, WhatsApp 99187-8091, Gold `#C9A227`, sem vagas livres inventadas, sem publish / n8n Active / Hotmart)

### Alterado
- Spec `docs/sites/heros-custom.md` e README da pasta: Gold v1.1, NAP Rua Olímio Monteiro Soares 439, Fanny, Curitiba. Sem publish / sem domínio / Founder OK required to go live. Branch separado do Cap.2 tinware

---

## [Unreleased] - Cap.2 tinware 1965AVI face terciária P1 (unpublished)

### Adicionado
- Cap.2 §7 face terciária opcional: `Cap2_P0_tinware_1965AVI_SRC-commons.jpg` (409825, Drive `19ynmIA_YGOpj83VNV4ngahL6QGgKYSnH`, Commons AVI2387). Dupla carburação pode ser aftermarket. **Não** promove sobre AUR1500 + Coccinelle

### Alterado
- P0 primário continua AUR1500 + Coccinelle. Sem `*30PS*`. Sem site / sem publish / sem Hotmart

---

## [Unreleased] - Cap.2 tinware AUR1500 + Coccinelle (unpublished)

### Adicionado
- Cap.2 §7 tinware-completo: `Cap2_P0_tinware_AUR1500_SRC-commons.jpg` (483449, Drive `1W9m0-CSUoeyLqDVafsEclQTNlUjV_qJZ`, Commons AUR 131F) + `Cap2_P0_tinware_coccinelle_SRC-commons.jpg` (1111977, Drive `1RJYn4YwIQmqERYNkpN8QMPVYu6LJYt1M`, Commons Coccinelle beige)
- Guarda pytest: tamanhos exactos; `Cap2_engineBay` permanece (não é DUP); sem `*30PS*` / `1Cmt8` em `assets/`

### Alterado
- Stamp B = AUSENTE (não inventar). Prefixo BD + bay intactos. Sem site / sem publish / sem Hotmart

---

## [Unreleased] - TEC P1 N0 anti-spoiler + mini-trilha + Cap.2 mito (unpublished)

### Adicionado
- N0: mini-trilha no topo (`A1…A6 ☐☐☐☐☐☐ · Quiz ☐ · Checklist 0/7`) e bloco Progresso A1–A6 (ordem D1 + fronteira N0/M1)
- N0 P1.1: Quiz D1 letras remapeadas `1A · 2B · 3C · 4A · 5B · 6C · 7A · 8B · 9C · 10A`; `#gabarito-d1` em secção própria com `break-before: page`
- Cap.2: tabela Mito × correção (6 linhas) + par P0 SSOT `Cap2_P0_prefixBD_*` (label BD): crop 241948 · `1EPi6wjWdL1lYai71eafFt8xQ7eD6NDqc`; fanbelt 708229 · `1jmhGbNjFbjrm5UpbaEZWXd1UwiLHEB7r`. Sem stamp A.

### Alterado
- Guarda pytest N0 + Cap.2. Sem site / sem publish / sem Hotmart. Sem stamp A

---

## [Unreleased] - N0 A.8 Drive dinam+alt contrast (unpublished)

### Adicionado
- N0 §8 / A.8 par Drive: `assets/N0_A8_dinam_SRC-heritagestocks.jpg` (443360, Drive `1a_L6-bgoABwfW8VTeRfCA7nMg6zhUq_i`) + `assets/N0_A8_alt_SRC-appletreekit.jpg` (141153, Drive `1NQx1Ef7yG5O-uoU8JRjnc1RFfS3wChAi`)
- Contraste visual primário = dínamo vs alternador (nunca dínamo sozinho). Cites Acervo VIS: `113903021C` (heritagestocks) · `55A kit` (appletreekit)
- Drive IDs + cites em HTML / README / `SOURCES.md` (N0 + `docs/acervo/vis-tipadas/SOURCES.md`)
- Guarda pytest: ambos ≥100 KB e tamanhos exactos; HTML/README/SOURCES embutem os dois paths + IDs + cites

### Alterado
- Commons GenAlt (`N0_A8_engineGenAlt_SRC-commons.jpg`) fica secundário / cite — não é o par de contraste
- Sem site / sem publish / sem Hotmart

---

## [Unreleased] - N0 caixa 8 pólos appletree (unpublished)

### Adicionado
- N0 §8 slot «caixa 8 pólos»: `assets/N0_caixa8_fuseBox8polos_SRC-appletree.jpg` (129434 bytes, Drive `1K2IIqdAtPPysoloSFJcmfuv43zr_AlqK`, cite appletreeauto 61–66 (Acervo) — não CIP1)
- Guarda pytest: caixa 8 + caixa 12 ≥100 KB; GenAlt A.8 intacto; sem `N0_caixa8_fuseBox8polos_SRC-cip1` / getriebe / explosionsmodell

---

## [Unreleased] - VIS tipadas H1 / VIS-G1 + M6_T (unpublished)

### Adicionado
- `docs/acervo/vis-tipadas/`: três JPEGs Commons SRC ≥100 KB (H1×2 gênese + M6 tronco T único)
- H1a `H1_VW_Beetle_1946` COM crop: placa coberta COM/TEC gate (519 609 B, md5 `52cd6014…`); H1b/M6 intactos
- `SOURCES.md` + `README.md` com mapa VIS-G1/H1×2 + M6_T, Drive IDs e índice VIS
- Guarda `tests/test_vis_tipadas_h1_m6.py` (existência + ≥100000; DUPs/HenryFord fora; ficha N0-H1 Era B1 sem `<img>` / sem VIS-G1; §8 N0 pode ter caixa/GenAlt)
- Pacote separado de Cap.2 / N0 A.8. Não publicar

---

## [Unreleased] - N0 caixa 12 pólos CIP1 505 M (unpublished)

### Adicionado
- N0 §8 slot «caixa 12 pólos»: `assets/N0_caixa12_fuseBox12polos_SRC-cip1-505M.jpg` (239795 bytes, Drive `12Xtkudi1r-gjmKmy1QTk9pjjmMTyZZtx`, cite cip1 111 937 505 M)
- Guarda pytest: caixa 12 preenchida ≥100 KB; GenAlt A.8 intacto; sem getriebe/explosionsmodell

### Alterado
- H1–H3 e Camada B continuam AUSENTE. Sem publish.

---

## [Unreleased] - Commons tipadas Cap.2 tinware + N0 A.8 (unpublished)

### Adicionado
- Cap.2 §7 slot «Tinware completo (didático)»: `assets/Cap2_engineBay_SRC-commons.jpg` (193513 bytes, Drive `1eQ_Oev74l_kmD_JLftGdVSBc9uFsboE2`, cite Commons SRC)
- N0 §8 slot A.8 geração / dínamo vs alternador: `assets/N0_A8_engineGenAlt_SRC-commons.jpg` (195262 bytes, Drive `1GkcWznQxbPZkzuK9yl3hQwBygBSHTvKv`, cite Commons SRC)
- Guardas pytest: slot preenchido + `<img>` + ficheiro ≥100 KB; demais slots AUSENTE; sem DUP `Cap2_engine1962` / `M6_T_engineBayTin`

### Alterado
- READMEs dos dois pacotes: unpublished + Drive IDs; `<img>` só na tipada Commons
- Demais slots (prefixo bloco, ventoinha, caixa 8 vs 12, tinware incompleto, H1–H3, Camada B) continuam AUSENTE
- Sem publish / sem site / sem NAP-Zap no CTA didático

---

## [Unreleased] - COM-PDF-CAP2-motor Cap. 2 boxer a ar (unpublished)

### Adicionado
- `docs/propostas/COM-PDF-CAP2-motor/`: pacote HTML+print CSS+PDF do Cap. 2 — Anatomia do motor boxer a ar (Type 1, rascunho 0.2)
- Miolo Acervo §§1–5, checklist Aprendiz 1–8 ☐, quiz «nomeie a peça» 10Q (gabarito só no fim), ponte N0 (item 9)
- Guarda em `tests/test_com_pdf_cap2.py` (Gold v1.1, sem Theodoro/Herculid/ISBN/NAP/WhatsApp/preço, sem ✅ nas opções)
- Pacote separado do COM-PDF-APR-N0. Não publicar / sem site até OK Founder

---

## [Unreleased] - COM-PDF-APR-N0 Aprendiz (unpublished)

### Adicionado
- `docs/propostas/COM-PDF-APR-N0/`: pacote HTML+print CSS+PDF do curso inicial elétrica simples (N0) Type 1
- Camada A completa (6 aulas, A1–A6, §10, Quiz D1 placeholder, checklist 1–7, E1–E3, slots AUSENTE)
- Camada B esqueleto: só com Passaporte tipado; campos vazios; sem carro
- Guarda em `tests/test_com_pdf_apr_n0.py` (Gold v1.1, sem Theodoro/Diogo/CPF/Herculid, sem diagrama Type 3 de ensino)
- Não publicar / sem site até OK Founder. Aprendiz testa como aluno
- QA Aprendiz: Quiz D1 10Q + gabarito editorial embutidos; A1–A6 = texto N0 §9 exato
- COS P0: Quiz sem ✅ no corpo (gabarito só no fim); checklist ☐; linhas A1–A6; CTA hold COM (sem telefone)
- CTA miolo: Próximo: M1 chicote — ou agendar diagnóstico (sem NAP/WhatsApp); slots A.8 hold Founder/Ops; ○ vazia A/B/C

---

## [Unreleased] - Audit Drive OS-34 + IDs (unpublished)

### Adicionado
- `config/drive_ids.json`: árvore OS-34 (`root` / `02_Fotos` / `00_Antes` / `00_Cliente_envia`) + catálogo de tipagem + caixa ~2.8 MB. Twin partilha pasta. Sem secrets
- `scripts/drive_evidence_audit.py` + `tests/test_drive_evidence_audit.py`: portão stub (≤100000) vs solid, manifesto `--manifest`, gaps de tipagem; exit ≠ 0 se houver stub. Dry-only, sem Drive live
- `docs/mcp-drive-allowlist.md`: bots podem `search` / `get_file_metadata`; `create_file` de imagem/vídeo proibido; Path A manual / Path B resumable

### Alterado
- `config/notion_ids.json`: fetched_at 2026-09-04; páginas COMECE AQUI; DBs Passaporte cabeça/linhas; twin HC-2026-025=ICE / OS-34=comercial / Drive partilhado; write=false em OS/CRM/Clientes/Passaporte; Fila Editorial write=false runner_only
- `MEMORY.md` e `docs/propostas/COM-PDF-02-theodoro/README.md`: `00_Antes` tem 17 solid + caixa ~2.8 MB (2026-09-04); embed PDF continua HOLD; MCP `create_file` continua banido. HTML da proposta sem `<img>`

---

## [Unreleased] - Upload Drive binário ≥100 KB (unpublished)

### Adicionado
- `docs/drive-binary-upload.md`: SSOT para Operações / Entrega / Comunicação — **proibido** MCP Drive `create_file` / base64 em foto ou vídeo de evidência (G-FOTO / Passaporte / Antes)
- Aceite só ficheiro com `size` > 100 000 bytes (metadado Drive). Path A = drop manual do Ricardo em OS-34 `00_Antes`; Path B = script resumable
- `scripts/drive_resumable_upload.py`: upload Drive **resumable** (não MCP); recusa local ≤100 KB; `--dry-run` sem API; lixeira se o remoto for stub
- `tests/test_drive_resumable_upload.py`: portão de tamanho sem Drive live
- Sem n8n Active, sem publish, sem secrets no git. COM-PDF-02 continua à espera do drop real

---

## [Unreleased] - COM-PDF-02 Theodoro (unpublished, texto)

### Adicionado
- `docs/propostas/COM-PDF-02-theodoro/`: proposta HTML+print CSS da Heros Custom para Variant AIW3138
- Primeira passagem **só texto**; slots fotográficos AUSENTE; não enviar ao cliente; não implantar
- Pacotes travados A R$ 1.850 / B R$ 4.200; tabela F0–F8 como previsão de bancada
- Guarda em `tests/test_com_pdf_02.py` (sem CPF, Notion URL, IG, n8n, Type 1, `<img>`)
- COM-ALIGN-01: `print.css` travado em Gold v1.1 (`#C9A227` / `#0D0D0D` / `#1A1A1A` / `#F5F0E6`)

---

## [3.3.1] - 2026-09-03 - Canon guard no runner editorial

### Adicionado
- `dashboard/editorial_canon.py`: recusa mito (12 V=1967, 12 V≠alternador, fim BR=2003, Anchieta com data trocada) e figura inventada (ex.: “2 milhões”)
- Aprovar (e o dry-run planejado) bloqueia card fora do canon; volumes cravados: Ipiranga CKD 2.268, Itamar 47.700
- `docs/editorial-runner.md` descreve o runner de `main` (`python -m dashboard.editorial_runner`): Aprovar nunca publica, Publicado só do Ricardo, sem n8n/IG/PDF/site

---

## [3.3.0] - 2026-08-27 - Runner editorial (Editora × Produtora)

### Adicionado
- Runner dry-run `python -m dashboard.editorial_runner` para a Fila Editorial (Heros Editora × Produtora)
- Máquina de status: Rascunho / Aguardando OK → Aprovado; Recusar → Recusado
- **Aprovar ≠ publicar:** o runner recusa Status=Publicado, não altera Canal, não dispara n8n
- `fila_editorial` em `config/notion_ids.json` com `write=false` / `runner_only=true`
- Fixtures EDI-1 (kit Datar) e EDI-2 (reel Anchieta) para CI sem Notion live

---

## [3.2.0] - 2026-08-26 - Painel Founder (Heros Custom)

### Adicionado
- Painel Founder local (`python -m dashboard.app`) com pulso Notion e botões Aprovar / Avançar / Recusar / Adiar
- Máquina de status alinhada ao schema vivo da Fila Founder
- Dry-run padrão; escrita só com `NOTION_TOKEN` + `CONFIRM=1` ou confirmação na UI
- Aprovar nunca dispara n8n; Avançar só dispara webhook se `N8N_AVANCAR_ENABLED=1`
- `config/notion_ids.json` com IDs canônicos (CRM 6157d36b…, OS e1a7d36b…, sem Leads 43b3f514)
- Testes em `tests/` e workflow `founder_panel_tests.yml`

---

## [3.1.0] - 2026-06-29 - Aprimoramentos de Tratamento de Erros

### ✨ Adicionado
- ✅ Exit code handling no step de validação
- ✅ Captura completa de logs de execução
- ✅ Validação prévia de arquivos necessários
- ✅ Timestamps em toda execução
- ✅ Timeout global (15 minutos) para o job
- ✅ Verificação de dependências instaladas
- ✅ Sumário expandido com links úteis
- ✅ Melhor contexto nos emails de notificação

### 🐛 Corrigido
- ✅ Script Python falhando silenciosamente
- ✅ Falta de logs de erro capturados
- ✅ Emails sem contexto suficiente
- ✅ Erro de digitação em README.md ("guardama" → "guardam")
- ✅ Falta de validação de arquivos antes da execução

### 🔧 Melhorado
- ✅ Melhor tratamento de exceções
- ✅ Logs mais detalhados e estruturados
- ✅ Emails com informações mais completas
- ✅ Sumário do workflow com mais contexto
- ✅ Step de instalação de deps com verificação

### 📋 Técnico
- Adicionado `timeout-minutes: 15` ao job
- Adicionado `if-no-files-found: warn` ao upload de artefatos
- Adicionado validação de arquivos em novo step
- Melhorado script de extração de status com tratamento de arquivo faltante
- Expandido sumário do GitHub com links e detalhes

---

## [3.0.0] - 2026-06-29 - Versão Final (v3 Production Ready)

### ✨ Adicionado
- ✅ Workflow GitHub Actions v3 completo
- ✅ Validação automática semanal (domingo 22:00 UTC)
- ✅ Notificações condicionais por email (WARNING/FAIL)
- ✅ Sincronização com Notion Database
- ✅ Geração de relatórios JSON + Markdown
- ✅ Debug steps para troubleshooting
- ✅ Verificação de secrets
- ✅ Upload de artefatos (30 dias)
- ✅ Template JSON com dados de teste
- ✅ Documentação completa (3 documentos)

### 📚 Documentação
- ✅ README.md - Visão geral e quick start
- ✅ SETUP_GUIDE.md - Passo a passo de configuração
- ✅ WORKFLOW_DOCUMENTATION.md - Documentação técnica
- ✅ CHANGELOG.md - Este arquivo

### 🔐 Segurança
- ✅ Secrets encriptados do GitHub
- ✅ Nenhuma credencial no código
- ✅ Masking automático de secrets em logs
- ✅ Validação de integridade de dados

### ⚡ Performance
- ✅ Cache de pip para otimização
- ✅ Python 3.11 para performance
- ✅ Execução em ~3-4 minutos

---

## [2.0.0] - Data anterior (Versão anterior)

- Versão anterior do sistema

---

## Contribuindo

Para relatar bugs ou sugerir melhorias:

1. Abra uma [Issue](https://github.com/ricardofidalgocwb/fidalgo-hub/issues)
2. Descreva claramente o problema
3. Forneça exemplos se possível

---

## Versionamento

Este projeto segue [Semantic Versioning](https://semver.org/lang/pt-BR/):

- **MAJOR**: Mudanças incompatíveis (ex: v2.0.0 → v3.0.0)
- **MINOR**: Novas funcionalidades compatíveis (ex: v3.0.0 → v3.1.0)
- **PATCH**: Correções de bugs (ex: v3.1.0 → v3.1.1)

---

**Última atualização:** 2026-06-29  
**Versão atual:** 3.1.0  
**Status:** ✅ Production Ready
