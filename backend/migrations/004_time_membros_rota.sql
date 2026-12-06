-- =============================================================================
--  Migracao 004: Adiciona coluna `rota` (lane) em `time_membros`
--  Valores aceitos: '' (nao definida), 'Top', 'Jungle', 'Mid', 'ADC', 'Sup'.
-- =============================================================================

ALTER TABLE time_membros
    ADD COLUMN IF NOT EXISTS rota VARCHAR(10) NOT NULL DEFAULT '';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_time_membros_rota'
    ) THEN
        ALTER TABLE time_membros
            ADD CONSTRAINT chk_time_membros_rota
            CHECK (rota IN ('', 'Top', 'Jungle', 'Mid', 'ADC', 'Sup'));
    END IF;
END $$;
