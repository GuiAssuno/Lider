-- =============================================================================
--  Migracao 006: Suporte completo ao Historico de Partidas e Detalhe da Partida
--  - Adiciona `modo_jogo` e `detalhes_json` (JSONB) em `partidas` para guardar
--    objetivos (torres, inibidores, dragoes, baroes, vastilarvas), itens, spells,
--    runas, vantagem de ouro por minuto, danos (campeoes/estruturas/objetivos),
--    cronologia de compras e ordem de habilidades (1..18).
--  - Cria `partida_time_membros` para registrar quais membros do time jogaram
--    juntos em cada partida e permitir paginacao rapida sem duplicatas.
-- =============================================================================

ALTER TABLE partidas
    ADD COLUMN IF NOT EXISTS modo_jogo VARCHAR(60) NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS detalhes_json JSONB;

ALTER TABLE partida_time_resumo
    ADD COLUMN IF NOT EXISTS abates_time      SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS mortes_time      SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS assistencias_time SMALLINT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS ouro_time        INTEGER  NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS partida_time_membros (
    partida_id    VARCHAR(64)  NOT NULL REFERENCES partidas(id) ON DELETE CASCADE,
    time_id       BIGINT       NOT NULL REFERENCES times(id) ON DELETE CASCADE,
    atleta_puuid  VARCHAR(78)  NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    campeao_chave VARCHAR(64)  NOT NULL DEFAULT '',
    campeao_nome  VARCHAR(80)  NOT NULL DEFAULT '',
    campeao_icone VARCHAR(500) NOT NULL DEFAULT '',
    rota          VARCHAR(16)  NOT NULL DEFAULT '',
    abates        SMALLINT     NOT NULL DEFAULT 0,
    mortes        SMALLINT     NOT NULL DEFAULT 0,
    assistencias  SMALLINT     NOT NULL DEFAULT 0,
    PRIMARY KEY (partida_id, time_id, atleta_puuid)
);

CREATE INDEX IF NOT EXISTS idx_partida_time_membros_lookup
    ON partida_time_membros (time_id, partida_id);
