"""Pacientes e carregamento do PCLA."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..pipeline.pcla import carregar_pcla
from ..security import medico_atual

router = APIRouter(prefix="/api/pacientes", tags=["pacientes"])


class PacienteIn(BaseModel):
    nome: str
    cpf: str | None = None
    data_nascimento: str | None = None
    sexo: str | None = None


@router.post("")
def criar_paciente(
    dados: PacienteIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    row = db.execute(
        text(
            """
            INSERT INTO pacientes (nome, cpf, data_nascimento, sexo)
            VALUES (:nome, :cpf, :dn, :sexo)
            RETURNING id
            """
        ),
        {"nome": dados.nome, "cpf": dados.cpf,
         "dn": dados.data_nascimento, "sexo": dados.sexo},
    ).mappings().first()
    paciente_id = str(row["id"])
    db.execute(
        text(
            "INSERT INTO medico_paciente (medico_id, paciente_id) "
            "VALUES (:m, :p) ON CONFLICT DO NOTHING"
        ),
        {"m": medico_id, "p": paciente_id},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="criar_paciente", entidade="pacientes",
                    entidade_id=paciente_id)
    db.commit()
    return {"id": paciente_id}


@router.get("/{paciente_id}/pcla")
def obter_pcla(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Retorna o PCLA + histórico recente (usado ao abrir a consulta)."""
    existe = db.execute(
        text("SELECT 1 FROM pacientes WHERE id=:p AND deleted_at IS NULL"),
        {"p": paciente_id},
    ).first()
    if not existe:
        raise HTTPException(404, "Paciente não encontrado")

    pcla = carregar_pcla(db, paciente_id)
    historico = db.execute(
        text(
            """
            SELECT id, iniciada_em, modalidade, cid_sugerido, status
            FROM consultas WHERE paciente_id=:p
            ORDER BY iniciada_em DESC LIMIT 10
            """
        ),
        {"p": paciente_id},
    ).mappings().all()
    pcla["historico_consultas"] = [dict(h) for h in historico]
    return pcla
