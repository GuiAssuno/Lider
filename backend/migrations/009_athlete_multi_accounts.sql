-- =============================================================================
--  Migracao 009: Multiplas Contas Riot por Atleta (Conta Principal + Smurfs)
--  - Permite vincular contas secundarias a um atleta (conta principal).
--  - Garante que uma conta secundaria nao seja atribuida a dois atletas
--    distintos do mesmo usuario e impede auto-vinculo.
-- =============================================================================

CREATE TABLE IF NOT EXISTS atleta_contas_secundarias (
    usuario_id       BIGINT      NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    principal_puuid  VARCHAR(78) NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    secundaria_puuid VARCHAR(78) NOT NULL REFERENCES atletas(puuid) ON DELETE CASCADE,
    criado_em        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (usuario_id, secundaria_puuid),
    CHECK (principal_puuid <> secundaria_puuid)
);

CREATE INDEX IF NOT EXISTS idx_atleta_contas_sec_principal
    ON atleta_contas_secundarias (usuario_id, principal_puuid);
