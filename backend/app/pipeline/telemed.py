"""Filtro de segurança da telemedicina.

Avalia se o caso é adequado ao atendimento remoto. Combina sinais de alta
gravidade (red flags) com o histórico do PCLA. Retorna um score 0..1 e a
decisão. Se incompatível, a interface deve exibir banner obrigatório de
redirecionamento ao presencial/emergência.

Observação regulatória (CFM 2.314/2022): o padrão-ouro é o atendimento
presencial e a telemedicina é ato complementar. Doenças crônicas exigem
consulta presencial em intervalos não superiores a 180 dias — ver
docs/CORRECOES.md.
"""
from __future__ import annotations

import unicodedata


def _normalizar(texto: str) -> str:
    texto = texto.lower()
    return "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )


RED_FLAGS = {
    "dor toracica": "Dor torácica pode indicar síndrome coronariana aguda.",
    "dor no peito": "Dor no peito requer avaliação presencial.",
    "falta de ar": "Dispneia significativa exige avaliação presencial.",
    "dispneia": "Dispneia significativa exige avaliação presencial.",
    "desmaio": "Síncope requer avaliação presencial.",
    "sangramento": "Sangramento ativo requer avaliação presencial.",
    "convulsao": "Convulsão requer avaliação presencial.",
    "confusao mental": "Alteração de consciência requer avaliação presencial.",
}


def avaliar_compatibilidade(*, texto: str, pcla: dict) -> dict:
    texto_norm = _normalizar(texto)
    motivos: list[str] = []
    score = 1.0

    for flag, motivo in RED_FLAGS.items():
        if flag in texto_norm:
            motivos.append(motivo)
            score -= 0.5

    # Combinações agravadas pelo histórico (ex.: dor torácica + hipertensão)
    comorb = _normalizar(" ".join(c["descricao"] for c in pcla.get("comorbidades", [])))
    if ("dor toracica" in texto_norm or "dor no peito" in texto_norm) and \
       ("hipertens" in comorb):
        motivos.append("Dor torácica em paciente hipertenso — alto risco.")
        score -= 0.3

    score = max(0.0, min(1.0, score))
    compativel = score >= 0.6 and not motivos
    return {
        "score": round(score, 3),
        "compativel_remoto": compativel,
        "motivo_bloqueio": None if compativel else " ".join(motivos),
    }
