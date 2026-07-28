-- =====================================================================
-- Med-AI-HTF · Extensões necessárias
-- =====================================================================
-- pgvector      -> busca vetorial semântica (RAG / recuperação de contexto)
-- unaccent      -> normalização de acentos em buscas textuais
-- pg_trgm       -> similaridade textual (nomes de pacientes, medicamentos)
-- pgcrypto      -> hashing (SHA-256) para trilha de auditoria e integridade
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- unaccent() não é IMMUTABLE por padrão (depende de dicionário), logo não pode
-- ser usada diretamente em índices. Criamos um wrapper IMMUTABLE apontando
-- explicitamente para o dicionário, tornando-a indexável.
CREATE OR REPLACE FUNCTION f_unaccent(text)
RETURNS text AS $$
    SELECT public.unaccent('public.unaccent', $1)
$$ LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT;
