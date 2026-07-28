"""Prescrições — checagem farmacológica e assinatura (ICP-Brasil)."""
import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..pipeline.pcla import carregar_pcla
from ..pipeline.prescricao import verificar
from ..security import medico_atual

router = APIRouter(prefix="/api/prescricoes", tags=["prescricoes"])


class ItemPrescricao(BaseModel):
    medicamento: str
    dosagem: str | None = None
    posologia: str | None = None
    origem_ia: bool = True


class PrescricaoIn(BaseModel):
    consulta_id: str
    paciente_id: str
    itens: list[ItemPrescricao]


@router.post("")
def criar_prescricao(
    dados: PrescricaoIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Cria a prescrição e roda a checagem farmacológica contra o PCLA."""
    pcla = carregar_pcla(db, dados.paciente_id)
    itens = [i.model_dump() for i in dados.itens]
    verificacoes = verificar(itens=itens, pcla=pcla)

    row = db.execute(
        text(
            "INSERT INTO prescricoes (consulta_id, paciente_id, medico_id, status) "
            "VALUES (:c, :p, :m, 'pendente') RETURNING id"
        ),
        {"c": dados.consulta_id, "p": dados.paciente_id, "m": medico_id},
    ).mappings().first()
    prescricao_id = str(row["id"])

    for it in dados.itens:
        db.execute(
            text(
                "INSERT INTO itens_prescricao "
                "(prescricao_id, medicamento, dosagem, posologia, origem_ia) "
                "VALUES (:pr, :med, :dos, :pos, :oia)"
            ),
            {"pr": prescricao_id, "med": it.medicamento, "dos": it.dosagem,
             "pos": it.posologia, "oia": it.origem_ia},
        )
    for v in verificacoes:
        db.execute(
            text(
                "INSERT INTO verificacoes_farmacologicas "
                "(prescricao_id, tipo, gravidade, descricao, fonte) "
                "VALUES (:pr, :tipo, CAST(:grav AS semaforo), :desc, :fonte)"
            ),
            {"pr": prescricao_id, "tipo": v["tipo"], "grav": v["gravidade"],
             "desc": v["descricao"], "fonte": v["fonte"]},
        )

    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="criar_prescricao", entidade="prescricoes",
                    entidade_id=prescricao_id,
                    detalhe={"verificacoes": len(verificacoes)})
    db.commit()
    return {"prescricao_id": prescricao_id, "verificacoes": verificacoes}


@router.post("/{prescricao_id}/assinar")
def assinar_prescricao(
    prescricao_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Gera o hash de integridade (SHA-256) e marca como assinada.

    NOTA: a assinatura ICP-Brasil real é feita client-side com o certificado
    do médico (A1/A3) ou via provedor de assinatura. Aqui registramos o hash
    do conteúdo canônico como âncora de integridade — ver docs/CORRECOES.md.
    """
    itens = db.execute(
        text("SELECT medicamento, dosagem, posologia FROM itens_prescricao "
             "WHERE prescricao_id=:pr ORDER BY medicamento"),
        {"pr": prescricao_id},
    ).mappings().all()
    if not itens:
        raise HTTPException(404, "Prescrição sem itens ou inexistente")

    conteudo = json.dumps([dict(i) for i in itens], ensure_ascii=False, sort_keys=True)
    hash_int = hashlib.sha256(conteudo.encode()).hexdigest()

    db.execute(
        text(
            "UPDATE prescricoes SET status='validada', hash_integridade=:h, "
            "assinada_em=now() WHERE id=:pr"
        ),
        {"h": hash_int, "pr": prescricao_id},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="assinar_prescricao", entidade="prescricoes",
                    entidade_id=prescricao_id, detalhe={"hash": hash_int})
    db.commit()
    return {"prescricao_id": prescricao_id, "hash_integridade": hash_int}
