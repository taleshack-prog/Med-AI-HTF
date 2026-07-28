"""Configuração central da aplicação, lida de variáveis de ambiente."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Med-AI-HTF"
    environment: str = "development"

    # Banco. client_encoding=utf8 evita que o driver devolva texto como bytes
    # em ambientes com locale não-UTF8 (blindagem de portabilidade).
    database_url: str = (
        "postgresql+psycopg://medai:medai@localhost:5432/medai"
        "?client_encoding=utf8"
    )

    # Segurança
    jwt_secret: str = "troque-esta-chave-em-producao"
    jwt_algorithm: str = "HS256"
    jwt_expira_minutos: int = 60 * 8

    # Provedores de IA. "mock" roda sem GPU/API (padrão do MVP).
    # Troque para os provedores reais quando tiver credenciais/modelos.
    asr_provider: str = "mock"          # mock | whisper
    ner_provider: str = "mock"          # mock | biobertpt
    reasoning_provider: str = "mock"    # mock | openai | anthropic
    embedding_dim: int = 1536

    # Chaves opcionais dos provedores reais
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None

    # Modelo declarado na trilha de auditoria (rastreabilidade médico-legal)
    modelo_versao: str = "medai-mock-0.1"

    # Diretório de armazenamento de arquivos enviados (exames, laudos, PDFs).
    # Em produção, troque por um bucket (S3/GCS) atrás da mesma interface.
    uploads_dir: str = "/app/uploads"
    upload_max_bytes: int = 20 * 1024 * 1024  # 20 MB por arquivo


@lru_cache
def get_settings() -> Settings:
    return Settings()
