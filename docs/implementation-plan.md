# Plano de Implementação — Frame Deck (MVP)

Este plano consolida todas as decisões técnicas e de produto do **Frame Deck**, um **MVP mínimo de versionamento visual para HQ e multimédia, testável com equipa real, a custo financeiro zero ($0)**, desenhado com contratos limpos para evoluir depois para um produto comercial (incluindo futuro cliente desktop e integração/ponte Git).

---

## 1. Decisões Arquiteturais (ADRs)

| ID | Decisão | Justificação e Impacto |
|---|---|---|
| **ADR-01** | **Sem Git no MVP — Motor Próprio Imutável (CAS + PostgreSQL)** | Elimina instalação local, conflitos de binários, *detached HEAD* e o teto de 10 GiB/mês de tráfego do Git LFS gratuito. Todo binário é imutável e endereçado por **SHA-256** (`objects/<sha256>`), mantendo compatibilidade estrutural futura com Git LFS e cliente Desktop (Tauri). |
| **ADR-02** | **Web App Primeiro (React + TypeScript)** | Zero fricção para os amigos testarem no primeiro dia. O cliente Desktop com sincronização automática de pastas entra na Fase 2, consumindo exatamente a mesma API. |
| **ADR-03** | **Processamento de Preview no Browser (Zero Compute na Nuvem)** | Um *Web Worker* no browser calcula o hash **SHA-256** em *chunks* e tenta extrair a imagem achatada de ficheiros `.psd` com `ag-psd` (`skipLayerImageData: true`) -> gera `preview.webp` via `OffscreenCanvas`. Se o `.psd` não tiver imagem composta embutida, a UI ativa o *fallback* manual para anexar um `.png`. O backend nunca gasta RAM/CPU a processar imagens. |
| **ADR-04** | **Transferência Direta Browser <-> Cloudflare R2 (Presigned URLs)** | O backend FastAPI apenas autentica, valida metadados e assina URLs temporários S3-compatíveis. Os ficheiros pesados (até 150 MB no MVP) nunca passam pelo servidor FastAPI, mantendo o backend levíssimo e com **$0 de *egress*** no Cloudflare R2. |
| **ADR-05** | **FastAPI + Pydantic + Neon PostgreSQL** | FastAPI fornece contratos fortemente tipados e OpenAPI automático; Neon fornece PostgreSQL SQL padrão (1 GB grátis) com *scale-to-zero* e retoma em milissegundos. |
| **ADR-06** | **Auth Próprio Seguro + Proxy First-Party ($0)** | **Access JWT `HS256` curto (15 min)** apenas em memória no React + **Refresh Token opaco (14 dias)** em Cookie `HttpOnly; Secure; SameSite=Lax` com rotação e *Reuse Detection* na DB. Um proxy leve no Cloudflare Pages (`/api/*` -> Render) mantém os cookies **100% *first-party*** sem comprar domínio. Registo fechado por convite e reset de senha via link temporário (sem provedor de email/SMTP no MVP). |

---

## 2. Requisitos Funcionais do Protótipo (RF-01 a RF-24) e Non-Goals

Mapeamento exato do que o primeiro protótipo do **Frame Deck** **faz** (com critérios objetivos de validação) e do que fica **explicitamente fora** para manter o escopo previsível.

### A. Acesso, Contas e Projetos
| ID | Requisito Funcional | Critério de Aceitação Mínimo |
|---|---|---|
| **RF-01** | **Bootstrap do 1º Admin** | Quando a base de dados não tem utilizadores, o 1º utilizador é criado via `/auth/bootstrap` com `X-Bootstrap-Secret`, recebendo `is_system_admin = true`. Depois disso o endpoint fica permanentemente desativado (`404`). |
| **RF-02** | **Registo Fechado por Convite** | Novos utilizadores só conseguem criar conta com um `invite_token` válido; ao registarem-se entram automaticamente no projeto como `member`. |
| **RF-03** | **Login, Renovação Silenciosa e Logout** | Login por email + senha (Argon2id) emite Access JWT (15 min, memória) + Refresh Token (14 dias, Cookie `HttpOnly`). Renovação automática em background ao expirar e opção de **"Sair"** ou **"Sair de todos os dispositivos"**. |
| **RF-04** | **Reset de Senha sem Email ($0)** | O `is_system_admin` pode gerar um link temporário de uso único (15 min) para qualquer utilizador redefinir a senha; a conclusão revoga todas as sessões ativas da conta. |
| **RF-05** | **Gestão de Projetos, Convites e Etapas** | O `owner` cria/edita projetos, gera links de convite (com expiração e limite de usos) e personaliza as **etapas do pipeline** (`workflow_stages`). Template padrão ao criar projeto: **`Rascunho` -> `Line / Estrutura` -> `Finalização` -> `Aprovado`**. |

### B. Organização, Storyboard e Leitura
| ID | Requisito Funcional | Critério de Aceitação Mínimo |
|---|---|---|
| **RF-06** | **Gestão de Coleções (Capítulos/Pastas)** | Membros podem criar e renomear coleções dentro do projeto (ex: "Capítulo 01", "Capas"). Apenas o `owner` pode apagar uma coleção (com modal de confirmação). |
| **RF-07** | **Criação de Páginas/Assets (Individual e em Lote)** | Membros podem criar 1 asset individual ou **arrastar múltiplos ficheiros (`.png`/`.psd`) de uma vez** para uma coleção — criando automaticamente N assets em ordem alfabética com a respetiva `v1`. |
| **RF-08** | **Grelha de Storyboard** | Exibe todas as páginas da coleção em sequência com miniatura (`preview.webp`), nome, badge colorido da etapa atual, número da versão (`v3`), avatar de trava ativa (se houver) e contagem de comentários abertos. |
| **RF-09** | **Modo Leitura Contínua** | Permite ler a coleção inteira sem sair do Frame Deck em modo **scroll vertical (Webtoon)** ou **navegação rápida página-a-página**, avaliando ritmo e continuidade do capítulo. |
| **RF-10** | **Reordenação e Movimentação** | Membros podem reordenar páginas na coleção via **drag-and-drop** (persistência atómica) e **mover uma página** de uma coleção para outra (ex: de "Rascunhos" para "Capítulo 01"). |
| **RF-11** | **Filtros Rápidos, Busca e Links Diretos** | Na vista do projeto/coleção, filtrar por **etapa**, **"com comentários abertos"** ou **"travados"**, buscar por nome do asset e copiar um **link direto** para qualquer página, versão ou comentário (para colar no Discord). |

