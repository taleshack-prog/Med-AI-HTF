# Correções aplicadas à especificação

Este documento registra o que foi ajustado em relação ao documento original
(`IA-MED-Hack-Tech-Farm`) durante a viabilização do projeto — separando
**bugs corrigidos no código**, **correções técnicas** e **correções
regulatórias**. Cada ponto traz a justificativa.

---

## 1. Bugs reais encontrados e corrigidos no código

Ambos foram pegos durante a validação (testes + aplicação do schema num
Postgres real), não em revisão de escritório.

### 1.1 Índice sobre `unaccent()` falhava (schema não subia)
`CREATE INDEX ... (unaccent(nome) ...)` retorna
`ERROR: functions in index expression must be marked IMMUTABLE`, porque
`unaccent()` depende de um dicionário e não é imutável por padrão. É uma
pegadinha clássica do PostgreSQL.

**Correção:** criamos um wrapper imutável e indexamos por ele
(`db/00_extensions.sql`):

```sql
CREATE OR REPLACE FUNCTION f_unaccent(text)
RETURNS text AS $$ SELECT public.unaccent('public.unaccent', $1) $$
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT;
```

### 1.2 Filtro de telemedicina não removia acentos
As *red flags* estavam sem acento (`"dor toracica"`), mas a queixa do usuário
vinha acentuada (`"dor torácica"`), então o bloqueio **não disparava** —
justamente o oposto do comportamento seguro esperado.

**Correção:** normalização de acentos (NFD) antes da comparação, em
`app/pipeline/telemed.py`. Coberto por teste.

### 1.3 Driver retornando `bytes` em locale não-UTF8
Em ambientes com locale não-UTF8, o psycopg pode devolver texto como `bytes`,
quebrando o parsing de versão do SQLAlchemy.

**Correção:** `?client_encoding=utf8` fixado na connection string padrão.

---

## 2. Correções técnicas

### 2.1 NLP clínico: usar modelos pt-BR, não em inglês
A especificação indicava **BioBERT** e um spell-checker com **PubMedBERT** —
ambos treinados em **inglês**. Para narrativas clínicas em **português
brasileiro** isso degrada muito o desempenho.

**Recomendação:** família **BioBERTpt / clinicalnerpt** (PUCPR, treinada no
corpus brasileiro SemClinBr; 13 modelos de entidades clínicas compatíveis com
UMLS). Alternativa moderna de encoder: **Albertina PT-BR**. O código já aponta
o provider `biobertpt` para `pucpr/clinicalnerpt-*`.

### 2.2 Base de interações medicamentosas: DrugBank tem custo/licença
A **DrugBank API** é de **licenciamento comercial** (não é gratuita para uso
em produto). Convém não depender exclusivamente dela.

**Recomendação:** para o mercado brasileiro, considerar **Bulário
Eletrônico/ANVISA** e **RENAME**, além de bases de interação licenciáveis. O
MVP usa uma base-exemplo isolada em `app/pipeline/prescricao.py`, fácil de
trocar pela fonte definitiva.

### 2.3 Contradição arquitetural: E2EE **e** IA ouvindo o mesmo áudio
A spec promete **telemedicina com E2EE (WebRTC)** e, ao mesmo tempo, **IA
transcrevendo/analisando** a consulta no servidor. Não é possível ter
**criptografia fim-a-fim verdadeira** e processamento do mesmo fluxo no
servidor — o ponto onde a IA lê o áudio quebra o E2EE por definição.

**Recomendação (ser explícito no design):**
- O transporte médico↔paciente pode ser E2EE (WebRTC/DTLS-SRTP).
- A transcrição/IA é um **participante autorizado** do fluxo; documente isso
  como "criptografado em trânsito e em repouso, com processamento por
  componente autorizado", **não** como E2EE puro.
- Consentimento específico para gravação/processamento de áudio (já modelado na
  tabela `consentimentos`, finalidade `gravacao_audio`).

### 2.4 Assinatura ICP-Brasil é client-side
A assinatura ICP-Brasil real ocorre com o **certificado do médico (A1/A3)** no
cliente ou via provedor de assinatura — o servidor não deve manipular a chave
privada. O MVP registra o **hash SHA-256 do conteúdo canônico** como âncora de
integridade; a assinatura em si é ponto de integração (ver `ROADMAP`).

### 2.5 Modelo do "motor de raciocínio" desatualizado
A tabela da spec fixava `Claude 3.5 / GPT-4o`. Como modelos evoluem rápido, o
código **não fixa** o modelo: `REASONING_PROVIDER` + `MODELO_VERSAO` são
configuráveis, e a **versão do modelo usada fica registrada na auditoria** para
rastreabilidade médico-legal — que é o que realmente importa.

---

## 3. Correções regulatórias (Brasil)

> Verificado em jul/2026. Regulação muda; confirme a norma vigente antes de ir
> a produção.

### 3.1 Telemedicina — CFM 2.314/2022 segue vigente, com limites
- É o marco vigente da telemedicina (junto da Lei 14.510/2022, que altera a
  Lei 8.080).
- **Padrão-ouro é o presencial**; a telemedicina é **ato complementar**.
- **Doença crônica / acompanhamento longo:** exige consulta **presencial** com
  o médico assistente em **intervalos não superiores a 180 dias**.

**Impacto no produto:** o cenário "atender do congresso" precisa respeitar esse
limite. Sugestão: o sistema deve **alertar** quando o paciente crônico está há
>180 dias sem presencial (regra fácil de adicionar sobre a tabela `consultas`).

### 3.2 Documentos médicos — Atesta CFM (Res. 2.381/2024 e 2.382/2024)
Atestados e documentos médicos passaram a exigir emissão pela plataforma
**Atesta CFM** (ou sistemas integrados ao seu barramento). Se o produto emitir
atestados, precisa integrar esse ecossistema — não basta ICP-Brasil.

### 3.3 LGPD (Lei 13.709/2018) — dado sensível de saúde
- Dado de saúde é **sensível** (Art. 11): exige base legal explícita. Modelamos
  `consentimentos` por finalidade e `soft delete` (direito ao esquecimento).
- Trilha de auditoria **imutável com hash encadeado** já implementada
  (`db/01_schema.sql`, tabela `auditoria` + trigger).
- Recomendações adicionais para produção: minimização de dados, DPIA/relatório
  de impacto, política de retenção, e controle de acesso por vínculo
  médico↔paciente (tabela `medico_paciente` já existe para isso).

### 3.4 Software como Dispositivo Médico (SaMD)
Apoio à decisão clínica pode se enquadrar como **SaMD** sujeito à **ANVISA**
(RDC de dispositivos/software). Avaliar enquadramento e classe de risco antes
de comercializar. O aviso já consta na `LICENSE`.

---

## 4. Resumo do que mudou de postura

| Tema | Spec original | Neste repositório |
|---|---|---|
| NER clínico | BioBERT/PubMedBERT (inglês) | BioBERTpt/clinicalnerpt (pt-BR) |
| Interações | DrugBank (fixo) | Base plugável (DrugBank/ANVISA/RENAME) |
| Criptografia | "E2EE" + IA no servidor | Trânsito+repouso com processador autorizado |
| Modelo LLM | Claude 3.5/GPT-4o (fixo) | Configurável + versão auditada |
| Telemedicina | Ausências eventuais | + regra dos 180 dias (crônicos) |
| Documentos | ICP-Brasil | ICP-Brasil + Atesta CFM |
| Assinatura | servidor | client-side + hash de integridade |
