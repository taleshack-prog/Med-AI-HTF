"""Migrações idempotentes aplicadas na inicialização da API.

Garante que bancos já existentes (volume Docker persistido) recebam as novas
estruturas sem precisar recriar o volume. Tudo aqui é IF NOT EXISTS / seguro
de rodar múltiplas vezes.
"""
from sqlalchemy import text

from .database import engine

DDL = [
    # Documentos/arquivos enviados (exames, laudos, PDFs) — metadados no banco,
    # arquivo em disco (volume). Ver app/config.py: uploads_dir.
    """
    CREATE TABLE IF NOT EXISTS documentos (
        id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        paciente_id   UUID NOT NULL REFERENCES pacientes(id) ON DELETE CASCADE,
        exame_id      UUID REFERENCES exames(id) ON DELETE SET NULL,
        categoria     TEXT NOT NULL DEFAULT 'documento',  -- exame | laudo | documento
        nome_original TEXT NOT NULL,
        tipo_mime     TEXT,
        tamanho_bytes INTEGER,
        caminho       TEXT NOT NULL,
        enviado_por   UUID REFERENCES medicos(id),
        enviado_em    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_documentos_paciente "
    "ON documentos (paciente_id, enviado_em DESC)",
]


def aplicar() -> None:
    with engine.begin() as conn:
        for stmt in DDL:
            conn.execute(text(stmt))