### C. Upload Inteligente, Versionamento e Armazenamento
| ID | Requisito Funcional | Critério de Aceitação Mínimo |
|---|---|---|
| **RF-12** | **Upload Híbrido Inteligente (`.psd` + `.png`)** | No browser (`mediaWorker`), ao arrastar um `.psd`, o sistema tenta extrair automaticamente `preview.webp` via `ag-psd`; se falhar, solicita upload manual de `.png` como preview. Aceita também upload de `.png`/`.jpg`/`.webp` direto (sem `.psd`) com limite configurável (padrão 150 MB). |
| **RF-13** | **Publicação de Nova Versão (`v+1`) com Deduplicação** | Publicar nova versão calcula SHA-256 no browser; se o objeto já existir no R2, salta o upload. Regista `changelog` opcional, dimensões `(width, height)`, atualiza `current_version_id` e liberta a trava se solicitado. |
| **RF-14** | **Download do Ficheiro-Fonte Editável** | Botão dedicado **"Baixar fonte (`.psd`/`.png`)"** em qualquer versão que tenha `source_sha256`, servindo via Presigned GET URL com nome original (`Content-Disposition: attachment`). |
| **RF-15** | **Restaurar Versão Antiga** | Em qualquer versão anterior (ex: `v2`), o botão **"Restaurar como nova versão"** cria uma nova `v+1` imutável reutilizando os mesmos `preview_sha256` e `source_sha256` (zero upload extra, zero duplicação no R2). |
| **RF-16** | **Controlo de Cota e Limpeza de `.psd` Antigos** | Barra de espaço usado no projeto (`X MB / 10 GB`). Membros/`owner` podem acionar **"Limpar fonte `.psd`"** em versões antigas (não-atuais), preservando o `preview.webp` no histórico e apagando o blob do R2 se `refcount == 0`. |

### D. Visualizador, Comparador e Feedback Visual
| ID | Requisito Funcional | Critério de Aceitação Mínimo |
|---|---|---|
| **RF-17** | **Visualizador com Zoom/Pan e Metadados** | Zoom (*fit*, 100%, *scroll*) e *Pan* (arrastar) suaves sobre a página, acompanhados por um **cartão de metadados da versão** (resolução em px, tamanho do `.psd`, autor, data e `changelog`). |
| **RF-18** | **Comparador Visual (3 Modos)** | Selecionar quaisquer duas versões (`vA` vs `vB`) e alternar entre **Slider Antes/Depois** (cortina horizontal), **Onion Skin** (opacidade 0–100%) e **Lado a Lado**, mantendo **Zoom e Pan sincronizados** entre ambas. |
| **RF-19** | **Comentários com Pino `(x, y)` e Threads** | Clicar em qualquer ponto da imagem cria um pino posicionado (coordenadas normalizadas `0.0–1.0`) ligado àquela versão exata, com suporte a respostas em thread, edição/exclusão pelo próprio autor e botão **"Marcar como resolvido"**. |
| **RF-20** | **Aviso de Comentários Pendentes da Versão Anterior** | Os comentários permanecem presos à versão em que foram criados; ao abrir a nova versão (`v3`), exibe um aviso discreto (*"X comentários abertos na v2"*) com link de 1 clique para ver/comparar. |

### E. Colaboração, Permissões, Partilha e Responsividade
| ID | Requisito Funcional | Critério de Aceitação Mínimo |
|---|---|---|
| **RF-21** | **Trava Suave (*Check-out* Manual) e Mudança de Etapa** | Qualquer membro pode clicar em **"Pegar para editar"** (exibindo aviso visual com nome/nota para a equipa) e libertar manualmente ou ao publicar nova versão, além de alterar a etapa do asset entre as `workflow_stages` do projeto. |
| **RF-22** | **Exclusão Segura de Assets e Coleções** | Apenas o `owner` pode apagar Coleções e Assets (com confirmação explícita); a exclusão remove do R2 quaisquer blobs que fiquem com `refcount == 0`. |
| **RF-23** | **Link Público Somente-Leitura** | O `owner` pode gerar/revogar links públicos (`/s/:token`) para uma página, coleção ou projeto inteiro — permitindo visualização e leitura sem login, **sem expor downloads de `.psd` editáveis**. |
| **RF-24** | **Experiência Responsiva (Desktop-first + Revisão Mobile)** | Criação/gestão de projetos e uploads de `.psd` otimizados para Desktop; **Visualizador, Modo Leitura, Comentários com Pinos e Link Público** totalmente responsivos para revisão no telemóvel. |

### Fora do Escopo do 1º Protótipo (*Non-Goals* Explícitos)
Para manter a entrega rápida e previsível, o protótipo **não inclui**:
* Integração ou sincronização com **Git / Git LFS** nem **App Desktop** (ficam para a Fase 2).
* Login social (**OAuth Google/Discord**) ou envio automático de **emails/SMTP**.
* Desenho livre / rabiscos por cima da imagem (***redlining***).
* Suporte a **vídeo, áudio, RAW fotográfico, `.clip` nativo ou `.kra` nativo** (apenas `.psd` + `.png`/`.jpg`/`.webp`).
* **Lixeira (*soft-delete*)** ou **sino de notificações / feed de atividade** dentro da app (coordenação feita colando links diretos no Discord).

---

## 3. Arquitetura de Alto Nível e Fluxo de Upload

```mermaid
flowchart LR
    subgraph Browser["Frontend Web (React + TS)"]
        UI["UI / Comparador / Pinos (Access JWT em memoria)"]
        Worker["Web Worker (SHA-256 + ag-psd para WebP)"]
    end

    subgraph Edge["Cloudflare Pages (Mesmo Dominio)"]
        Proxy["Pages Function Proxy (/api/* para Render, Cookies First-Party)"]
    end

    subgraph Backend["Backend (FastAPI + Pydantic no Render Free)"]
        API["REST API + Auth JWT/Refresh"]
        Signer["S3 Presigned URL Signer (boto3)"]
    end

    subgraph Cloud["Armazenamento $0"]
        Neon[("Neon PostgreSQL (Metadados, Locks, Pinos, Sessoes - 1 GB gratis)")]
        R2[("Cloudflare R2 (objects/sha256 - 10 GB gratis, $0 egress)")]
    end

    UI --> Worker
    UI -->|"1. JSON + Cookie HttpOnly (Same-Origin)"| Proxy
    Proxy -->|"Encaminha /api/*"| API
    API <--> Neon
    API --> Signer
    UI -->|"2. PUT/GET direto (Presigned URL)"| R2
    API -.->|"3. HEAD Object (Validacao)"| R2
```

### Fluxo de Publicação de Nova Versão (Deduplicado e Seguro)

```mermaid
sequenceDiagram
    participant U as Browser (React + Worker)
    participant A as FastAPI
    participant D as Neon Postgres
    participant S as Cloudflare R2

    U->>U: Le .psd/.png, gera preview.webp e calcula SHA-256(preview) e SHA-256(source)
    U->>A: POST /uploads/presign (sha256, size_bytes, mime_type)
    A->>D: Verifica se sha256 ja existe com status='uploaded'
    alt Objeto ja existe (Deduplicacao)
        A-->>U: 200 already_exists = true
    else Novo objeto
        A->>D: Regista storage_objects (status='pending')
        A-->>U: 200 already_exists = false, put_url, required_headers
        U->>S: PUT put_url (binario direto para R2 com Content-Length e ChecksumSHA256)
        S-->>U: 200 OK
    end
    U->>A: POST /assets/{id}/versions (preview_sha256, source_sha256, width, height, changelog)
    A->>S: HEAD objects/sha256 (confirma chegada e tamanho real)
    A->>D: Transacao: marca storage_objects='uploaded', cria asset_version (v+1), atualiza current_version_id e liberta lock
    A-->>U: 201 Created (AssetVersionResponse)
```

