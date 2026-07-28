"""Camada 1 — ASR (Automatic Speech Recognition) + pós-processamento.

Provedores:
  * mock    -> devolve o texto recebido (permite testar o fluxo sem áudio real)
  * whisper -> hook para Whisper large-v3 (requer o pacote e GPU; não incluso
               nas dependências base para manter o MVP leve).

Pós-processamento (spell-check biomédico) fica no NER; aqui só normalizamos.
"""
from __future__ import annotations

from ..config import get_settings

settings = get_settings()


class ASRProvider:
    def transcrever(self, *, audio_bytes: bytes | None, texto: str | None) -> str:
        raise NotImplementedError


class MockASR(ASRProvider):
    """Para o MVP e testes: aceita o texto da consulta diretamente.

    Em produção, `texto` viria da transcrição do `audio_bytes`.
    """

    def transcrever(self, *, audio_bytes: bytes | None, texto: str | None) -> str:
        if texto:
            return texto.strip()
        if audio_bytes:
            # Sem modelo carregado no mock; sinalizamos claramente.
            return "[ÁUDIO RECEBIDO — transcrição real exige provider 'whisper']"
        return ""


class WhisperASR(ASRProvider):  # pragma: no cover - requer dependência pesada
    """Hook para Whisper large-v3. Instale `faster-whisper` e um modelo
    com fine-tuning em terminologia médica pt-BR."""

    def __init__(self) -> None:
        from faster_whisper import WhisperModel  # import tardio

        self.model = WhisperModel("large-v3", device="auto", compute_type="auto")

    def transcrever(self, *, audio_bytes: bytes | None, texto: str | None) -> str:
        if texto:
            return texto.strip()
        if not audio_bytes:
            return ""
        import io

        segments, _ = self.model.transcribe(io.BytesIO(audio_bytes), language="pt")
        return " ".join(seg.text for seg in segments).strip()


def get_asr() -> ASRProvider:
    if settings.asr_provider == "whisper":
        return WhisperASR()
    return MockASR()
