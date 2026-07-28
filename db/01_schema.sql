-- =====================================================================
-- Med-AI-HTF · Schema principal
-- Perfil Clínico Longitudinal Agregado (PCLA) como âncora de verdade.
-- =====================================================================
-- Convenções:
--   * Todos os IDs são UUID (gen_random_uuid via pgcrypto).
--   * Timestamps em timestamptz (UTC).
--   * Soft delete (deleted_at) onde a LGPD exige retenção/rastreabilidade.
--   * Dimensão dos embeddings = 1536 (troque conforme o modelo de embedding).
-- =====================================================================

-- ---------- ENUMS ----------------------------------------------------
DO $$ BEGIN
  CREATE TYPE gravidade_alergia AS ENUM ('leve', 'moderada', 'grave', 'anafilatica');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE status_validacao AS ENUM ('rascunho', 'pendente', 'validada', 'ajustada', 'rejeitada');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  -- Semáforo da camada de validação médica
  CREATE TYPE semaforo AS ENUM ('verde', 'amarelo', 'vermelho');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE modalidade_consulta AS ENUM ('presencial', 'telemedicina');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- =====================================================================
-- DOMÍNIO: MÉDICOS
-- =====================================================================
CREATE TABLE IF NOT EXISTS medicos (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome            TEXT NOT NULL,
    crm             TEXT NOT NULL,
    uf_crm          CHAR(2) NOT NULL,
    email           TEXT NOT NULL,
    senha_hash      TEXT NOT NULL,
    -- Referência ao certificado ICP-Brasil (nunca a chave privada em si)
    certificado_icp TEXT,
    ativo           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_medico_crm UNIQUE (crm, uf_crm),
    CONSTRAINT uq_medico_email UNIQUE (email)
);

-- =====================================================================
-- DOMÍNIO: PACIENTES  (núcleo do PCLA)
-- =====================================================================
CREATE TABLE IF NOT EXISTS pacientes (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome            TEXT NOT NULL,
    cpf             TEXT,                 -- pode ser nulo (paciente sem doc.)
    data_nascimento DATE,
    sexo            CHAR(1),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,          -- soft delete (direito ao esquecimento, LGPD)
    CONSTRAINT uq_paciente_cpf UNIQUE (cpf)
);
-- Busca fonética/aproximada por nome (recepção digitando rápido)
CREATE INDEX IF NOT EXISTS idx_pacientes_nome_trgm
    ON pacientes USING gin (f_unaccent(nome) gin_trgm_ops);

-- Vínculo médico<->paciente (necessário p/ telemedicina e LGPD: quem acessa o quê)
CREATE TABLE IF NOT EXISTS medico_paciente (
    medico_id   UUID NOT NULL REFERENCES medicos(id) ON DELETE CASCADE,
    paciente_id UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    vinculo_em  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (medico_id, paciente_id)
);