---

## 4. Modelo Mínimo de Entidades (PostgreSQL / SQLModel)

Desenhado com **12 tabelas enxutas**, normalizadas e sem gordura (10 de domínio + 2 de segurança de sessão/reset):

```mermaid
erDiagram
    users ||--o{ refresh_tokens : holds
    users ||--o{ password_reset_tokens : resets
    users ||--o{ projects : owns
    users ||--o{ project_members : belongs
    projects ||--o{ project_members : has
    projects ||--o{ project_invites : generates
    projects ||--o{ collections : contains
    projects ||--o{ share_links : exposes
    collections ||--o{ assets : contains
    assets ||--o{ asset_versions : tracks
    storage_objects ||--o{ asset_versions : preview_sha256
    storage_objects ||--o{ asset_versions : source_sha256
    asset_versions ||--o{ comments : receives
    comments ||--o{ comments : replies
```

### Definição das Tabelas e Campos Mínimos

1. **`users`**
   * `id` (`UUID`, PK), `email` (`TEXT`, unique — sempre normalizado em *lowercase/trim*), `display_name` (`TEXT`), `password_hash` (`TEXT`, Argon2id — passará a `nullable` na Fase 2 se entrar OAuth), `is_system_admin` (`BOOLEAN`, default `false`), `failed_login_attempts` (`INT`, default `0`), `locked_until` (`TIMESTAMPTZ`, nullable), `created_at` (`TIMESTAMPTZ`).
2. **`refresh_tokens`** *(Sessões revogáveis com Rotação e Reuse Detection)*
   * `id` (`UUID`, PK), `user_id` (`UUID`, FK `users.id`), `family_id` (`UUID`, index — agrupa a cadeia de rotações de um mesmo login), `token_hash` (`VARCHAR(64)`, unique — SHA-256 do token opaco, nunca o token em texto limpo), `expires_at` (`TIMESTAMPTZ`), `revoked_at` (`TIMESTAMPTZ`, nullable), `replaced_by_id` (`UUID`, FK nullable `refresh_tokens.id`), `user_agent` (`TEXT`, nullable), `created_at` (`TIMESTAMPTZ`).
3. **`password_reset_tokens`** *(Links temporários sem SMTP)*
   * `id` (`UUID`, PK), `user_id` (`UUID`, FK `users.id`), `token_hash` (`VARCHAR(64)`, unique — SHA-256), `created_by` (`UUID`, FK `users.id`), `expires_at` (`TIMESTAMPTZ` — 15 min), `used_at` (`TIMESTAMPTZ`, nullable), `created_at` (`TIMESTAMPTZ`).
4. **`projects`**
   * `id` (`UUID`, PK), `name` (`TEXT`), `slug` (`TEXT`, unique), `description` (`TEXT`, nullable), `owner_id` (`UUID`, FK `users.id`), `max_file_size_bytes` (`BIGINT`, default `157286400` = 150 MB), `workflow_stages` (`JSONB`, default `[{"key": "draft", "label": "Rascunho", "color": "#94a3b8"}, {"key": "line", "label": "Line / Estrutura", "color": "#38bdf8"}, {"key": "final", "label": "Finalização", "color": "#f59e0b"}, {"key": "approved", "label": "Aprovado", "color": "#22c55e"}]`), `created_at` (`TIMESTAMPTZ`).
5. **`project_members`**
   * `project_id` (`UUID`, FK), `user_id` (`UUID`, FK), `role` (`TEXT`: `'owner' | 'member'`), `joined_at` (`TIMESTAMPTZ`). PK composta `(project_id, user_id)`.
6. **`project_invites`**
   * `id` (`UUID`, PK), `project_id` (`UUID`, FK), `token` (`TEXT`, unique, URL-safe 32 bytes), `created_by` (`UUID`, FK), `expires_at` (`TIMESTAMPTZ`), `max_uses` (`INT`, nullable), `uses_count` (`INT`, default `0`).
7. **`collections`** *(ex: "Capítulo 01", "Character Sheets", "Capas")*
   * `id` (`UUID`, PK), `project_id` (`UUID`, FK), `name` (`TEXT`), `sort_order` (`INT`, default `0`), `created_at` (`TIMESTAMPTZ`).
8. **`assets`** *(ex: "Página 01") — inclui a trava suave diretamente para evitar tabela extra*
   * `id` (`UUID`, PK), `project_id` (`UUID`, FK), `collection_id` (`UUID`, FK), `name` (`TEXT`), `sort_order` (`INT`, default `0`), `status` (`TEXT`, default `'draft'` — validado contra as chaves em `projects.workflow_stages`), `current_version_id` (`UUID`, FK nullable `asset_versions.id`), `locked_by_user_id` (`UUID`, FK nullable `users.id`), `locked_at` (`TIMESTAMPTZ`, nullable), `lock_note` (`TEXT`, nullable), `created_at`, `updated_at`.
9. **`storage_objects`** *(Registo Content-Addressable no R2)*
   * `sha256` (`VARCHAR(64)`, PK), `r2_key` (`TEXT`, unique — formato `objects/<sha256>`), `size_bytes` (`BIGINT`), `mime_type` (`TEXT`), `status` (`TEXT`: `'pending' | 'uploaded' | 'deleted'`), `created_at` (`TIMESTAMPTZ`).
10. **`asset_versions`** *(Snapshots imutáveis)*
    * `id` (`UUID`, PK), `asset_id` (`UUID`, FK), `version_number` (`INT`), `preview_sha256` (`VARCHAR(64)`, FK `storage_objects.sha256`, NOT NULL), `preview_width` (`INT`), `preview_height` (`INT`), `source_sha256` (`VARCHAR(64)`, FK nullable `storage_objects.sha256`), `source_filename` (`TEXT`, nullable), `source_pruned_at` (`TIMESTAMPTZ`, nullable), `changelog` (`TEXT`, default `''`), `created_by` (`UUID`, FK `users.id`), `created_at` (`TIMESTAMPTZ`).
    * Constraint: `UNIQUE(asset_id, version_number)`.
11. **`comments`** *(Feedback visual com pino normalizado e respostas)*
    * `id` (`UUID`, PK), `version_id` (`UUID`, FK `asset_versions.id`), `parent_id` (`UUID`, FK nullable `comments.id`), `author_id` (`UUID`, FK `users.id`), `body` (`TEXT`), `pos_x` (`FLOAT`, nullable — `0.0` a `1.0`), `pos_y` (`FLOAT`, nullable — `0.0` a `1.0`), `is_resolved` (`BOOLEAN`, default `false`), `created_at` (`TIMESTAMPTZ`).
12. **`share_links`** *(Visualização pública somente-leitura)*
    * `id` (`UUID`, PK), `token` (`TEXT`, unique), `project_id` (`UUID`, FK), `collection_id` (`UUID`, FK nullable), `asset_id` (`UUID`, FK nullable), `created_by` (`UUID`, FK), `expires_at` (`TIMESTAMPTZ`, nullable), `is_active` (`BOOLEAN`, default `true`), `created_at` (`TIMESTAMPTZ`).

