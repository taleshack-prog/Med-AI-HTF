# Med-AI-HTF · Sistema de Apoio ao Consultório com IA

MVP **executável** do sistema Hack Tech Farm: uma plataforma de apoio à decisão
clínica em que a IA escuta a consulta, estrutura os dados, cruza com o histórico
do paciente e gera minutas de prontuário/prescrição — **sempre com o médico como
validador final** (Human-in-the-Loop).

Este repositório transforma a especificação técnica em código que roda de ponta a
ponta, sem GPU nem chaves de API (provedores de IA em modo `mock`), e com hooks
prontos para plugar os modelos reais.

> ⚠️ Protótipo/MVP. Não é dispositivo médico certificado. Toda saída da IA é
> sugestão sujeita à validação de um profissional habilitado. Ver `LICENSE` e
> `docs/CORRECOES.md`.

---

## Arquitetura em uma frase

Áudio → **ASR** → **NER + NegEx** → **cruzamento com o PCLA** → **raciocínio
clínico (CoT + RAG)** → **validação do médico**, com trilha de auditoria imutável
e o **PCLA** (Perfil Clínico Longitudinal Agregado) como âncora de verdade.

O detalhamento está em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

## Pilha tecnológica

| Camada | Tecnologia |
|---|---|
| API | FastAPI + Uvicorn |
| Banco | PostgreSQL 16 + `pgvector` (busca vetorial p/ RAG) |
| Acesso a dados | SQLAlchemy Core (SQL explícito) |
| Auth | JWT + bcrypt |
| ASR (opcional) | Whisper large-v3 (`faster-whisper`) |
| NER clínico pt-BR (opcional) | **BioBERTpt / clinicalnerpt** (PUCPR) |
| Raciocínio (opcional) | LLM via OpenAI/Anthropic |
| Frontend demo | HTML/JS puro (Nginx) |

---

## Como rodar

### Opção A — Docker (recomendada)

```bash
git clone https://github.com/taleshack-prog/Med-AI-HTF.git
cd Med-AI-HTF
docker compose up --build
```

- API:        http://localhost:8000  (docs interativa em `/docs`)
- Frontend:   http://localhost:8080
- Postgres:   localhost:5432 (medai/medai)

O schema, o seed e a senha do médico demo são aplicados automaticamente.

### Opção B — Local (venv)

Requer um PostgreSQL 16 com `pgvector` acessível.

```bash
# 1) Banco
createdb medai
psql -d medai -f db/00_extensions.sql
psql -d medai -f db/01_schema.sql
psql -d medai -f db/02_seed.sql

# 2) Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL="postgresql+psycopg://medai:medai@localhost:5432/medai?client_encoding=utf8"

# 3) Senha do médico demo
cd .. && python scripts/bootstrap.py

# 4) Subir a API
cd backend && uvicorn app.main:app --reload
```

Abra `frontend/index.html` no navegador (ajuste a "API base" se necessário).

---

## Credenciais de demonstração

| Campo | Valor |
|---|---|
| E-mail | `ana@htf.example` |
| Senha | `demo1234` |

O paciente demo (João da Silva) já vem com **Losartana** ativa e **alergia grave
a Dipirona** — exatamente o cenário do pitch para demonstrar a detecção de
discrepância e o bloqueio de prescrição.

---

## Fluxo de demonstração (o que ver)

1. **Login** → token JWT.
2. **PCLA** → medicações contínuas, alergias, comorbidades, alertas.
3. **Consulta**: cole "não uso nenhuma medicação, tenho tosse mas não febre".
   - A IA extrai `tosse` (presente) e `febre` (**negada** via NegEx).
   - Cruza com o PCLA e sinaliza **discrepância de adesão** (Losartana).
   - Retorna minuta + **semáforo** (verde/amarelo/vermelho) + confiança + os
     7 passos do Chain-of-Thought.
4. **Prescrição** de Dipirona → **verificação vermelha** (alergia grave).
5. **Assinatura** → hash SHA-256 de integridade do documento.
6. **Telemedicina**: "dor torácica" em paciente hipertenso → **bloqueio** com
   orientação de buscar atendimento presencial.

---

## Testes

```bash
cd backend
pytest -q                 # 7 testes unitários do pipeline (sem banco/GPU)
python -m tests.smoke     # smoke test end-to-end (requer banco com schema+seed)
```

A CI (`.github/workflows/ci.yml`) sobe Postgres+pgvector e roda ambos a cada push.

---

## Ativando os provedores de IA reais

Tudo é configurável por variável de ambiente (ver `.env.example`):

```env
ASR_PROVIDER=whisper        # requer faster-whisper + modelo pt-BR
NER_PROVIDER=biobertpt      # requer transformers + torch
REASONING_PROVIDER=openai   # requer OPENAI_API_KEY
```

Descomente as dependências correspondentes em `backend/requirements.txt`.

---

## Estrutura

```
Med-AI-HTF/
├── db/                     # schema do PCLA, índices, triggers, seed, documentos
├── backend/
│   ├── app/
│   │   ├── pipeline/       # asr, ner(+negex), pcla, reasoning(cot+rag), prescricao, telemed
│   │   ├── routers/        # auth, pacientes, consultas, prescricoes, telemedicina, documentos
│   │   ├── main.py  config.py  database.py  security.py  audit.py  migrations.py
│   └── tests/              # unit + smoke
├── frontend/               # app multitela (SPA em JS puro, sem build)
├── scripts/bootstrap.py    # senha demo
├── docs/                   # ARQUITETURA, CORRECOES, ROADMAP
└── docker-compose.yml
```

## Telas do app (o "consultório no browser")

- **Login** — autenticação do médico.
- **Pacientes** — lista com busca (nome/CPF, sem acento) e cadastro de novo paciente.
- **Fichário do paciente** — abas de Visão geral (alergias, comorbidades, alertas),
  Medicações contínuas, Exames/laudos, Documentos (upload/download) e Histórico
  de consultas. Banner de alertas de risco no topo.
- **Consulta / Transcrição** — transcrição → processamento pela IA (sintomas com
  NegEx, discrepâncias, minuta com semáforo e CoT), prescrição com checagem
  farmacológica + assinatura, e triagem de telemedicina — tudo com validação do
  médico.
- **Consulta arquivada** — visão somente-leitura da transcrição, minuta, sintomas
  e raciocínio.

## Documentação

- [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md) — camadas, fluxos e o PCLA.
- [`docs/CORRECOES.md`](docs/CORRECOES.md) — **o que foi corrigido** na especificação (técnico + regulatório).
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — fases e o que falta para produção.

## Licença

MIT (com aviso de uso clínico) — ver [`LICENSE`](LICENSE).
