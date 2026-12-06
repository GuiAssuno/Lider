# LÍDER Backend — API REST (Etapa 2)

API em **Python 3.11+ / FastAPI / PostgreSQL (`asyncpg`)** responsável pela autenticação, gestão de sessão (JWT + refresh token de uso único), vínculo de conta Riot e CRUD de times no formato consumido pelo launcher Qt (`frontend/resources/mock/`).

---

## Pré-requisitos

- **Python 3.11+**
- **PostgreSQL 16** (local ou via **Docker Desktop** com `docker-compose.yml`)

---

## Como rodar localmente (Windows)

Na pasta `backend/`:

```bat
docker compose up -d
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Antes de rodar a migração, gere um `JWT_SECRET` aleatório e coloque no `.env`:

```bat
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Aplique as migrações e suba a API:

```bat
python scripts\migrate.py
uvicorn app.main:app --reload
```

A documentação interativa (Swagger) fica disponível em:
- http://127.0.0.1:8000/docs

---

## Rotas implementadas (Etapa 2)

Todas as respostas de erro retornam `{"message": "texto em português"}`.

| Método e Rota | Autenticação | Descrição | Resposta |
|---|---|---|---|
| `GET /health` | Pública | Verifica saúde da API e conexão com PostgreSQL | `{"status":"ok"}` |
| `POST /auth/register` | Pública | Cria conta com e-mail, senha (>= 8) **e conta Riot** (`nick`, `tag`, `region`); resolve e vincula o PUUID na hora | `201` `{accessToken, refreshToken, tokenType, expiresIn, profile, needsLink:false}` |
| `POST /auth/login` | Pública | Autentica só com e-mail e senha (tempo constante e mensagem única de erro) | `200` `{accessToken, refreshToken, tokenType, expiresIn, profile, needsLink}` |
| `POST /auth/refresh` | Pública (refresh token) | Rotaciona refresh token (uso único com detecção de reuso) | `200` `{accessToken, refreshToken, tokenType, expiresIn}` |
| `POST /auth/logout` | Pública | Revoga refresh token | `204 No Content` |
| `GET /me` | Bearer JWT | Perfil atual, `needsLink` e `activeTeamId` | `200` `{profile, needsLink, activeTeamId}` |
| `PUT /me/riot-account` | Bearer JWT | Vincula Nick, Tag e Região (resolve PUUID) | `200` `{profile, needsLink}` |
| `PUT /me/active-team` | Bearer JWT | Define o time ativo do usuário | `200` `{activeTeamId}` |
| `GET /teams` | Bearer JWT | Lista times do usuário autenticado (mesmo formato de `teams.json`) | `200` `{teams:[...], activeTeamId}` |
| `POST /teams` | Bearer JWT | Cria time (mín. 2 jogadores distintos, máx. 30, sigla 2..5) | `201` `{team:{...}}` |
| `PUT /teams/{id}` | Bearer JWT | Atualiza time do usuário (preserva ordem dos membros) | `200` `{team:{...}}` |
| `DELETE /teams/{id}` | Bearer JWT | Exclui time do usuário, apaga o arquivo do logo e atualiza `activeTeamId` | `200` `{teamId}` |
| `POST /teams/{id}/logo` | Bearer JWT | Upload multipart (campo `file`): valida, recodifica em PNG 512×512 (preenchimento transparente) e substitui o logo | `200` `{teamId, logoPath}` |
| `POST /teams/{id}/sync` | Bearer JWT | Sincroniza partidas Normal, Solo/Duo e Flex onde **2+ membros** do time jogaram juntos (`match-v5` + `timeline`) | `200` `{teamId, syncedNew, totalMatches}` |
| `GET /teams/{id}/matches` | Bearer JWT | Lista histórico conjunto sem repetição, ordenado por data DESC (`limit` máx. 20, `offset` para rolagem infinita) | `200` `{matches:[...], total, offset, limit, hasMore}` |
| `GET /teams/{id}/summary` | Bearer JWT | Grupos reais (Quinteto/Quarteto/Trio/Duo) + últimas 15 partidas conjuntas para *Painel do Time* | `200` `{totalMatches, wins, winRate, updatedAt, groups, recentMatches}` |
| `GET /teams/{id}/matches/{match_id}` | Bearer JWT | Detalhe completo da partida (resolve elos faltantes sob demanda com cache em `atletas`) | `200` `{id, teams, participants, goldDiffSeries, ...}` |
| `GET /media/logos/<arquivo>.png` | Pública | Serve os logos em desenvolvimento (cache longo e imutável) | imagem PNG |

---

## Logos dos times (Etapa 4)

- **Validação no servidor** (não confia no cliente): limite de 2 MB conferido durante a leitura (e rejeição antecipada pelo `Content-Length`), formato detectado pelo conteúdo (só PNG, JPEG e WebP; SVG e GIF recusados), mínimo de 64 px e máximo de 4000×4000 px (proteção contra "imagem bomba").
- **Recodificação**: aplica rotação EXIF, usa só o 1º quadro de animações, descarta metadados e grava WebP 512×512 com preenchimento transparente (o escudo nunca é cortado).
- **Armazenamento**: `backend/storage/logos/<uuid>.webp` (nome aleatório a cada envio). O banco guarda só a chave relativa; a URL pública é montada com `LOGO_BASE_URL`, então trocar de domínio/CDN não exige alterar dados.
- **Ordem segura**: grava o arquivo novo → atualiza o banco → apaga o antigo. Excluir o time apaga o arquivo.
- **Limite**: `LOGO_UPLOADS_PER_HOUR` envios por usuário (padrão 10, em memória — com vários processos, trocar por Redis/PostgreSQL).
- **Proxy reverso**: se colocar Nginx na frente, ajuste `client_max_body_size 3m;` (o padrão de 1 MB recusaria os 2 MB antes da API).
- **Produção**: troque `LocalLogoStorage` por S3/R2 + CDN implementando `save`/`delete`/`public_url`.

---

## Pontos importantes

- **`RIOT_MODE=fake` (padrão em `.env.example`):** gera PUUIDs determinísticos a partir de `Nick#Tag` sem depender de rede ou chave da Riot. Quando tiver uma chave no Developer Portal, troque para `RIOT_MODE=real` e preencha `RIOT_API_KEY`.
- **Uma conta Riot por usuário:** a migração `002` impede que o mesmo PUUID seja vinculado a dois usuários (`409 Esta conta Riot já está vinculada a outro usuário.`). Sem login Riot (RSO), quem cadastra primeiro um Nick#Tag fica com ele; o RSO resolverá a prova de posse quando for aprovado.
- **Isolamento de dados:** todas as consultas de time filtram por `dono_usuario_id = usuário autenticado`.

---

## Testes automatizados

> **Atenção:** os testes de integração recriam o schema do banco configurado em `TEST_DATABASE_URL` (padrão `lider_test`, criado automaticamente pelo `docker-compose.yml`). Nunca aponte `TEST_DATABASE_URL` para o banco principal.

```bat
.venv\Scripts\activate
pytest -v
```

Para rodar apenas os testes unitários (sem PostgreSQL):

```bat
pytest -v tests/test_security_unit.py
```