> [!IMPORTANT]
> **Regra de ouro das coordenadas `(pos_x, pos_y)`:** guardar sempre valores normalizados entre `0.0` e `1.0` (ex: `pos_x = 0.425`, `pos_y = 0.610`) e usar `preview_width` / `preview_height` para fixar o *aspect ratio* do container no React. Assim, o pino fica exatamente no mesmo pixel em qualquer ecrã ou nível de zoom.

---

## 5. Autenticação e Segurança do Utilizador

Esta camada foi desenhada para ser **simples de implementar em FastAPI**, **resistente aos ataques web reais (XSS, CSRF, Brute-Force, IDOR)** e **100% gratuita ($0)** — sem depender de Redis, provedor de email ou Auth externo.

### 5.1 Modelo de Tokens (Access JWT + Refresh Opaco em Cookie HttpOnly)

| Característica | Access Token (JWT) | Refresh Token (Opaco) |
|---|---|---|
| **Formato / Algoritmo** | JWT assinado com `HS256` (`JWT_SECRET_KEY` de 256 bits) | String aleatória de 256 bits (`secrets.token_urlsafe(32)`) |
| **Validade (TTL)** | **15 minutos** | **14 dias** (com rotação a cada uso) |
| **Onde fica no cliente** | **Apenas em memória RAM** no React (variável/state) — nunca no `localStorage` | **Cookie `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth`** |
| **Onde fica no servidor** | Stateless (não guarda na DB; validado por assinatura + `exp`) | Apenas `SHA-256(token)` na tabela `refresh_tokens` |
| **Como é enviado** | Header `Authorization: Bearer <access_token>` nas rotas de negócio | Cookie automático apenas nas rotas `/api/v1/auth/refresh` e `/logout` |

* **Payload mínimo do Access JWT:**
  ```json
  {
    "sub": "<user_uuid>",
    "adm": false,
    "type": "access",
    "jti": "<token_uuid>",
    "iat": 1798300000,
    "exp": 1798300900
  }
  ```

### 5.2 Fluxo de Login, Rotação de Refresh e Deteção de Reuso (*Reuse Detection*)

```mermaid
sequenceDiagram
    participant R as React (Memoria + Cookie)
    participant P as Pages Proxy (/api/*)
    participant A as FastAPI
    participant D as Neon Postgres

    R->>P: POST /api/v1/auth/login (email, password)
    P->>A: Encaminha pedido (Same-Origin)
    A->>D: Verifica locked_until + Argon2id(password)
    A->>D: Insere refresh_token (family_id=F1, hash=SHA256(RT1))
    A-->>R: 200 access_token (15m) + user + Set-Cookie rt=RT1 (HttpOnly, SameSite=Lax)

    Note over R,A: 15 min depois, um request recebe 401 Expired
    R->>P: POST /api/v1/auth/refresh (Cookie rt=RT1)
    P->>A: Encaminha com Cookie
    A->>D: Procura SHA256(RT1) em refresh_tokens
    alt RT1 valido e ativo
        A->>D: Marca RT1 como revoked + replaced_by=RT2, cria RT2 na mesma family_id=F1
        A-->>R: 200 access_token (novo) + Set-Cookie rt=RT2
    else RT1 ja foi usado ou revogado (Sinal de Roubo)
        A->>D: Revoga TODOS os tokens da family_id=F1
        A-->>R: 401 Session Compromised + Clear-Cookie rt
    end
```

> [!TIP]
> **Single-Flight Refresh no Frontend:** No cliente HTTP do React (`src/api/client.ts`), guarda uma única `Promise` pendente para `POST /auth/refresh`. Se 4 pedidos paralelos falharem com `401` ao mesmo tempo, apenas **1** chama `/auth/refresh` e os outros 3 aguardam o novo `access_token` — evitando falsos positivos de *Reuse Detection*!

### 5.3 Políticas de Senha, Bootstrap, Convites e Reset sem Email ($0)

1. **Hashing de Senhas:** Usar **Argon2id** (`pwdlib[argon2]` em Python), com validação mínima de **10 caracteres** (sem exigir símbolos arbitrários que levam a senhas previsíveis) e normalização de email (`email.strip().lower()`).
2. **Bootstrap do 1º Admin:** `POST /api/v1/auth/bootstrap` só aceita criar o primeiro utilizador (`is_system_admin = true`) se a tabela `users` estiver vazia (`COUNT(*) == 0`) **e** o pedido incluir o header `X-Bootstrap-Secret` igual à variável de ambiente `BOOTSTRAP_SECRET`. Após criado o primeiro utilizador, o endpoint passa a devolver `404` permanentemente.
3. **Registo Fechado por Convite:** `POST /api/v1/auth/register` exige um `invite_token` válido e não expirado de `project_invites`. Numa única transação SQL, cria o utilizador, associa-o ao projeto como `member`, incrementa `uses_count` e inicia a sessão.
4. **Reset de Senha sem SMTP:** O admin chama `POST /api/v1/admin/users/{user_id}/reset-link` -> o backend gera um token opaco de 256 bits, guarda apenas `SHA-256(token)` em `password_reset_tokens` com expiração de **15 minutos**, e devolve um link único (`/reset-password?token=...`) para enviar manualmente ao amigo (Discord/WhatsApp). Quando o amigo conclui `POST /api/v1/auth/reset-password`, o backend atualiza `password_hash`, marca `used_at`, zera `failed_login_attempts` e **revoga todos os `refresh_tokens` ativos** daquela conta.

### 5.4 Checklist de Defesas contra Ataques Comuns

| Vetor de Ataque | Mitigação Concreta no MVP |
|---|---|
| **XSS (Roubo de Sessão)** | Access JWT fica só em memória (não sobrevive a scripts lendo `localStorage`); Refresh Token é inacessível a JS (`HttpOnly`); downloads de `.psd`/previews vêm do domínio isolado do R2 com `Content-Disposition: attachment` para `.psd` (bloqueia *Stored XSS*). |
| **CSRF** | Cookie de refresh é `SameSite=Lax` + *first-party* (via Cloudflare Pages Proxy) + restrito a `Path=/api/v1/auth`; validação estrita do header `Origin` nas rotas `/auth/*`; todas as rotas de negócio exigem `Authorization: Bearer` (nunca enviado automaticamente pelo browser). |
| **Brute-Force (sem Redis)** | **Camada 1 (Persistente na DB):** após **10 falhas consecutivas**, `users.locked_until = now() + 15 min` (sobrevive a reinícios do Render). **Camada 2 (Memória FastAPI):** `slowapi` por IP (`10/min` em `/auth/login`, `/register`, `/reset-password`; `30/min` em `/uploads/presign`). **Camada 3 (Borda):** regras gratuitas de WAF/Rate Limit no Cloudflare Pages. |
| **Enumeração de Contas & Timing Attacks** | `POST /auth/login` devolve sempre erro genérico `401 Invalid email or password` (mesmo quando o email não existe ou está bloqueado) e executa verificação Argon2id *dummy* quando o email não existe para igualar o tempo de resposta. |
| **IDOR (Acesso a Projetos Alheios)** | Dependências FastAPI reutilizáveis `require_project_member(project_id)` e `require_project_owner(project_id)` verificam `project_members` em toda rota antes de consultar `collections`/`assets`/`versions` ou emitir qualquer Presigned URL do R2. |
| **Abuso de Storage (R2)** | `POST /uploads/presign` valida `size_bytes <= project.max_file_size_bytes`, *allowlist* estrita de MIME types, assina `Content-Length` e `ChecksumSHA256` na URL do R2, e `POST /versions` confirma com `HEAD Object` antes de efetivar a versão. |

