"""Telemedicina — filtro de segurança (adequação ao atendimento remoto)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..pipeline.pcla import carregar_pcla
from ..pipeline.telemed import avaliar_compatibilidade
from ..security import medico_atual

router = APIRouter(prefix="/api/telemedicina", tags=["telemedicina"])


class TriagemIn(BaseModel):
    paciente_id: str
    consulta_id: str
    queixa: str


@router.post("/triagem")
def triagem(
    dados: TriagemIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Avalia se o caso é compatível com atendimento remoto.
    Se não for, retorna o motivo para exibir o banner obrigatório."""
    consent = db.execute(
        text("SELECT 1 FROM consentimentos WHERE paciente_id=:p "
             "AND finalidade='telemedicina' AND concedido AND revogado_em IS NULL"),
        {"p": dados.paciente_id},
    ).first()
    if not consent:
        raise HTTPException(403, "Sem consentimento para telemedicina (LGPD/CFM).")

    pcla = carregar_pcla(db, dados.paciente_id)
    resultado = avaliar_compatibilidade(texto=dados.queixa, pcla=pcla)

    db.execute(
        text(
            "INSERT INTO sessoes_telemedicina "
            "(consulta_id, score_compatibilidade, compativel_remoto, motivo_bloqueio) "
            "VALUES (:c, :s, :ok, :mot)"
        ),
        {"c": dados.consulta_id, "s": resultado["score"],
         "ok": resultado["compativel_remoto"], "mot": resultado["motivo_bloqueio"]},
    )
    audit.registrar(db, ator_tipo="sistema", acao="triagem_telemedicina",
                    entidade="consultas", entidade_id=dados.consulta_id,
                    detalhe=resultado)
    db.commit()
    return resultado
