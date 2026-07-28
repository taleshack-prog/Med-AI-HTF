"""Consultas — orquestra o pipeline de 5 camadas e a validação médica."""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..database import get_db
from ..pipeline import asr as asr_mod
from ..pipeline import ner as ner_mod
from ..pipeline import reasoning as reason_mod
from ..pipeline.pcla import carregar_pcla, detectar_discrepancias
from ..security import medico_atual

router = APIRouter(prefix="/api/consultas", tags=["consultas"])
settings = get_settings()


class ConsultaIn(BaseModel):
    paciente_id: str
    modalidade: str = "presencial"       # presencial | telemedicina
    texto: str | None = None             # transcrição já pronta (mock)
    # (áudio real seria multipart; omitido no MVP para simplicidade)


class ValidacaoIn(BaseModel):
    status: str                          # validada | ajustada | rejeitada
    resumo_ia: str | None = None         # médico pode ajustar
    cid_sugerido: str | None = None
    conduta_sugerida: str | None = None


@router.post("")
def processar_consulta(
    dados: ConsultaIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Recebe a fala/transcrição e devolve a minuta gerada pela IA
    (status 'pendente' de validação)."""
    # Verifica consentimento para gravação/tratamento
    consent = db.execute(
        text(
            "SELECT 1 FROM consentimentos "
            "WHERE paciente_id=:p AND finalidade='tratamento' "
            "AND concedido AND revogado_em IS NULL"
        ),
        {"p": dados.paciente_id},
    ).first()
    if not consent:
        raise HTTPException(403, "Sem consentimento de tratamento registrado (LGPD).")

    # Camada 1 — ASR
    transcricao = asr_mod.get_asr().transcrever(audio_bytes=None, texto=dados.texto)

    # Camada 2 — NER + NegEx
    entidades = ner_mod.get_ner().extrair(transcricao)

    # Camada 3 — Cruzamento com PCLA
    pcla = carregar_pcla(db, dados.paciente_id)
    discrepancias = detectar_discrepancias(entidades, pcla, transcricao)

    # Camada 4 — Raciocínio clínico (CoT + RAG)
    rac = reason_mod.get_reasoning().raciocinar(
        texto=transcricao, entidades=entidades, pcla=pcla,
        discrepancias=discrepancias,
    )

    # Persistência da consulta (status pendente -> Camada 5 valida)
    row = db.execute(
        text(
            """
            INSERT INTO consultas
                (paciente_id, medico_id, modalidade, transcricao, resumo_ia,
                 cid_sugerido, conduta_sugerida, status, semaforo, confianca)
            VALUES
                (:p, :m, :mod, :tr, :resumo, :cid, :conduta,
                 'pendente', :sem, :conf)
            RETURNING id
            """
        ),
        {"p": dados.paciente_id, "m": medico_id, "mod": dados.modalidade,
         "tr": transcricao, "resumo": rac.resumo, "cid": rac.cid_sugerido,
         "conduta": rac.conduta_sugerida, "sem": rac.semaforo,
         "conf": rac.confianca},
    ).mappings().first()
    consulta_id = str(row["id"])

    # Sintomas extraídos
    for e in entidades:
        if e.tipo == "sintoma":
            db.execute(
                text(
                    "INSERT INTO sintomas_extraidos "
                    "(consulta_id, termo, presente, trecho_fonte) "
                    "VALUES (:c, :t, :pr, :fr)"
                ),
                {"c": consulta_id, "t": e.termo, "pr": e.presente,
                 "fr": e.trecho_fonte},
            )

    # Log rastreável do raciocínio (médico-legal)
    db.execute(
        text(
            "INSERT INTO logs_raciocinio_ia "
            "(consulta_id, modelo, etapas, diretrizes_citadas) "
            "VALUES (:c, :mod, CAST(:et AS JSONB), CAST(:dc AS JSONB))"
        ),
        {"c": consulta_id, "mod": settings.modelo_versao,
         "et": json.dumps(rac.etapas, ensure_ascii=False),
         "dc": json.dumps(rac.diretrizes_citadas, ensure_ascii=False)},
    )

    audit.registrar(db, ator_tipo="ia", acao="gerar_minuta",
                    entidade="consultas", entidade_id=consulta_id,
                    modelo_ia=settings.modelo_versao,
                    detalhe={"semaforo": rac.semaforo, "confianca": rac.confianca})
    db.commit()

    return {
        "consulta_id": consulta_id,
        "transcricao": transcricao,
        "sintomas": [
            {"termo": e.termo, "tipo": e.tipo, "presente": e.presente}
            for e in entidades
        ],
        "discrepancias": discrepancias,
        "minuta": {
            "resumo": rac.resumo,
            "cid_sugerido": rac.cid_sugerido,
            "conduta": rac.conduta_sugerida,
            "semaforo": rac.semaforo,
            "confianca": rac.confianca,
        },
        "cot": rac.etapas,
    }


@router.get("/{consulta_id}")
def obter_consulta(
    consulta_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    row = db.execute(
        text("SELECT * FROM consultas WHERE id=:c"), {"c": consulta_id}
    ).mappings().first()
    if not row:
        raise HTTPException(404, "Consulta nao encontrada")
    sintomas = db.execute(
        text("SELECT termo, presente FROM sintomas_extraidos WHERE consulta_id=:c"),
        {"c": consulta_id},
    ).mappings().all()
    cot = db.execute(
        text("SELECT modelo, etapas FROM logs_raciocinio_ia "
             "WHERE consulta_id=:c ORDER BY created_at DESC LIMIT 1"),
        {"c": consulta_id},
    ).mappings().first()
    return {
        **dict(row),
        "sintomas": [dict(s) for s in sintomas],
        "raciocinio": dict(cot) if cot else None,
    }


@router.post("/{consulta_id}/validar")
def validar_consulta(
    consulta_id: str,
    dados: ValidacaoIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Camada 5 — o médico é o validador final. Registra correções para
    fine-tuning e dispara a reconciliação de medicações (trigger no banco)."""
    if dados.status not in ("validada", "ajustada", "rejeitada"):
        raise HTTPException(400, "status inválido")

    atual = db.execute(
        text("SELECT resumo_ia, cid_sugerido, conduta_sugerida "
             "FROM consultas WHERE id=:c"),
        {"c": consulta_id},
    ).mappings().first()
    if not atual:
        raise HTTPException(404, "Consulta não encontrada")

    # Registra correções do médico (insumo de fine-tuning contínuo)
    campos = {
        "resumo": (atual["resumo_ia"], dados.resumo_ia),
        "cid": (atual["cid_sugerido"], dados.cid_sugerido),
        "conduta": (atual["conduta_sugerida"], dados.conduta_sugerida),
    }
    for campo, (valor_ia, valor_medico) in campos.items():
        if valor_medico is not None and valor_medico != valor_ia:
            db.execute(
                text(
                    "INSERT INTO feedback_correcoes "
                    "(consulta_id, campo, valor_ia, valor_medico) "
                    "VALUES (:c, :campo, :vi, :vm)"
                ),
                {"c": consulta_id, "campo": campo,
                 "vi": valor_ia, "vm": valor_medico},
            )

    db.execute(
        text(
            """
            UPDATE consultas SET
                status = CAST(:st AS status_validacao),
                resumo_ia = COALESCE(:resumo, resumo_ia),
                cid_sugerido = COALESCE(:cid, cid_sugerido),
                conduta_sugerida = COALESCE(:conduta, conduta_sugerida),
                validada_por = :m, validada_em = now(),
                encerrada_em = now()
            WHERE id = :c
            """
        ),
        {"st": dados.status, "resumo": dados.resumo_ia, "cid": dados.cid_sugerido,
         "conduta": dados.conduta_sugerida, "m": medico_id, "c": consulta_id},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao=f"consulta_{dados.status}", entidade="consultas",
                    entidade_id=consulta_id)
    db.commit()
    return {"consulta_id": consulta_id, "status": dados.status}
