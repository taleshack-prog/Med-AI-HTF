"""Bootstrap pos-seed: define a senha do medico de demonstracao.

Funciona em dois layouts:
  * local:  repo/backend/app  (rode a partir da raiz do repo)
  * docker: /app/app          (WORKDIR do container backend)

Uso:
    python scripts/bootstrap.py
"""
import sys
from pathlib import Path

# Torna o pacote `app` importavel em ambos os layouts.
_here = Path(__file__).resolve()
for candidate in (_here.parents[1] / "backend", _here.parents[1], Path("/app")):
    if (candidate / "app").is_dir():
        sys.path.insert(0, str(candidate))
        break

from sqlalchemy import text  # noqa: E402

from app.database import engine  # noqa: E402
from app.security import hash_senha  # noqa: E402

SENHA_DEMO = "demo1234"


def main() -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE medicos SET senha_hash=:h WHERE email='ana@htf.example'"),
            {"h": hash_senha(SENHA_DEMO)},
        )
    print("Senha do medico demo definida.")
    print("  login: ana@htf.example")
    print(f"  senha: {SENHA_DEMO}")


if __name__ == "__main__":
    main()
