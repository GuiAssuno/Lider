-- =============================================================================
--  Migracao 005: Adiciona coluna `elo_maior` em `atletas`
--  Guarda o maior elo ranqueado (Solo/Duo ou Flex) obtido via Riot league-v4.
-- =============================================================================

ALTER TABLE atletas
    ADD COLUMN IF NOT EXISTS elo_maior VARCHAR(40) NOT NULL DEFAULT '';
