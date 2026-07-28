"""Registro de auditoria. O encadeamento de hash é feito por trigger no banco;
aqui apenas inserimos o evento de forma padronizada."""
import json

from sqlalchemy import text
from sqlalchemy.orm import Session


def registrar(
    db: Session,
    *,
    ator_tipo: str,
    acao: str,
    ator_id: str | None = None,
    entidade: str | None = None,
    entidade_id: str | None = None,
    detalhe: dict | None = None,
    modelo_ia: str | None = None,
) -> None:
    db.execute(
        text(
            """
            INSERT INTO auditoria
                (ator_tipo, ator_id, acao, entidade, entidade_id, detalhe, modelo_ia)
            VALUES
                (:ator_tipo, :ator_id, :acao, :entidade, :entidade_id,
                 CAST(:detalhe AS JSONB), :modelo_ia)
            """
        ),
        {
            "ator_tipo": ator_tipo,
            "ator_id": ator_id,
            "acao": acao,
            "entidade": entidade,
            "entidade_id": entidade_id,
            "detalhe": json.dumps(detalhe or {}, ensure_ascii=False),
            "modelo_ia": modelo_ia,
        },
    )