---

## 6. Contratos Mínimos da API (FastAPI + Pydantic)

Prefixo base: `/api/v1` (exposto no mesmo domínio do frontend via Cloudflare Pages Proxy). Todas as rotas privadas exigem `Authorization: Bearer <access_token>`.

### A. Autenticação, Sessões e Gestão de Conta

```python
# Contratos Pydantic de Autenticação

class BootstrapRequest(BaseModel):
    email: EmailStr
    display_name: Annotated[str, Field(min_length=2, max_length=80)]
    password: Annotated[str, Field(min_length=10, max_length=128)]

class RegisterWithInviteRequest(BaseModel):
    invite_token: str
    email: EmailStr
    display_name: Annotated[str, Field(min_length=2, max_length=80)]
    password: Annotated[str, Field(min_length=10, max_length=128)]

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = 900
    user: UserOut

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: Annotated[str, Field(min_length=10, max_length=128)]
```

* `POST /auth/bootstrap` *(Header `X-Bootstrap-Secret`; apenas se DB sem utilizadores)* -> `BootstrapRequest` => `AuthSessionResponse` + `Set-Cookie: rt`
* `POST /auth/register` -> `RegisterWithInviteRequest` => `AuthSessionResponse` + `Set-Cookie: rt`
* `POST /auth/login` -> `LoginRequest` => `AuthSessionResponse` + `Set-Cookie: rt`
* `POST /auth/refresh` *(lê Cookie `rt`)* => `AuthSessionResponse` + `Set-Cookie: rt` *(rotacionado)*
* `POST /auth/logout` *(lê Cookie `rt`)* => `204 No Content` + revoga família atual + `Clear-Cookie: rt`
* `POST /auth/logout-all` *(Bearer JWT)* => `204 No Content` + revoga todos os `refresh_tokens` do utilizador + `Clear-Cookie: rt`
* `GET /auth/me` *(Bearer JWT)* => `UserOut`
* `POST /admin/users/{user_id}/reset-link` *(apenas `is_system_admin`)* => `{ reset_url, expires_at }`
* `POST /auth/reset-password` -> `ResetPasswordRequest` => `204 No Content`

### B. Projetos e Convites
* `POST /projects` -> `{ name, description?, workflow_stages? }` => `ProjectOut`
* `PATCH /projects/{project_id}` *(apenas `owner`)* -> `{ name?, description?, workflow_stages? }` => `ProjectOut`
* `GET /projects` => `list[ProjectSummaryOut]`
* `GET /projects/{project_id}/usage` => `{ used_bytes, quota_bytes, preview_bytes, source_bytes, unique_objects_count }`
* `POST /projects/{project_id}/invites` *(apenas `owner`)* -> `{ expires_in_hours?, max_uses? }` => `{ invite_url, token, expires_at }`
* `POST /invites/{token}/accept` *(utilizador já autenticado entrar noutro projeto)* => `{ project_id, role: "member" }`

### C. Árvore do Projeto, Coleções, Assets e Trava Suave
* `GET /projects/{project_id}/tree` => Devolve de uma vez `workflow_stages`, todas as `collections` ordenadas + seus `assets` com `status`, `lock`, `current_version` (incluindo `preview_url` assinada com validade de 1h), contagem de comentários abertos na versão atual e na versão imediatamente anterior. Ideal para montar o *Storyboard*, filtros e *Modo Leitura* num único pedido.
* `POST /projects/{project_id}/collections` -> `{ name, sort_order? }` => `CollectionOut`
* `PATCH /collections/{collection_id}` -> `{ name?, sort_order? }`
* `DELETE /collections/{collection_id}` *(apenas `owner`)* => `204 No Content` (apaga coleção, seus assets/versões e limpa blobs órfãos no R2 onde `refcount == 0`).
* `PATCH /collections/{collection_id}/assets/reorder` -> `{ asset_ids: list[UUID] }` => Persiste reordenação *drag-and-drop* atomicamente.
* `POST /collections/{collection_id}/assets` -> `{ name, sort_order? }` => `AssetOut`
* `PATCH /assets/{asset_id}` -> `{ name?, status?, sort_order?, collection_id? }` *(também move o asset entre coleções)*
* `DELETE /assets/{asset_id}` *(apenas `owner`)* => `204 No Content` (limpa blobs órfãos no R2 onde `refcount == 0`).
* `POST /assets/{asset_id}/lock` -> `{ lock_note? }` => Define `locked_by_user_id = current_user.id` (se já estiver travado por outro membro, devolve `409 Conflict` com info de quem tem a trava, permitindo opcionalmente `force=true` para `owner`).
* `DELETE /assets/{asset_id}/lock` => Liberta a trava (permitido ao dono da trava ou `owner` do projeto).

### D. Uploads, Versionamento e Limpeza de `.psd` (Contratos Principais)

```python
# Contratos Pydantic essenciais (FastAPI)

class PresignUploadRequest(BaseModel):
    project_id: UUID
    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    size_bytes: Annotated[int, Field(gt=0)]
    mime_type: str  # validado contra allowlist: image/webp, image/png, image/jpeg, image/vnd.adobe.photoshop

class PresignUploadResponse(BaseModel):
    already_exists: bool
    sha256: str
    put_url: str | None = None
    required_headers: dict[str, str] = {}
    expires_in_seconds: int = 900

class CreateVersionRequest(BaseModel):
    preview_sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    preview_width: Annotated[int, Field(gt=0)]
    preview_height: Annotated[int, Field(gt=0)]
    source_sha256: Annotated[str | None, Field(default=None, pattern=r"^[a-f0-9]{64}$")]
    source_filename: str | None = None
    changelog: str = ""
    release_lock: bool = True

class AssetVersionOut(BaseModel):
    id: UUID
    asset_id: UUID
    version_number: int
    preview_url: str            # Presigned GET URL
    preview_width: int
    preview_height: int
    has_source: bool
    source_filename: str | None
    source_size_bytes: int | None
    source_pruned_at: datetime | None
    changelog: str
    created_by: UserBriefOut
    created_at: datetime
```

