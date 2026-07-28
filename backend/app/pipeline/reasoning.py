"""Camada 4 — Raciocínio clínico (Chain-of-Thought + RAG).

Executa um CoT em etapas e monta a minuta (resumo, CID sugerido, conduta) e o
semáforo de confiança. O provedor mock é determinístico; os provedores reais
(openai/anthropic) recebem contexto do PCLA + diretrizes recuperadas via RAG.

IMPORTANTE (segurança clínica): a saída é sempre uma SUGESTÃO. A decisão e a
responsabilidade são do médico (Human-in-the-Loop) — ver camada 5.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..config import get_settings
from .ner import Entidade

settings = get_settings()

ETAPAS_COT = [
    "1. Listar sintomas presentes e negados",
    "2. Recuperar contexto do PCLA (medicações, comorbidades, alergias)",
    "3. Levantar hipóteses diagnósticas",
    "4. Recuperar diretrizes relevantes (RAG)",
    "5. Propor conduta alinhada às diretrizes",
    "6. Verificar contraindicações/interações",
    "7. Calcular confiança e definir semáforo",
]


@dataclass
class Raciocinio:
    resumo: str
    cid_sugerido: str | None
    conduta_sugerida: str
    confianca: float
    semaforo: str
    etapas: list[dict] = field(default_factory=list)
    diretrizes_citadas: list[dict] = field(default_factory=list)


class ReasoningProvider:
    def raciocinar(
        self, *, texto: str, entidades: list[Entidade], pcla: dict,
        discrepancias: list[dict],
    ) -> Raciocinio:
        raise NotImplementedError


def _semaforo_por_confianca(conf: float, discrepancias: list[dict]) -> str:
    if any(d["gravidade"] == "vermelho" for d in discrepancias):
        return "vermelho"
    if conf >= 0.8 and not discrepancias:
        return "verde"
    if conf >= 0.5:
        return "amarelo"
    return "vermelho"


class MockReasoning(ReasoningProvider):
    def raciocinar(self, *, texto, entidades, pcla, discrepancias) -> Raciocinio:
        presentes = [e.termo for e in entidades if e.tipo == "sintoma" and e.presente]
        negados = [e.termo for e in entidades if e.tipo == "sintoma" and not e.presente]

        etapas = [
            {"passo": ETAPAS_COT[0],
             "saida": {"presentes": presentes, "negados": negados}},
            {"passo": ETAPAS_COT[1],
             "saida": {"medicacoes": [m["medicamento"] for m in pcla.get("medicacoes_ativas", [])],
                       "comorbidades": [c["descricao"] for c in pcla.get("comorbidades", [])]}},
            {"passo": ETAPAS_COT[2],
             "saida": "Hipóteses derivadas dos sintomas presentes (mock)."},
            {"passo": ETAPAS_COT[3], "saida": "RAG desabilitado no provider mock."},
            {"passo": ETAPAS_COT[4], "saida": "Conduta genérica de seguimento."},
            {"passo": ETAPAS_COT[5],
             "saida": {"discrepancias": [d["tipo"] for d in discrepancias]}},
        ]

        # Confiança simples: cai com nº de discrepâncias e com ausência de sintomas.
        conf = 0.9
        conf -= 0.15 * len(discrepancias)
        if not presentes:
            conf -= 0.2
        conf = max(0.1, min(0.99, conf))
        semaforo = _semaforo_por_confianca(conf, discrepancias)

        resumo = (
            "Consulta registrada. "
            + (f"Queixas: {', '.join(presentes)}. " if presentes else "Sem queixas objetivas extraídas. ")
            + (f"Negados: {', '.join(negados)}. " if negados else "")
        )
        conduta = "Seguimento clínico. " + (
            "Revisar pontos sinalizados antes de validar."
            if discrepancias else "Sem alertas automáticos."
        )
        etapas.append({"passo": ETAPAS_COT[6],
                       "saida": {"confianca": round(conf, 3), "semaforo": semaforo}})

        return Raciocinio(
            resumo=resumo.strip(),
            cid_sugerido=None,
            conduta_sugerida=conduta,
            confianca=round(conf, 3),
            semaforo=semaforo,
            etapas=etapas,
            diretrizes_citadas=[],
        )


class LLMReasoning(ReasoningProvider):  # pragma: no cover - requer API externa
    """Adaptador para LLM (openai/anthropic). Monta o prompt com PCLA +
    diretrizes recuperadas via RAG e faz o parsing estruturado da resposta.
    O import do SDK é tardio para não pesar no MVP."""

    def raciocinar(self, *, texto, entidades, pcla, discrepancias) -> Raciocinio:
        # Estrutura pronta para plugar a chamada real; cai no mock se sem chave.
        if not (settings.openai_api_key or settings.anthropic_api_key):
            return MockReasoning().raciocinar(
                texto=texto, entidades=entidades, pcla=pcla,
                discrepancias=discrepancias,
            )
        raise NotImplementedError(
            "Implemente a chamada ao LLM aqui usando settings.reasoning_provider."
        )


def get_reasoning() -> ReasoningProvider:
    if settings.reasoning_provider in ("openai", "anthropic"):
        return LLMReasoning()
    return MockReasoning()
