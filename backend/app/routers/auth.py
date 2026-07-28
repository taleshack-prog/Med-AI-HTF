"""Autenticação de médicos."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database import get_db
from ..security import criar_token, verificar_senha

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Login por e-mail (campo `username`) e senha."""
    row = db.execute(
        text("SELECT id, senha_hash, ativo FROM medicos WHERE email=:e"),
        {"e": form.username},
    ).mappings().first()

    if not row or not row["ativo"] or not verificar_senha(form.password, row["senha_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos",
        )
    token = criar_token(str(row["id"]))
    return {"access_token": token, "token_type": "bearer"}