-- Consentimentos (LGPD Art. 7/11 - dado sensível exige base legal explícita)
CREATE TABLE IF NOT EXISTS consentimentos (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id  UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    finalidade   TEXT NOT NULL,            -- ex.: 'tratamento', 'telemedicina', 'gravacao_audio'
    concedido    BOOLEAN NOT NULL,
    versao_termo TEXT NOT NULL,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
    revogado_em  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_consentimentos_paciente
    ON consentimentos (paciente_id, finalidade);

-- Alergias (com escala de gravidade -> geram alerta permanente)
CREATE TABLE IF NOT EXISTS alergias (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    substancia  TEXT NOT NULL,
    gravidade   gravidade_alergia NOT NULL DEFAULT 'moderada',
    observacao  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Índice parcial: alertas de risco carregados na abertura de QUALQUER consulta
CREATE INDEX IF NOT EXISTS idx_alergias_paciente_grave
    ON alergias (paciente_id)
    WHERE gravidade IN ('grave', 'anafilatica');

-- Comorbidades base
CREATE TABLE IF NOT EXISTS comorbidades (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    descricao   TEXT NOT NULL,
    cid         TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Alertas permanentes de alto risco (pop-up imediato em qualquer interação)
CREATE TABLE IF NOT EXISTS alertas_permanentes (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    titulo      TEXT NOT NULL,             -- ex.: 'Aneurisma de aorta abdominal'
    detalhe     TEXT,
    ativo       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_alertas_permanentes_ativos
    ON alertas_permanentes (paciente_id) WHERE ativo;

-- Medicações contínuas (lista ativa reconciliada pela IA na consulta)
CREATE TABLE IF NOT EXISTS medicacoes_continuas (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id    UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    medicamento    TEXT NOT NULL,
    dosagem        TEXT,
    data_inicio    DATE,
    ativo          BOOLEAN NOT NULL DEFAULT TRUE,
    medico_prescritor_id UUID REFERENCES medicos(id),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Índice parcial: reconciliação medicamentosa só olha o que está ativo
CREATE INDEX IF NOT EXISTS idx_medicacoes_continuas_ativas
    ON medicacoes_continuas (paciente_id) WHERE ativo;

-- =====================================================================
-- DOMÍNIO: CONSULTAS
-- =====================================================================
CREATE TABLE IF NOT EXISTS consultas (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id     UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    medico_id       UUID NOT NULL REFERENCES medicos(id),
    modalidade      modalidade_consulta NOT NULL DEFAULT 'presencial',
    iniciada_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    encerrada_em    TIMESTAMPTZ,
    -- Produção da IA
    transcricao     TEXT,
    resumo_ia       TEXT,                  -- minuta do prontuário
    cid_sugerido    TEXT,
    conduta_sugerida TEXT,
    -- Validação médica (Human-in-the-Loop)
    status          status_validacao NOT NULL DEFAULT 'rascunho',
    semaforo        semaforo,
    confianca       NUMERIC(4,3),          -- 0.000 .. 1.000
    validada_por    UUID REFERENCES medicos(id),
    validada_em     TIMESTAMPTZ
);
-- Consulta mais frequente: carregar histórico do paciente (PCLA) por data desc.
CREATE INDEX IF NOT EXISTS idx_consultas_paciente_data
    ON consultas (paciente_id, iniciada_em DESC);
-- Índice parcial: dashboard de validações pendentes do médico
CREATE INDEX IF NOT EXISTS idx_consultas_pendentes_validacao
    ON consultas (medico_id, iniciada_em DESC)
    WHERE status = 'pendente';
-- Busca textual dentro de resumos/transcrições
CREATE INDEX IF NOT EXISTS idx_consultas_resumo_fts
    ON consultas USING gin (to_tsvector('portuguese', coalesce(resumo_ia, '')));

-- Sintomas extraídos (NER + NegEx: presenca=false quando negado)
CREATE TABLE IF NOT EXISTS sintomas_extraidos (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id  UUID NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    termo        TEXT NOT NULL,
    presente     BOOLEAN NOT NULL DEFAULT TRUE,  -- NegEx: "não tenho febre" -> FALSE
    trecho_fonte TEXT,                            -- span original (auditabilidade)
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_sintomas_consulta
    ON sintomas_extraidos (consulta_id);

-- Exames solicitados / realizados e encaminhamentos
CREATE TABLE IF NOT EXISTS exames (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id  UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    consulta_id  UUID REFERENCES consultas(id) ON DELETE SET NULL,
    descricao    TEXT NOT NULL,
    solicitado_em DATE,
    realizado_em  DATE,
    laudo        TEXT,
    achado_critico BOOLEAN NOT NULL DEFAULT FALSE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_exames_paciente
    ON exames (paciente_id, coalesce(realizado_em, solicitado_em) DESC);

CREATE TABLE IF NOT EXISTS encaminhamentos (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id  UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
    consulta_id  UUID REFERENCES consultas(id) ON DELETE SET NULL,
    especialidade TEXT NOT NULL,
    motivo       TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_encaminhamentos_paciente
    ON encaminhamentos (paciente_id, especialidade);

-- =====================================================================
-- DOMÍNIO: PRESCRIÇÃO
-- =====================================================================
CREATE TABLE IF NOT EXISTS prescricoes (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id     UUID NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    paciente_id     UUID NOT NULL REFERENCES pacientes(id),
    medico_id       UUID NOT NULL REFERENCES medicos(id),
    status          status_validacao NOT NULL DEFAULT 'rascunho',
    -- Integridade do documento assinado (SHA-256 do conteúdo canônico)
    hash_integridade TEXT,
    assinada_em     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS itens_prescricao (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prescricao_id  UUID NOT NULL REFERENCES prescricoes(id) ON DELETE CASCADE,
    medicamento    TEXT NOT NULL,
    dosagem        TEXT,
    posologia      TEXT,
    -- Rastreabilidade: sugerido pela IA vs. inserido/alterado pelo médico
    origem_ia      BOOLEAN NOT NULL DEFAULT TRUE,
    alterado_medico BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS verificacoes_farmacologicas (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prescricao_id  UUID NOT NULL REFERENCES prescricoes(id) ON DELETE CASCADE,
    tipo           TEXT NOT NULL,          -- 'interacao' | 'contraindicacao' | 'alergia' | 'duplicidade'
    gravidade      semaforo NOT NULL DEFAULT 'amarelo',
    descricao      TEXT NOT NULL,
    fonte          TEXT,                   -- ex.: 'DrugBank', 'Bulário/ANVISA', 'PCLA'
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_verif_farmaco_prescricao
    ON verificacoes_farmacologicas (prescricao_id);

-- =====================================================================
-- DOMÍNIO: TELEMEDICINA
-- =====================================================================
CREATE TABLE IF NOT EXISTS sessoes_telemedicina (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id     UUID NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    -- Filtro de segurança: score 0..1 e decisão sobre adequação ao remoto
    score_compatibilidade NUMERIC(4,3),
    compativel_remoto BOOLEAN,
    motivo_bloqueio TEXT,                  -- ex.: 'dor torácica em hipertenso'
    iniciada_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    encerrada_em    TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS logs_conexao (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sessao_id      UUID NOT NULL REFERENCES sessoes_telemedicina(id) ON DELETE CASCADE,
    latencia_ms    INTEGER,
    perda_pacotes  NUMERIC(5,2),
    registrado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- =====================================================================
-- DOMÍNIO: IA e RAG
-- =====================================================================
-- Diretrizes clínicas indexadas para RAG (busca semântica)
CREATE TABLE IF NOT EXISTS diretrizes_embeddings (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fonte       TEXT NOT NULL,             -- 'Ministério da Saúde', 'SBC', etc.
    titulo      TEXT,
    trecho      TEXT NOT NULL,
    embedding   vector(1536) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Índice IVFFlat para busca vetorial aproximada (lists ajustável ao volume)
CREATE INDEX IF NOT EXISTS idx_diretrizes_embeddings_vector
    ON diretrizes_embeddings USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- Log rastreável do raciocínio clínico (Chain-of-Thought em etapas)
CREATE TABLE IF NOT EXISTS logs_raciocinio_ia (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id  UUID NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    modelo       TEXT NOT NULL,            -- versão do modelo (rastreabilidade médico-legal)
    etapas       JSONB NOT NULL,           -- passos do CoT
    diretrizes_citadas JSONB,              -- ids/fontes recuperados via RAG
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Correções do médico -> insumo de fine-tuning contínuo
CREATE TABLE IF NOT EXISTS feedback_correcoes (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id  UUID NOT NULL REFERENCES consultas(id) ON DELETE CASCADE,
    campo        TEXT NOT NULL,            -- 'resumo' | 'cid' | 'prescricao' | ...
    valor_ia     TEXT,
    valor_medico TEXT,
    processado   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_feedback_nao_processados
    ON feedback_correcoes (created_at) WHERE processado = FALSE;

-- =====================================================================
-- DOMÍNIO: AUDITORIA (append-only, encadeada por hash)
-- =====================================================================
CREATE TABLE IF NOT EXISTS auditoria (
    id            BIGSERIAL PRIMARY KEY,   -- alto volume
    ator_tipo     TEXT NOT NULL,           -- 'medico' | 'sistema' | 'ia'
    ator_id       UUID,
    acao          TEXT NOT NULL,
    entidade      TEXT,
    entidade_id   UUID,
    detalhe       JSONB,
    modelo_ia     TEXT,                    -- versão do modelo, quando aplicável
    hash_anterior TEXT,
    hash_atual    TEXT,
    registrado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_auditoria_entidade
    ON auditoria (entidade, entidade_id, registrado_em DESC);

-- Encadeamento de hash: cada registro amarra ao anterior (detecção de adulteração)
CREATE OR REPLACE FUNCTION fn_auditoria_hash() RETURNS TRIGGER AS $$
DECLARE
    v_prev TEXT;
BEGIN
    SELECT hash_atual INTO v_prev FROM auditoria ORDER BY id DESC LIMIT 1;
    NEW.hash_anterior := v_prev;
    NEW.hash_atual := encode(
        digest(
            coalesce(v_prev, '') ||
            NEW.ator_tipo || coalesce(NEW.ator_id::text, '') ||
            NEW.acao || coalesce(NEW.entidade, '') ||
            coalesce(NEW.entidade_id::text, '') ||
            coalesce(NEW.detalhe::text, '') ||
            NEW.registrado_em::text,
            'sha256'
        ),
        'hex'
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_auditoria_hash ON auditoria;
CREATE TRIGGER trg_auditoria_hash
    BEFORE INSERT ON auditoria
    FOR EACH ROW EXECUTE FUNCTION fn_auditoria_hash();

-- =====================================================================
-- TRIGGER CRÍTICO: ao validar a consulta, migrar prescrições aprovadas
-- para as medicações contínuas do PCLA (reconciliação automática).
-- =====================================================================
CREATE OR REPLACE FUNCTION fn_atualizar_medicacoes_continuas() RETURNS TRIGGER AS $$
BEGIN
    IF NEW.status = 'validada' AND (OLD.status IS DISTINCT FROM 'validada') THEN
        INSERT INTO medicacoes_continuas
            (paciente_id, medicamento, dosagem, data_inicio, medico_prescritor_id)
        SELECT c.paciente_id, ip.medicamento, ip.dosagem, CURRENT_DATE, c.medico_id
        FROM prescricoes p
        JOIN itens_prescricao ip ON ip.prescricao_id = p.id
        JOIN consultas c ON c.id = p.consulta_id
        WHERE p.consulta_id = NEW.id
          AND p.status = 'validada';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_atualizar_medicacoes ON consultas;
CREATE TRIGGER trg_atualizar_medicacoes
    AFTER UPDATE ON consultas
    FOR EACH ROW EXECUTE FUNCTION fn_atualizar_medicacoes_continuas();