* `POST /uploads/presign` -> `PresignUploadRequest` => `PresignUploadResponse`
* `POST /assets/{asset_id}/versions` -> `CreateVersionRequest` => `AssetVersionOut`
* `POST /assets/{asset_id}/versions/{version_id}/restore` => `AssetVersionOut` *(cria nova `v+1` reutilizando os `preview_sha256` e `source_sha256` da versão restaurada com `changelog = "Restaurado a partir da vX"`, sem ocupar espaço adicional no R2)*
* `GET /assets/{asset_id}/versions` => `list[AssetVersionOut]` *(inclui `unresolved_comments_count` por versão para o aviso da versão anterior)*
* `GET /versions/{version_id}/source-download` => `{ download_url, filename, size_bytes }` (Presigned GET URL com `ResponseContentDisposition: attachment; filename="..."` — gerado sob demanda apenas quando alguém clica em baixar o `.psd`).
* `DELETE /versions/{version_id}/source` *(Limpeza manual de `.psd` antigo)*:
  * Rejeita se for a `current_version_id` (a menos que `allow_current=true` seja enviado explicitamente).
  * Define `source_sha256 = NULL`, `source_pruned_at = now()`.
  * Verifica na mesma transação se existe alguma outra linha em `asset_versions` a referenciar aquele `sha256`. Se a contagem for `0`, apaga `objects/<sha256>` no R2 e marca `storage_objects.status = 'deleted'`.

### E. Comentários (Pinos) e Partilha Pública
* `GET /versions/{version_id}/comments` => `list[CommentOut]` (ordenados por `created_at`)
* `POST /versions/{version_id}/comments` -> `{ body, parent_id?, pos_x?, pos_y? }` => `CommentOut`
* `PATCH /comments/{comment_id}` *(autor edita texto; qualquer membro pode alternar `is_resolved`)* -> `{ body?, is_resolved? }`
* `DELETE /comments/{comment_id}` *(apenas autor do comentário ou `owner` do projeto)* => `204 No Content`
* `POST /projects/{project_id}/share-links` -> `{ collection_id?, asset_id?, expires_in_days? }` => `{ share_url, token }`
* `DELETE /share-links/{link_id}`
* `GET /public/share/{token}` *(sem autenticação)* => Devolve apenas os metadados de visualização (`collection`/`assets`/`versions` + `preview_url` assinadas + comentários públicos opcionais), **nunca expondo links de download de `.psd` editáveis**.

---

## 7. Arquitetura do Frontend (React + TypeScript)

Estrutura limpa com **Vite + React + TypeScript + Tailwind CSS + TanStack Query**:

```text
frontend/
├── functions/
│   └── api/[[path]].ts   # Cloudflare Pages Function: proxy transparente /api/* -> RENDER_API_URL (cookies first-party)
└── src/
    ├── api/
    │   └── client.ts     # Fetch/Axios com Access JWT em memória + single-flight refresh automático em 401
    ├── workers/
    │   └── mediaWorker.ts # Web Worker: SHA-256 em chunks (hash-wasm) + ag-psd -> OffscreenCanvas WebP
    └── features/
        ├── auth/         # Login, Registo por Convite, Reset de Senha, "Sair de todos os dispositivos"
        ├── storyboard/
        │   ├── StoryboardGrid.tsx # Grelha drag-and-drop, filtros (etapa/pinos/travados), busca e mover coleção
        │   └── ReadingMode.tsx    # Leitura contínua (scroll vertical Webtoon / página-a-página, responsivo mobile)
        ├── uploader/     # Upload individual e em lote (.psd auto-preview + fallback .png + fila de progresso)
        ├── viewer/
        │   ├── StageCanvas.tsx       # Zoom/Pan sincronizado (desktop + gestos touch no mobile)
        │   ├── VersionComparator.tsx # Modos: Único | Slider Antes/Depois | Onion Skin | Lado a Lado + Restaurar vX
        │   ├── MetadataCard.tsx      # Dimensões px, tamanho .psd, autor, data, changelog e download fonte
        │   └── PinOverlay.tsx        # Pinos (x, y) clicáveis + threads + aviso de pendentes da versão anterior
        └── share/        # Página pública somente-leitura (/s/:token, responsiva para telemóvel)
```

### Detalhe crítico do `mediaWorker.ts` (PSD sem travar o browser)
1. **Hash em *chunks*:** Para ficheiros `.psd` de 100–150 MB, ler o ficheiro em fatias de 4 MB (`file.slice(...)`) com `hash-wasm` (ou `crypto.subtle.digest` para ficheiros menores) evita picos de memória no browser.
2. **Extração leve de `.psd`:** Usar `ag-psd` com `{ skipLayerImageData: true, skipThumbnail: false }` lê apenas o *composite* achatado já guardado pelo Photoshop, sem descodificar dezenas de camadas. Redimensiona no máximo para `2560px` no lado maior e exporta em `image/webp` (qualidade `0.85`).
3. **Fallback transparente:** Se `psd.canvas` vier vazio ou lançar erro (ex: CMYK não suportado ou salvo sem compatibilidade), o worker devolve `{ status: "needs_manual_preview", sourceSha256 }` e o modal de upload abre imediatamente o campo *"Este PSD não tem preview embutido — arraste o PNG correspondente"*.

---

## 8. Armazenamento, Segurança e Topologia de Deploy ($0)

| Camada | Serviço Recomendado | Cota Gratuita | Cuidados / Mitigações |
|---|---|---|---|
| **Frontend + Proxy API** | **Cloudflare Pages + Pages Functions** | Tráfego ilimitado no Pages; 100k requests/dia nas Functions | `functions/api/[[path]].ts` encaminha `/api/*` para o Render preservando `Cookie` e `Set-Cookie`, garantindo cookies **100% *first-party*** sem comprar domínio. |
| **Backend (FastAPI)** | **Render Free** (ou Koyeb Free) | 750h/mês (Render) | Adormece após 15 min inativo (~50s *cold start*). Tratar na UI com *toast* amigável *"A acordar servidor..."* + `/healthz`. Configurar `JWT_SECRET_KEY` e `BOOTSTRAP_SECRET` apenas nas variáveis de ambiente. |
| **Base de Dados** | **Neon PostgreSQL** | 1 GB disco, 100 CU-hours/mês | SQL padrão; acorda em ms; SSL obrigatório (`sslmode=require`); sem cobrança surpresa ao atingir cota. |
| **Object Storage** | **Cloudflare R2** | 10 GB/mês, 1M Class A, 10M Class B, **$0 egress** | Configurar CORS no bucket apenas para o domínio `*.pages.dev` do frontend; nunca usar bucket público (tudo via Presigned URLs). |

### Higiene de Armazenamento (para proteger os 10 GB grátis)
* **Deduplicação nativa:** Subir o mesmo ficheiro duas vezes não consome espaço extra nem faz novo upload.
* **Limpeza de *pending* órfãos:** Endpoint/tarefa simples de manutenção (`POST /admin/gc-pending`) que remove do R2 e da DB objetos que ficaram em `status='pending'` há mais de 24h (uploads cancelados a meio).
* **Medidor de cota no projeto:** Barra visível no cabeçalho do projeto (`2,4 GB / 10 GB usados`) + botão *"Limpar .psd de versões antigas"* diretamente no histórico do asset.

---

## 9. Operação, DX Local, Resiliência de UX, Testes Críticos, Observabilidade e Mapa de Telas

