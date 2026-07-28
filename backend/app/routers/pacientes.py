"""Pacientes: listagem, fichario completo, historico e cadastro de dados."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..pipeline.pcla import carregar_pcla
from ..security import medico_atual

router = APIRouter(prefix="/api/pacientes", tags=["pacientes"])


# --------------------------------------------------------------------- models
class PacienteIn(BaseModel):
    nome: str
    cpf: str | None = None
    data_nascimento: str | None = None
    sexo: str | None = None


class AlergiaIn(BaseModel):
    substancia: str
    gravidade: str = "moderada"   # leve|moderada|grave|anafilatica
    observacao: str | None = None


class ComorbidadeIn(BaseModel):
    descricao: str
    cid: str | None = None


class MedicacaoIn(BaseModel):
    medicamento: str
    dosagem: str | None = None
    data_inicio: str | None = None


class ExameIn(BaseModel):
    descricao: str
    solicitado_em: str | None = None
    realizado_em: str | None = None
    laudo: str | None = None
    achado_critico: bool = False


class AlertaIn(BaseModel):
    titulo: str
    detalhe: str | None = None


# --------------------------------------------------------------------- helpers
def _existe_paciente(db: Session, paciente_id: str) -> bool:
    return db.execute(
        text("SELECT 1 FROM pacientes WHERE id=:p AND deleted_at IS NULL"),
        {"p": paciente_id},
    ).first() is not None


# ----------------------------------------------------------------------- reads
@router.get("")
def listar_pacientes(
    q: str | None = None,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Lista pacientes (busca opcional por nome/CPF, insensível a acento)."""
    if q:
        rows = db.execute(
            text(
                """
                SELECT id, nome, cpf, data_nascimento, sexo
                FROM pacientes
                WHERE deleted_at IS NULL
                  AND (f_unaccent(nome) ILIKE f_unaccent(:q) OR cpf ILIKE :q)
                ORDER BY nome LIMIT 100
                """
            ),
            {"q": f"%{q}%"},
        ).mappings().all()
    else:
        rows = db.execute(
            text(
                "SELECT id, nome, cpf, data_nascimento, sexo FROM pacientes "
                "WHERE deleted_at IS NULL ORDER BY nome LIMIT 100"
            )
        ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/{paciente_id}")
def obter_paciente(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Ficha demografica basica + contagens do fichario."""
    p = db.execute(
        text("SELECT id, nome, cpf, data_nascimento, sexo, created_at "
             "FROM pacientes WHERE id=:p AND deleted_at IS NULL"),
        {"p": paciente_id},
    ).mappings().first()
    if not p:
        raise HTTPException(404, "Paciente nao encontrado")
    contagem = db.execute(
        text(
            """
            SELECT
              (SELECT count(*) FROM consultas WHERE paciente_id=:p) AS consultas,
              (SELECT count(*) FROM exames WHERE paciente_id=:p)    AS exames,
              (SELECT count(*) FROM medicacoes_continuas
                 WHERE paciente_id=:p AND ativo)                    AS medicacoes,
              (SELECT count(*) FROM documentos WHERE paciente_id=:p) AS documentos
            """
        ),
        {"p": paciente_id},
    ).mappings().first()
    return {**dict(p), "contagens": dict(contagem)}


@router.get("/{paciente_id}/pcla")
def obter_pcla(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """PCLA + historico recente (usado ao abrir a consulta e o fichario)."""
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    pcla = carregar_pcla(db, paciente_id)
    historico = db.execute(
        text(
            "SELECT id, iniciada_em, modalidade, cid_sugerido, status, semaforo "
            "FROM consultas WHERE paciente_id=:p ORDER BY iniciada_em DESC LIMIT 10"
        ),
        {"p": paciente_id},
    ).mappings().all()
    pcla["historico_consultas"] = [dict(h) for h in historico]
    return pcla


@router.get("/{paciente_id}/consultas")
def listar_consultas(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Historico arquivado de consultas do paciente."""
    rows = db.execute(
        text(
            "SELECT id, iniciada_em, encerrada_em, modalidade, cid_sugerido, "
            "conduta_sugerida, status, semaforo, confianca "
            "FROM consultas WHERE paciente_id=:p ORDER BY iniciada_em DESC"
        ),
        {"p": paciente_id},
    ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/{paciente_id}/exames")
def listar_exames(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    rows = db.execute(
        text(
            "SELECT id, descricao, solicitado_em, realizado_em, laudo, "
            "achado_critico, created_at FROM exames WHERE paciente_id=:p "
            "ORDER BY coalesce(realizado_em, solicitado_em, created_at::date) DESC"
        ),
        {"p": paciente_id},
    ).mappings().all()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------- writes
@router.post("")
def criar_paciente(
    dados: PacienteIn,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    row = db.execute(
        text("INSERT INTO pacientes (nome, cpf, data_nascimento, sexo) "
             "VALUES (:nome, :cpf, :dn, :sexo) RETURNING id"),
        {"nome": dados.nome, "cpf": dados.cpf,
         "dn": dados.data_nascimento, "sexo": dados.sexo},
    ).mappings().first()
    paciente_id = str(row["id"])
    db.execute(
        text("INSERT INTO medico_paciente (medico_id, paciente_id) "
             "VALUES (:m, :p) ON CONFLICT DO NOTHING"),
        {"m": medico_id, "p": paciente_id},
    )
    # Consentimento de tratamento default (ajuste conforme fluxo real de termo)
    db.execute(
        text("INSERT INTO consentimentos (paciente_id, finalidade, concedido, "
             "versao_termo) VALUES (:p, 'tratamento', TRUE, 'v1')"),
        {"p": paciente_id},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="criar_paciente", entidade="pacientes",
                    entidade_id=paciente_id)
    db.commit()
    return {"id": paciente_id}


@router.post("/{paciente_id}/alergias")
def add_alergia(
    paciente_id: str, dados: AlergiaIn,
    db: Session = Depends(get_db), medico_id: str = Depends(medico_atual),
):
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    db.execute(
        text("INSERT INTO alergias (paciente_id, substancia, gravidade, observacao) "
             "VALUES (:p, :s, CAST(:g AS gravidade_alergia), :o)"),
        {"p": paciente_id, "s": dados.substancia, "g": dados.gravidade,
         "o": dados.observacao},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="add_alergia", entidade="pacientes",
                    entidade_id=paciente_id)
    db.commit()
    return {"ok": True}


@router.post("/{paciente_id}/comorbidades")
def add_comorbidade(
    paciente_id: str, dados: ComorbidadeIn,
    db: Session = Depends(get_db), medico_id: str = Depends(medico_atual),
):
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    db.execute(
        text("INSERT INTO comorbidades (paciente_id, descricao, cid) "
             "VALUES (:p, :d, :c)"),
        {"p": paciente_id, "d": dados.descricao, "c": dados.cid},
    )
    db.commit()
    return {"ok": True}


@router.post("/{paciente_id}/medicacoes")
def add_medicacao(
    paciente_id: str, dados: MedicacaoIn,
    db: Session = Depends(get_db), medico_id: str = Depends(medico_atual),
):
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    db.execute(
        text("INSERT INTO medicacoes_continuas "
             "(paciente_id, medicamento, dosagem, data_inicio, medico_prescritor_id) "
             "VALUES (:p, :m, :d, :di, :med)"),
        {"p": paciente_id, "m": dados.medicamento, "d": dados.dosagem,
         "di": dados.data_inicio, "med": medico_id},
    )
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="add_medicacao", entidade="pacientes",
                    entidade_id=paciente_id)
    db.commit()
    return {"ok": True}


@router.post("/{paciente_id}/alertas")
def add_alerta(
    paciente_id: str, dados: AlertaIn,
    db: Session = Depends(get_db), medico_id: str = Depends(medico_atual),
):
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    db.execute(
        text("INSERT INTO alertas_permanentes (paciente_id, titulo, detalhe) "
             "VALUES (:p, :t, :d)"),
        {"p": paciente_id, "t": dados.titulo, "d": dados.detalhe},
    )
    db.commit()
    return {"ok": True}


@router.post("/{paciente_id}/exames")
def add_exame(
    paciente_id: str, dados: ExameIn,
    db: Session = Depends(get_db), medico_id: str = Depends(medico_atual),
):
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")
    row = db.execute(
        text("INSERT INTO exames (paciente_id, descricao, solicitado_em, "
             "realizado_em, laudo, achado_critico) "
             "VALUES (:p, :d, :s, :r, :l, :ac) RETURNING id"),
        {"p": paciente_id, "d": dados.descricao, "s": dados.solicitado_em,
         "r": dados.realizado_em, "l": dados.laudo, "ac": dados.achado_critico},
    ).mappings().first()
    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="add_exame", entidade="exames",
                    entidade_id=str(row["id"]))
    db.commit()
    return {"id": str(row["id"])}
