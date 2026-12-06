-- =============================================================================
--  Migracao 002: uma conta Riot (PUUID) so pode estar vinculada a um usuario.
--  O cadastro agora exige Nick#Tag e vincula o PUUID na criacao da conta.
-- =============================================================================

CREATE UNIQUE INDEX uq_usuarios_atleta_puuid
    ON usuarios (atleta_puuid)
    WHERE atleta_puuid IS NOT NULL;
