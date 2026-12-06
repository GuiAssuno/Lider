-- =============================================================================
--  Migracao 003: Atualiza campeao_tags para os eixos taticos de data/eixos.json
--  - Aplica a estrutura nova em bancos onde 001_init.sql ja havia rodado antes
--    sem apagar usuarios, atletas, times ou historico.
--  - Eixos taticos (engage..pick) aceitam 0..5 (corresponde a data/eixos.json).
--  - Uma linha por campeao (campeao_id e a PRIMARY KEY).
-- =============================================================================

DROP TABLE IF EXISTS campeao_tags;

CREATE TABLE campeao_tags (
    campeao_id  INTEGER     PRIMARY KEY REFERENCES campeoes(id) ON DELETE CASCADE,
    engage      SMALLINT    NOT NULL CHECK (engage BETWEEN 0 AND 5),
    dive        SMALLINT    NOT NULL CHECK (dive BETWEEN 0 AND 5),
    poke        SMALLINT    NOT NULL CHECK (poke BETWEEN 0 AND 5),
    peel        SMALLINT    NOT NULL CHECK (peel BETWEEN 0 AND 5),
    split       SMALLINT    NOT NULL CHECK (split BETWEEN 0 AND 5),
    pick        SMALLINT    NOT NULL CHECK (pick BETWEEN 0 AND 5),
    dmg         VARCHAR(2)  NOT NULL CHECK (dmg IN ('AD', 'AP', 'TK', 'MX')),
    early       SMALLINT    NOT NULL CHECK (early BETWEEN 1 AND 5),
    mid         SMALLINT    NOT NULL CHECK (mid BETWEEN 1 AND 5),
    late        SMALLINT    NOT NULL CHECK (late BETWEEN 1 AND 5)
);
