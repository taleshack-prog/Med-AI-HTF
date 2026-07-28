"""Documentos/arquivos do paciente (exames, laudos, PDFs).

Metadados no banco; arquivo em disco (settings.uploads_dir, montado em volume).
Em produção, troque o armazenamento por um bucket atrás da mesma interface.
"""
import os
import uuid

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException, UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from .. import audit
from ..config import get_settings
from ..database import get_db
from ..security import medico_atual

router = APIRouter(prefix="/api", tags=["documentos"])
settings = get_settings()


def _existe_paciente(db: Session, paciente_id: str) -> bool:
    return db.execute(
        text("SELECT 1 FROM pacientes WHERE id=:p AND deleted_at IS NULL"),
        {"p": paciente_id},
    ).first() is not None


@router.get("/pacientes/{paciente_id}/documentos")
def listar_documentos(
    paciente_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    rows = db.execute(
        text(
            "SELECT id, categoria, nome_original, tipo_mime, tamanho_bytes, "
            "exame_id, enviado_em FROM documentos WHERE paciente_id=:p "
            "ORDER BY enviado_em DESC"
        ),
        {"p": paciente_id},
    ).mappings().all()
    return [dict(r) for r in rows]


@router.post("/pacientes/{paciente_id}/documentos")
async def enviar_documento(
    paciente_id: str,
    arquivo: UploadFile = File(...),
    categoria: str = Form("documento"),   # exame | laudo | documento
    exame_id: str | None = Form(None),
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    """Recebe um arquivo (multipart) e o vincula ao paciente."""
    if not _existe_paciente(db, paciente_id):
        raise HTTPException(404, "Paciente nao encontrado")

    conteudo = await arquivo.read()
    if len(conteudo) > settings.upload_max_bytes:
        raise HTTPException(413, "Arquivo excede o tamanho maximo permitido.")

    destino_dir = os.path.join(settings.uploads_dir, paciente_id)
    os.makedirs(destino_dir, exist_ok=True)
    nome_disco = f"{uuid.uuid4().hex}_{os.path.basename(arquivo.filename or 'arquivo')}"
    caminho = os.path.join(destino_dir, nome_disco)
    with open(caminho, "wb") as f:
        f.write(conteudo)

    row = db.execute(
        text(
            "INSERT INTO documentos (paciente_id, exame_id, categoria, "
            "nome_original, tipo_mime, tamanho_bytes, caminho, enviado_por) "
            "VALUES (:p, :ex, :cat, :nome, :mime, :tam, :cam, :med) RETURNING id"
        ),
        {"p": paciente_id, "ex": exame_id or None, "cat": categoria,
         "nome": arquivo.filename, "mime": arquivo.content_type,
         "tam": len(conteudo), "cam": caminho, "med": medico_id},
    ).mappings().first()

    audit.registrar(db, ator_tipo="medico", ator_id=medico_id,
                    acao="upload_documento", entidade="documentos",
                    entidade_id=str(row["id"]),
                    detalhe={"nome": arquivo.filename, "categoria": categoria})
    db.commit()
    return {"id": str(row["id"]), "nome_original": arquivo.filename,
            "tamanho_bytes": len(conteudo)}


@router.get("/documentos/{documento_id}/download")
def baixar_documento(
    documento_id: str,
    db: Session = Depends(get_db),
    medico_id: str = Depends(medico_atual),
):
    row = db.execute(
        text("SELECT caminho, nome_original, tipo_mime FROM documentos WHERE id=:d"),
        {"d": documento_id},
    ).mappings().first()
    if not row or not os.path.exists(row["caminho"]):
        raise HTTPException(404, "Documento nao encontrado")
    return FileResponse(
        row["caminho"],
        media_type=row["tipo_mime"] or "application/octet-stream",
        filename=row["nome_original"],
    )
