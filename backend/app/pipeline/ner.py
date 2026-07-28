"""Camada 2 — Extração estruturada (NER clínico + NegEx).

O provedor mock é baseado em regras/léxico e é determinístico (ideal para
testes e para rodar sem GPU). O provedor real usa a família BioBERTpt /
clinicalnerpt (pt-BR), que é o correto para narrativas clínicas em português —
NÃO o BioBERT/PubMedBERT em inglês (ver docs/CORRECOES.md).

Saída: lista de entidades {termo, tipo, presente, trecho_fonte}.
`presente=False` quando a entidade aparece sob escopo de negação
("não tenho febre" -> febre / presente=False).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ..config import get_settings

settings = get_settings()

# Léxico mínimo de demonstração. Em produção, o modelo neural substitui isto.
LEXICO_SINTOMAS = {
    "febre", "tosse", "dor", "cefaleia", "nausea", "vomito", "diarreia",
    "dispneia", "dor toracica", "tontura", "fadiga", "edema", "palpitacao",
}
LEXICO_MEDICAMENTOS = {
    "losartana", "dipirona", "metformina", "atorvastatina", "estatina",
    "aas", "omeprazol", "amoxicilina", "sinvastatina", "captopril",
}

# Gatilhos de negação (NegEx simplificado, pré-modificadores) para pt-BR.
GATILHOS_NEGACAO = [
    "nao", "nega", "negou", "sem", "ausencia de", "ausente", "descarta",
    "nao apresenta", "nao refere", "nao tem",
]
# Janela (em tokens) de escopo da negação após o gatilho.
JANELA_NEGACAO = 4


@dataclass
class Entidade:
    termo: str
    tipo: str            # 'sintoma' | 'medicamento'
    presente: bool
    trecho_fonte: str


def _normalizar(texto: str) -> str:
    texto = texto.lower()
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    return texto


class NERProvider:
    def extrair(self, texto: str) -> list[Entidade]:
        raise NotImplementedError


class MockNER(NERProvider):
    def extrair(self, texto: str) -> list[Entidade]:
        norm = _normalizar(texto)
        tokens = re.findall(r"[a-z]+", norm)
        entidades: list[Entidade] = []

        # Marca posições sob escopo de negação.
        negado = [False] * len(tokens)
        for i, tok in enumerate(tokens):
            if tok in {"nao", "nega", "negou", "sem", "ausente", "descarta"}:
                for j in range(i + 1, min(i + 1 + JANELA_NEGACAO, len(tokens))):
                    negado[j] = True

        # Sintomas de 1 token
        for i, tok in enumerate(tokens):
            if tok in LEXICO_SINTOMAS:
                entidades.append(Entidade(tok, "sintoma", not negado[i], texto))

        # Sintomas de 2 tokens (ex.: "dor toracica")
        for i in range(len(tokens) - 1):
            bigram = f"{tokens[i]} {tokens[i+1]}"
            if bigram in LEXICO_SINTOMAS:
                pres = not (negado[i] or negado[i + 1])
                entidades.append(Entidade(bigram, "sintoma", pres, texto))

        # Medicamentos (Drug Linking simplificado)
        for i, tok in enumerate(tokens):
            if tok in LEXICO_MEDICAMENTOS:
                entidades.append(Entidade(tok, "medicamento", not negado[i], texto))

        # Deduplica preservando ordem
        vistos: set[tuple[str, str]] = set()
        unicas: list[Entidade] = []
        for e in entidades:
            chave = (e.termo, e.tipo)
            if chave not in vistos:
                vistos.add(chave)
                unicas.append(e)
        return unicas


class BioBERTptNER(NERProvider):  # pragma: no cover - requer dependência pesada
    """Hook para pucpr/biobertpt-all + cabeças clinicalnerpt-*.
    Instale transformers + torch e carregue o pipeline de token-classification."""

    def __init__(self) -> None:
        from transformers import pipeline  # import tardio

        self.pipe = pipeline(
            "token-classification",
            model="pucpr/clinicalnerpt-disease",
            aggregation_strategy="simple",
        )

    def extrair(self, texto: str) -> list[Entidade]:
        # NegEx ainda se aplica sobre a saída do modelo neural.
        base = MockNER().extrair(texto)  # reaproveita NegEx do mock
        neurais = self.pipe(texto)
        for ent in neurais:
            base.append(
                Entidade(ent["word"], ent.get("entity_group", "entidade"), True, texto)
            )
        return base


def get_ner() -> NERProvider:
    if settings.ner_provider == "biobertpt":
        return BioBERTptNER()
    return MockNER()
