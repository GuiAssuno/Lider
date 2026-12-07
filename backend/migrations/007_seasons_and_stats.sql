-- =============================================================================
--  Migracao 007: Temporadas, Coleta Incremental (Riot Rate-Limit Safe) e
--                Estatisticas Persistidas do Time e dos Membros
-- =============================================================================

-- 1) Marca cada partida com sua temporada (ex.: '2026', '2025')
ALTER TABLE partidas
    ADD COLUMN IF NOT EXISTS temporada VARCHAR(16) NOT NULL DEFAULT '';

UPDATE partidas
SET temporada = EXTRACT(YEAR FROM (inicio_em AT TIME ZONE 'America/Sao_Paulo'))::int::text
WHERE temporada = '';

CREATE INDEX IF NOT EXISTS idx_partidas_temporada_inicio
    ON partidas (temporada, inicio_em DESC);

-- 2) Enriquece partida_participantes para agregacoes rapidas em centenas de jogos
ALTER TABLE partida_participantes
    ADD COLUMN IF NOT EXISTS participacao_abates SMALLINT     NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS dano_estruturas     INTEGER      NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS dano_objetivos      INTEGER      NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS sentinelas_controle SMALLINT     NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS campeao_chave       VARCHAR(64)  NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS campeao_nome        VARCHAR(80)  NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS campeao_icone       VARCHAR(500) NOT NULL DEFAULT '';

UPDATE partida_participantes pp
SET campeao_chave = c.chave,
    campeao_nome  = c.nome,
    campeao_icone = c.icone_url
FROM campeoes c
WHERE pp.campeao_id = c.id
  AND pp.campeao_chave = '';

-- Backfill de KP%, danos em estruturas/objetivos e wards a partir de detalhes_json ja salvos
UPDATE partida_participantes pp
SET participacao_abates = COALESCE((elem ->> 'killParticipation')::smallint, pp.participacao_abates),
    dano_estruturas     = COALESCE((elem ->> 'damageToStructures')::integer, pp.dano_estruturas),
    dano_objetivos      = COALESCE((elem ->> 'damageToObjectives')::integer, pp.dano_objetivos),
    sentinelas_controle = COALESCE((elem ->> 'controlWards')::smallint, pp.sentinelas_controle)
FROM partidas p,
     LATERAL jsonb_array_elements(COALESCE(p.detalhes_json -> 'participants', '[]'::jsonb)) AS elem
WHERE p.id = pp.partida_id
  AND p.detalhes_json IS NOT NULL
  AND (elem ->> 'puuid') = pp.atleta_puuid;

CREATE INDEX IF NOT EXISTS idx_partida_part_atleta_partida
    ON partida_participantes (atleta_puuid, partida_id);

-- 3) Objetivos detalhados e marcos em partida_time_resumo
ALTER TABLE partida_time_resumo
    ADD COLUMN IF NOT EXISTS torres              SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS inibidores          SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS dragoes             SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS baroes              SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS vastilarvas         SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS arautos             SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS objetivos_inimigo   SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS primeiro_arauto_seg INTEGER,
    ADD COLUMN IF NOT EXISTS vastilarvas_seg     INTEGER;

UPDATE partida_time_resumo ptr
SET torres      = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'towers')::smallint, 0),
    inibidores  = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'inhibitors')::smallint, 0),
    dragoes     = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'dragons')::smallint, 0),
    baroes      = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'barons')::smallint, 0),
    vastilarvas = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'voidgrubs')::smallint, 0),
    arautos     = COALESCE((p.detalhes_json -> 'teams' -> (ptr.lado::text) -> 'objectives' ->> 'heralds')::smallint, 0),
    objetivos_inimigo = (
        COALESCE((p.detalhes_json -> 'teams' -> (CASE WHEN ptr.lado = 100 THEN '200' ELSE '100' END) -> 'objectives' ->> 'towers')::smallint, 0) +
        COALESCE((p.detalhes_json -> 'teams' -> (CASE WHEN ptr.lado = 100 THEN '200' ELSE '100' END) -> 'objectives' ->> 'dragons')::smallint, 0) +
        COALESCE((p.detalhes_json -> 'teams' -> (CASE WHEN ptr.lado = 100 THEN '200' ELSE '100' END) -> 'objectives' ->> 'barons')::smallint, 0) +
        COALESCE((p.detalhes_json -> 'teams' -> (CASE WHEN ptr.lado = 100 THEN '200' ELSE '100' END) -> 'objectives' ->> 'voidgrubs')::smallint, 0) +
        COALESCE((p.detalhes_json -> 'teams' -> (CASE WHEN ptr.lado = 100 THEN '200' ELSE '100' END) -> 'objectives' ->> 'heralds')::smallint, 0)
    )
