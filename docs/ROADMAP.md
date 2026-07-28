# Roadmap

Segue as três fases da especificação, marcando o que **este MVP já entrega** e o
que falta para produção.

## Fase 1 — Meses 1–2 · MVP presencial
**Objetivo:** transcrição + extração + prontuário automático.

- [x] Pipeline de 5 camadas com providers `mock` (roda sem GPU/API)
- [x] Schema do PCLA (PostgreSQL + pgvector) com índices e triggers
- [x] NER + **NegEx** (negação) — provider mock determinístico
- [x] Cruzamento com PCLA e detecção de discrepâncias
- [x] Semáforo de validação (verde/amarelo/vermelho) + confiança
- [x] Auth JWT, consentimento LGPD, auditoria imutável
- [x] Frontend de demonstração + smoke test end-to-end + CI
- [ ] ASR real (Whisper large-v3 pt-BR) plugado — hook pronto (`asr.py`)
- [ ] NER real (BioBERTpt/clinicalnerpt) plugado — hook pronto (`ner.py`)
- [ ] Captura de áudio no cliente (WebRTC/gravação) e envio multipart

## Fase 2 — Meses 3–4 · PCLA completo + prescrição
**Objetivo:** integração total do PCLA e prescrição com checagem de interações.

- [x] Checagem farmacológica (alergia/duplicidade/interação/contraindicação)
- [x] Reconciliação automática de medicações (trigger na validação)
- [x] Hash de integridade da prescrição
- [x] Fichário do paciente: alergias, comorbidades, medicações, exames
- [x] Upload/download de documentos (exames, laudos, PDFs) e histórico arquivado
- [ ] Base de interações definitiva (DrugBank licenciado **ou** ANVISA/RENAME)
- [ ] RAG populado com diretrizes reais (Ministério da Saúde, sociedades) e
      pipeline de embeddings
- [ ] LLM real no raciocínio (`reasoning.py`) com parsing estruturado
- [ ] Assinatura ICP-Brasil client-side (A1/A3) e/ou provedor de assinatura
- [ ] Integração **Atesta CFM** para documentos médicos

## Fase 3 — Meses 5–6 · Telemedicina + ajustes finos
**Objetivo:** módulo de telemedicina e validação com beta testers.

- [x] Filtro de segurança da telemedicina (red flags + histórico)
- [x] Modelo de sessões/QoS no schema
- [ ] WebRTC ponta a ponta (sinalização, DTLS-SRTP, TURN)
- [ ] Regra dos **180 dias** para crônicos (alerta de presencial)
- [ ] Loop de fine-tuning consumindo `feedback_correcoes`
- [ ] Painel de métricas do modelo (`metricas_modelo`)

## Trilhas transversais (produção)

- **Conformidade:** DPIA/LGPD, enquadramento SaMD/ANVISA, política de retenção.
- **Observabilidade:** logs estruturados, métricas (Prometheus/Grafana), alertas.
- **Qualidade clínica:** avaliação com médicos, métricas de precisão do NER e de
  utilidade das sugestões (a "pergunta central" do beta: reduziu tempo de
  documentação? as sugestões são úteis? o que falta?).
- **Escala:** migrar módulos críticos (ASR, raciocínio) para serviços dedicados
  quando a carga justificar.
