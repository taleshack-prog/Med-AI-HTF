-- =====================================================================
-- Med-AI-HTF · Documentos / arquivos enviados (exames, laudos, PDFs)
-- Metadados no banco; o arquivo em si fica em disco (volume de uploads).
-- Este arquivo cobre instalações NOVAS; para bancos existentes, a mesma
-- estrutura é aplicada por app/migrations.py na inicialização.
-- =====================================================================

CREATE TABLE IF NOT EXISTS documentos (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id   UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    exame_id      UUID REFERENCES exames(id) ON DELETE SET NULL,
    categoria     TEXT NOT NULL DEFAULT 'documento',  -- exame | laudo | documento
    nome_original TEXT NOT NULL,
    tipo_mime     TEXT,
    tamanho_bytes INTEGER,
    caminho       TEXT NOT NULL,
    enviado_por   UUID REFERENCES medicos(id),
    enviado_em    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_documentos_paciente
    ON documentos (paciente_id, enviado_em DESC);