Esta secção fecha as pontas operacionais do MVP para garantir desenvolvimento local idêntico à produção, experiência resiliente para a equipa da HQ e cobertura automatizada nos fluxos de maior risco.

### 9.1 DX Local (Espelho de Produção)
* **`docker-compose.yml` na raiz** subindo:
  * **PostgreSQL local** (mesma versão principal do Neon) para testes e migrações rápidas offline.
  * **MinIO** simulando o Cloudflare R2 via a **mesma API S3** (`boto3` + Presigned URLs + CORS local), trocando apenas `S3_ENDPOINT_URL` e credenciais via `.env`.
* **Proxy no Vite (`vite.config.ts`)** encaminhando `/api` -> `http://localhost:8000`, espelhando exatamente o comportamento *first-party* da Cloudflare Pages Function (`frontend/functions/api/[[path]].ts`) em produção (incluindo envio e rotação do cookie `HttpOnly` sem CORS de sessão).

### 9.2 Resiliência de UX
* **Uploads com controlo real:** envio direto ao R2/MinIO via **XHR ou Axios** com `onUploadProgress` (barra percentual real e velocidade), suporte a **`AbortController`** para cancelamento imediato e **retentativa individual** por ficheiro em uploads em lote (uma falha num `.psd` não aborta o restante capítulo).
* **Cold start do Render Free (~50s):** cliente HTTP trata timeouts e respostas transitórias (`502`/`503`/timeout no `/healthz` ou primeiro pedido) exibindo um aviso amigável (*"A acordar o servidor..."*), acompanhado de *retry* controlado com *backoff* curto e timeout estendido para o despertar inicial.
* **Validação precoce de `.psd` reais na Sprint 1:** testar logo no início com ficheiros `.psd` reais da HQ (incluindo **CMYK** e **16-bit**) para validar na prática o *fallback* manual de preview `.png` do `ag-psd` no `mediaWorker.ts` e garantir mensagens claras ao artista.

### 9.3 Testes Críticos Automatizados (`pytest`)
Suíte enxuta e obrigatória focada nos riscos estruturais do MVP:
1. **Autenticação e Sessão:**
   * Rotação de *refresh token* (token anterior fica `revoked_at` e `replaced_by_id` aponta para o novo).
   * *Reuse Detection*: reapresentar um *refresh token* já usado revoga **toda** a família (`family_id`) e limpa o cookie.
   * *Lockout* persistente na base de dados após **10 falhas consecutivas** de login (bloqueando durante 15 min mesmo após recriar a app/cliente).
2. **Isolamento IDOR entre Projetos:**
   * Utilizador membro do Projeto A tenta ler/editar/apagar `collections`, `assets`, `versions`, `comments` ou gerar Presigned URLs/`source-download` do Projeto B -> deve receber `403`/`404` consistentemente.
3. **Deduplicação SHA-256 e `refcount` Seguro no Storage:**
   * Upload do mesmo blob duas vezes retorna `already_exists = true` sem duplicar objeto em `storage_objects`/R2.
   * Limpar `.psd` antigo (`DELETE /versions/{id}/source`) ou apagar coleções/assets (`DELETE /collections/{id}`, `DELETE /assets/{id}`) **só apaga** o objeto no R2 quando `refcount == 0` (ou seja, se outra versão ou restauro partilhar o mesmo SHA-256, o blob permanece intacto).

### 9.4 Observabilidade e Backup ($0)
* **Logs estruturados em JSON** no backend (método, rota, status, duração, `request_id`, `user_id` quando autenticado — nunca tokens, senhas ou cookies) + **Sentry Free Tier** para captura de exceções no FastAPI e no React.
* **Migrações estritamente via Alembic:** todo o schema evolui por revisões versionadas em `backend/alembic/`. **Nunca** usar `Base.metadata.create_all()` em produção.
* **Backup periódico ($0):** executar `pg_dump` semanal/manual (guardado fora do Neon) para complementar a janela de **6 horas de Instant Restore** do Neon Free.

### 9.5 Mapa de Telas / Rotas do Frontend

| # | Rota | Descrição / Responsabilidade |
|---|---|---|
| 1 | `/login`, `/register?invite=...`, `/reset-password?token=...` | Autenticação, registo fechado por convite e redefinição de senha via link temporário gerado pelo admin. |
| 2 | `/projects` | Lista de projetos do utilizador, criação de novo projeto e gestão rápida de convites/admin (incluindo botão de gerar link de reset para `is_system_admin`). |
| 3 | `/p/:slug` | **Storyboard** da coleção/projeto com grelha *drag-and-drop*, filtros (etapa, comentários abertos, travados), busca, barra de cota R2 e upload individual/em lote. |
| 4 | `/p/:slug/read/:collectionId` | **Modo Leitura Contínua** (scroll vertical Webtoon ou navegação rápida página-a-página, responsivo mobile). |
| 5 | `/p/:slug/asset/:assetId` | **Visualizador** (`StageCanvas` Zoom/Pan) + **Comparador** (Slider / Onion Skin / Lado a Lado) + **Pinos `(x, y)`** e threads + **Histórico** (com restauro e limpeza de `.psd`) + **Cartão de Metadados**. |
| 6 | `/s/:token` | **Link Público Somente-Leitura** (sem login, responsivo para telemóvel, sem expor downloads de `.psd` editáveis). |

### 9.6 Matriz de Rastreabilidade (`RF-01` a `RF-24`)

