"""Ponto de entrada da API Med-AI-HTF."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .routers import auth, consultas, pacientes, prescricoes, telemedicina

settings = get_settings()

app = FastAPI(
    title="Med-AI-HTF · Apoio ao Consultório com IA",
    version="0.1.0",
    description=(
        "MVP do sistema de apoio à decisão clínica (Hack Tech Farm). "
        "Pipeline de 5 camadas com médico como validador final."
    ),
)

# CORS liberado em dev; restrinja em produção.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "development" else [],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(pacientes.router)
app.include_router(consultas.router)
app.include_router(prescricoes.router)
app.include_router(telemedicina.router)


@app.get("/health", tags=["infra"])
def health():
    return {"status": "ok", "app": settings.app_name,
            "modelo": settings.modelo_versao,
            "providers": {
                "asr": settings.asr_provider,
                "ner": settings.ner_provider,
                "reasoning": settings.reasoning_provider,
            }}