FROM partidas p
WHERE p.id = ptr.partida_id
  AND p.detalhes_json IS NOT NULL;

-- 4) Cursores de coleta por atleta/temporada/fila para paginar centenas de jogos
--    sem estourar o rate limit da Riot API (100 req / 2 min).
CREATE TABLE IF NOT EXISTS atleta_sync_estado (
    atleta_puuid       VARCHAR(78) NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    temporada          VARCHAR(16) NOT NULL,
    fila_id            INTEGER     NOT NULL,
    cursor_offset      INTEGER     NOT NULL DEFAULT 0 CHECK (cursor_offset >= 0),
    historico_completo BOOLEAN     NOT NULL DEFAULT FALSE,
    ultimo_sync_em     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (atleta_puuid, temporada, fila_id)
);

CREATE TABLE IF NOT EXISTS atleta_partida_ids (
    partida_id    VARCHAR(64) NOT NULL,
    atleta_puuid  VARCHAR(78) NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    temporada     VARCHAR(16) NOT NULL,
    regiao        VARCHAR(10) NOT NULL DEFAULT 'BR',
    fila_id       INTEGER     NOT NULL DEFAULT 0,
    status        VARCHAR(16) NOT NULL DEFAULT 'pendente'
                  CHECK (status IN ('pendente', 'baixada', 'ignorada')),
    descoberto_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (partida_id, atleta_puuid)
);

CREATE INDEX IF NOT EXISTS idx_atleta_partida_ids_status
    ON atleta_partida_ids (temporada, status, partida_id);

CREATE INDEX IF NOT EXISTS idx_atleta_partida_ids_puuid
    ON atleta_partida_ids (atleta_puuid, temporada, status);

-- Marca partidas ja presentes no banco como 'baixada'
INSERT INTO atleta_partida_ids (partida_id, atleta_puuid, temporada, regiao, fila_id, status)
SELECT pp.partida_id, pp.atleta_puuid, p.temporada, p.regiao, p.fila_id, 'baixada'
FROM partida_participantes pp
JOIN partidas p ON p.id = pp.partida_id
JOIN time_membros tm ON tm.atleta_puuid = pp.atleta_puuid
ON CONFLICT (partida_id, atleta_puuid) DO UPDATE SET status = 'baixada';

-- 5) Estatisticas persistidas por temporada (campeoes de cada membro + consolidado do time)
CREATE TABLE IF NOT EXISTS estatisticas_membro_campeao (
    time_id         BIGINT       NOT NULL REFERENCES times(id) ON DELETE CASCADE,
    temporada       VARCHAR(16)  NOT NULL,
    atleta_puuid    VARCHAR(78)  NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    escopo          VARCHAR(12)  NOT NULL CHECK (escopo IN ('geral', 'time', 'solo')),
    campeao_chave   VARCHAR(64)  NOT NULL,
    campeao_nome    VARCHAR(80)  NOT NULL DEFAULT '',
    campeao_icone   VARCHAR(500) NOT NULL DEFAULT '',
    partidas        INTEGER      NOT NULL DEFAULT 0,
    vitorias        INTEGER      NOT NULL DEFAULT 0,
    derrotas        INTEGER      NOT NULL DEFAULT 0,
    abates          INTEGER      NOT NULL DEFAULT 0,
    mortes          INTEGER      NOT NULL DEFAULT 0,
    assistencias    INTEGER      NOT NULL DEFAULT 0,
    kp_soma         INTEGER      NOT NULL DEFAULT 0,
    farm            INTEGER      NOT NULL DEFAULT 0,
    ouro            BIGINT       NOT NULL DEFAULT 0,
    dano_campeoes   BIGINT       NOT NULL DEFAULT 0,
    visao           INTEGER      NOT NULL DEFAULT 0,
    duracao_seg     BIGINT       NOT NULL DEFAULT 0,
    gd15_soma       INTEGER      NOT NULL DEFAULT 0,
    csd15_soma      INTEGER      NOT NULL DEFAULT 0,
    gd15_jogos      INTEGER      NOT NULL DEFAULT 0,
    atualizado_em   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (time_id, temporada, atleta_puuid, escopo, campeao_chave)
);

CREATE INDEX IF NOT EXISTS idx_est_membro_camp_derrotas
    ON estatisticas_membro_campeao (time_id, temporada, atleta_puuid, escopo, derrotas DESC, partidas DESC);

CREATE TABLE IF NOT EXISTS estatisticas_time_temporada (
    time_id              BIGINT      NOT NULL REFERENCES times(id) ON DELETE CASCADE,
    temporada            VARCHAR(16) NOT NULL,
    partidas_time_qtd    INTEGER     NOT NULL DEFAULT 0,
    partidas_membros_qtd INTEGER     NOT NULL DEFAULT 0,
    analise_json         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    atualizado_em        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (time_id, temporada)
);
