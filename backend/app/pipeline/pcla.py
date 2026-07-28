"""Camada 3 — Cruzamento e contexto (PCLA).

Confronta as entidades extraídas com o histórico longitudinal do paciente e
gera discrepâncias/alertas. Cenário-chave: paciente relata não usar medicação,
mas o PCLA registra Losartana -> discrepância de adesão.
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from .ner import Entidade


def carregar_pcla(db: Session, paciente_id: str) -> dict:
    """Carrega o contexto clínico relevante do paciente (usado na abertura)."""
    alergias = db.execute(
        text("SELECT substancia, gravidade FROM alergias WHERE paciente_id=:p"),
        {"p": paciente_id},
    ).mappings().all()
    medicacoes = db.execute(
        text(
            "SELECT medicamento, dosagem FROM medicacoes_continuas "
            "WHERE paciente_id=:p AND ativo"
        ),
        {"p": paciente_id},
    ).mappings().all()
    comorbidades = db.execute(
        text("SELECT descricao, cid FROM comorbidades WHERE paciente_id=:p"),
        {"p": paciente_id},
    ).mappings().all()
    alertas = db.execute(
        text(
            "SELECT titulo, detalhe FROM alertas_permanentes "
            "WHERE paciente_id=:p AND ativo"
        ),
        {"p": paciente_id},
    ).mappings().all()
    return {
        "alergias": [dict(a) for a in alergias],
        "medicacoes_ativas": [dict(m) for m in medicacoes],
        "comorbidades": [dict(c) for c in comorbidades],
        "alertas_permanentes": [dict(a) for a in alertas],
    }


def detectar_discrepancias(
    entidades: list[Entidade], pcla: dict, texto: str
) -> list[dict]:
    """Regras de reconciliação. Retorna lista de discrepâncias para o médico."""
    discrepancias: list[dict] = []
    texto_norm = texto.lower()

    mencionou_medicamento = any(e.tipo == "medicamento" for e in entidades)
    negou_medicacao = any(
        frag in texto_norm
        for frag in ["não uso", "nao uso", "não tomo", "nao tomo",
                     "sem medicação", "sem medicacao", "nenhuma medicação",
                     "nenhuma medicacao"]
    )

    # 1) Adesão: PCLA tem medicação ativa mas paciente nega/omite
    for med in pcla.get("medicacoes_ativas", []):
        nome = med["medicamento"].lower()
        citado = nome in texto_norm
        if not citado and (negou_medicacao or not mencionou_medicamento):
            discrepancias.append({
                "tipo": "adesao_medicamentosa",
                "gravidade": "amarelo",
                "descricao": (
                    f"PCLA registra uso contínuo de {med['medicamento']} "
                    f"({med.get('dosagem') or 's/ dosagem'}), mas o paciente não "
                    f"o mencionou. Investigar adesão ao tratamento."
                ),
            })

    # 2) Alergia: sintoma/medicamento citado colide com alergia grave conhecida
    for alg in pcla.get("alergias", []):
        if alg["substancia"].lower() in texto_norm:
            discrepancias.append({
                "tipo": "alergia_conhecida",
                "gravidade": "vermelho" if alg["gravidade"] in ("grave", "anafilatica")
                             else "amarelo",
                "descricao": (
                    f"Menção a {alg['substancia']} — paciente tem alergia "
                    f"registrada (gravidade: {alg['gravidade']})."
                ),
            })

    return discrepancias
