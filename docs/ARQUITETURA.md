# Arquitetura

O sistema é um **monólito modular** (adequado ao MVP e à Fase 1 do roadmap),
organizado em torno do **PCLA** — o Perfil Clínico Longitudinal Agregado — que
funciona como âncora de verdade para todas as inferências da IA.

> A spec descreve 7 microsserviços. Para o MVP, um monólito modular com os
> módulos bem separados (`app/pipeline/*`) é mais simples de operar e evoluir;
> cada módulo pode virar um serviço quando a escala justificar.

## Pipeline de 5 camadas

```
   áudio/transcrição
        │
        ▼
 ┌──────────────┐  Camada 1 · ASR + pós-processamento
 │  asr.py      │  Whisper large-v3 (mock aceita texto direto)
 └──────┬───────┘
        ▼
 ┌──────────────┐  Camada 2 · Extração estruturada
 │  ner.py      │  NER clínico (BioBERTpt) + NegEx (negação)
 └──────┬───────┘  "não tenho febre" -> febre / presente=false
        ▼
 ┌──────────────┐  Camada 3 · Cruzamento e contexto
 │  pcla.py     │  compara entidades × histórico -> discrepâncias
 └──────┬───────┘  (ex.: nega medicação × Losartana ativa)
        ▼
 ┌──────────────┐  Camada 4 · Raciocínio clínico
 │ reasoning.py │  Chain-of-Thought (7 passos) + RAG (pgvector)
 └──────┬───────┘  -> minuta, CID, conduta, confiança, semáforo
        ▼
 ┌──────────────┐  Camada 5 · Validação médica (Human-in-the-Loop)
 │ routers/     │  semáforo verde/amarelo/vermelho; médico valida/ajusta
 │ consultas.py │  correções -> feedback_correcoes (fine-tuning)
 └──────────────┘
```

Módulo auxiliar: `telemed.py` — filtro de segurança que avalia a adequação do
caso ao atendimento remoto (red flags + histórico do PCLA).

## O PCLA

Não é um prontuário estático: é uma base dinâmica. Componentes (em
`db/01_schema.sql`):

- **Demográficos, alergias (com gravidade), comorbidades, alertas permanentes**
- **Medicações contínuas** (lista ativa, reconciliada automaticamente por
  trigger quando o médico valida a consulta)
- **Consultas** (resumo de IA, CID, conduta, status de validação, semáforo)
- **Exames/laudos** e **encaminhamentos**
- **Diretrizes (RAG)**: `diretrizes_embeddings` com `vector(1536)` e índice
  IVFFlat para busca semântica

### Índices que importam

| Índice | Uso |
|---|---|
| `idx_consultas_paciente_data` | carregar o histórico ao abrir a consulta (consulta mais frequente) |
| `idx_consultas_pendentes_validacao` (parcial) | dashboard de validações do médico |
| `idx_alergias_paciente_grave` (parcial) | alertas de risco na abertura |
| `idx_medicacoes_continuas_ativas` (parcial) | reconciliação medicamentosa |
| `idx_diretrizes_embeddings_vector` (IVFFlat) | busca semântica do RAG |
| `idx_feedback_nao_processados` (parcial) | pipeline de fine-tuning contínuo |

## Segurança e auditoria

- **Auth** por JWT (bcrypt nas senhas); acesso a paciente pressupõe vínculo
  (`medico_paciente`).
- **Consentimento** por finalidade (LGPD) verificado antes de processar
  consulta/telemedicina.
- **Auditoria imutável**: cada evento é encadeado por **hash SHA-256** ao
  anterior (trigger `fn_auditoria_hash`), permitindo detectar adulteração.
- **Rastreabilidade médico-legal**: a versão do modelo de IA fica registrada em
  `logs_raciocinio_ia` e na auditoria.

## Fluxo end-to-end (resumo)

1. `POST /api/consultas` — verifica consentimento → ASR → NER/NegEx → carrega
   PCLA → discrepâncias → CoT/RAG → grava consulta `pendente` + sintomas + log
   de raciocínio → auditoria.
2. `POST /api/prescricoes` — checagem farmacológica (alergia/duplicidade/
   interação/contraindicação) contra o PCLA.
3. `POST /api/prescricoes/{id}/assinar` — hash de integridade.
4. `POST /api/consultas/{id}/validar` — médico valida; correções viram feedback;
   trigger migra prescrições aprovadas para medicações contínuas.
5. `POST /api/telemedicina/triagem` — filtro de segurança.

## Portas e serviços (Docker)

| Serviço | Porta | Descrição |
|---|---|---|
| `db` | 5432 | PostgreSQL 16 + pgvector (init automático) |
| `backend` | 8000 | FastAPI (`/docs` para a API interativa) |
| `frontend` | 8080 | demo estática |
