-- =============================================================================
--  Migracao 008: Protecao da Identidade Oficial (Nick#Tag + Icone Atual Riot)
--  - Adiciona `identidade_oficial` e `identidade_sincronizada_em` em `atletas`
--    para impedir que partidas antigas do historico sobrescrevam o Nick#Tag
--    atual dos jogadores e permitir refresh periodico via PUUID (account-v1 +
--    summoner-v4).
-- =============================================================================

ALTER TABLE atletas
    ADD COLUMN IF NOT EXISTS identidade_oficial         BOOLEAN     NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS identidade_sincronizada_em TIMESTAMPTZ;