| RF | Entidades | Endpoints Principais | Telas / Módulos | Sprint |
|---|---|---|---|---|
| **RF-01** | `users`, `refresh_tokens` | `POST /auth/bootstrap` | Setup API / Auth | S1 |
| **RF-02** | `users`, `project_invites`, `project_members`, `refresh_tokens` | `POST /auth/register`, `POST /invites/{token}/accept` | `/register?invite=...`, `features/auth` | S1 |
| **RF-03** | `users`, `refresh_tokens` | `POST /auth/login`, `/refresh`, `/logout`, `/logout-all`, `GET /auth/me` | `/login`, `api/client.ts`, `features/auth` | S1 |
| **RF-04** | `password_reset_tokens`, `users`, `refresh_tokens` | `POST /admin/users/{id}/reset-link`, `POST /auth/reset-password` | `/projects`, `/reset-password?token=...` | S1 |
| **RF-05** | `projects`, `project_members`, `project_invites` | `POST/PATCH/GET /projects`, `POST /projects/{id}/invites` | `/projects`, `/p/:slug` | S1 |
| **RF-06** | `collections` | `POST /projects/{id}/collections`, `PATCH/DELETE /collections/{id}` | `/p/:slug`, `StoryboardGrid.tsx` | S1 (CRUD) / S2 (UI) |
| **RF-07** | `assets`, `asset_versions`, `storage_objects` | `POST /collections/{id}/assets`, `POST /uploads/presign`, `POST /assets/{id}/versions` | `/p/:slug`, `features/uploader` | S1 |
| **RF-08** | `collections`, `assets`, `asset_versions`, `comments` | `GET /projects/{id}/tree` | `/p/:slug`, `StoryboardGrid.tsx` | S2 |
| **RF-09** | `collections`, `assets`, `asset_versions` | `GET /projects/{id}/tree` | `/p/:slug/read/:collectionId`, `ReadingMode.tsx` | S2 |
| **RF-10** | `collections`, `assets` | `PATCH /collections/{id}/assets/reorder`, `PATCH /assets/{id}` | `/p/:slug`, `StoryboardGrid.tsx` | S2 |
| **RF-11** | `assets`, `asset_versions`, `comments` | `GET /projects/{id}/tree` (filtros client/query) | `/p/:slug`, `StoryboardGrid.tsx` | S2 |
| **RF-12** | `storage_objects`, `asset_versions` | `POST /uploads/presign` | `workers/mediaWorker.ts`, `features/uploader` | S1 |
| **RF-13** | `storage_objects`, `asset_versions`, `assets` | `POST /uploads/presign`, `POST /assets/{id}/versions` | `features/uploader`, `/p/:slug/asset/:assetId` | S1 |
| **RF-14** | `asset_versions`, `storage_objects` | `GET /versions/{id}/source-download` | `/p/:slug/asset/:assetId`, `MetadataCard.tsx` | S2 |
| **RF-15** | `asset_versions`, `storage_objects`, `assets` | `POST /assets/{id}/versions/{version_id}/restore` | `/p/:slug/asset/:assetId`, `VersionComparator.tsx` | S3 |
| **RF-16** | `storage_objects`, `asset_versions` | `GET /projects/{id}/usage`, `DELETE /versions/{id}/source`, `POST /admin/gc-pending` | `/p/:slug`, `/p/:slug/asset/:assetId` | S4 |
| **RF-17** | `asset_versions`, `storage_objects` | `GET /assets/{id}/versions` | `/p/:slug/asset/:assetId`, `StageCanvas.tsx`, `MetadataCard.tsx` | S3 |
| **RF-18** | `asset_versions` | `GET /assets/{id}/versions` | `/p/:slug/asset/:assetId`, `VersionComparator.tsx` | S3 |
| **RF-19** | `comments` | `GET/POST /versions/{id}/comments`, `PATCH/DELETE /comments/{id}` | `/p/:slug/asset/:assetId`, `PinOverlay.tsx` | S3 |
| **RF-20** | `comments`, `asset_versions` | `GET /assets/{id}/versions`, `GET /projects/{id}/tree` | `/p/:slug/asset/:assetId`, `PinOverlay.tsx` | S3 |
| **RF-21** | `assets`, `projects` | `POST/DELETE /assets/{id}/lock`, `PATCH /assets/{id}` | `/p/:slug`, `/p/:slug/asset/:assetId` | S2 |
| **RF-22** | `collections`, `assets`, `asset_versions`, `storage_objects` | `DELETE /collections/{id}`, `DELETE /assets/{id}` | `/p/:slug`, `/p/:slug/asset/:assetId` | S2 |
| **RF-23** | `share_links`, `collections`, `assets`, `asset_versions` | `POST /projects/{id}/share-links`, `DELETE /share-links/{id}`, `GET /public/share/{token}` | `/s/:token`, `features/share` | S4 |
| **RF-24** | — *(camada de apresentação)* | Mesmos endpoints de leitura, viewer e comentários | `/p/:slug/read/:collectionId`, `/p/:slug/asset/:assetId`, `/s/:token` | S4 |

---

## 10. Roadmap de Implementação (4 Sprints Previsíveis)

| Sprint | Foco | Critério de "Pronto" (Testável) |
|---|---|---|
| **Sprint 1** | **Fundações, DX Local, Auth Seguro + Upload Direto R2** | `docker-compose.yml` (Postgres + MinIO) + proxy Vite `/api`, Schema Neon (12 tabelas com `workflow_stages`) via **Alembic**, Auth completo (`RF-01` a `RF-04`) com testes `pytest` (rotação, *Reuse Detection*, lockout), proxy `/api/*` no Pages, CRUD `Project`/`Collection`/`Asset` (`RF-05`, `RF-06`), `POST /uploads/presign` (deduplicação SHA-256) + testes IDOR, `POST /versions`, `mediaWorker.ts` (.png + .psd via `ag-psd` validado com `.psd` **CMYK/16-bit real da HQ**) e upload individual + em lote com progresso/cancelamento/retry (`RF-07`, `RF-12`, `RF-13`). |
| **Sprint 2** | **Storyboard, Leitura, Trava e Downloads** | Grelha de Storyboard com drag-and-drop, mover entre coleções, filtros/busca/links copiáveis (`RF-08`, `RF-10`, `RF-11`), Modo Leitura Contínua (`RF-09`), trava suave + etapas personalizáveis (`RF-21`), download de `.psd` (`RF-14`) e exclusão segura pelo `owner` com testes de `refcount` (`RF-22`). **Já utilizável pela equipa da HQ!** |
| **Sprint 3** | **Diferencial Visual (Comparador + Pinos + Restauro)** | `StageCanvas` com Zoom/Pan sincronizados + `MetadataCard` (`RF-17`), `VersionComparator` (Slider + Onion Skin + Lado a Lado, `RF-18`), botão de restaurar versão antiga (`RF-15`), `PinOverlay` com coordenadas `(x, y)`, threads e aviso de comentários abertos da versão anterior (`RF-19`, `RF-20`). |
| **Sprint 4** | **Partilha, Mobile, Cota R2, Observabilidade e Deploy $0** | Links públicos somente-leitura (`RF-23`), polimento responsivo do Visualizador/Leitura/Comentários para telemóvel (`RF-24`), barra de cota dos 10 GB + limpeza de `.psd` antigos com teste de `refcount` (`RF-16`), logs JSON + Sentry Free Tier, rotina `pg_dump`, UX de *cold start* do Render Free e deploy $0 (Cloudflare Pages + Proxy + Render + Neon + R2). |

---

## 11. Caminho para Evolução Futura (Sem Reescrever o Core)

Quando validarem o MVP na HQ e quiserem transformar o **Frame Deck** num produto comercial:
1. **Login Social (OAuth2) & Email Transacional:** Adicionar tabela `oauth_accounts (provider, provider_user_id, user_id)` para Google/Discord e ligar Resend/SES ao fluxo já existente de `password_reset_tokens` e `project_invites`.
2. **Cliente Desktop (Tauri + Rust):** Monitoriza a pasta local, guarda o Refresh Token no *Keychain* nativo do SO, calcula SHA-256/BLAKE3 nativo e consome **exatamente os mesmos endpoints** (`/auth/refresh`, `/uploads/presign`, `/versions`, `/lock`).
3. **Ponte Git / BYOS (*Bring Your Own Storage*):** Adicionar uma tabela `storage_backends` por projeto para o estúdio ligar o seu próprio bucket R2/S3/Backblaze, e um exportador opcional de histórico para Git + Git LFS usando os mesmos hashes SHA-256 já registados em `storage_objects`.
4. **Novos formatos multimédia:** Expandir o `mediaWorker` / cliente desktop para `.kra` (extração direta do `mergedimage.png` dentro do ZIP), `.clip` e proxies de vídeo/áudio sem alterar as entidades `Asset` e `AssetVersion`.
