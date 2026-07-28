"""Checagem farmacológica da prescrição.

Verifica, contra o PCLA e uma base de interações, quatro categorias:
  * alergia        -> medicamento colide com alergia registrada
  * interacao      -> par de fármacos com interação conhecida
  * contraindicacao-> fármaco contraindicado por comorbidade
  * duplicidade    -> mesmo princípio já em uso contínuo

FONTE DE DADOS: no MVP usamos uma tabela-exemplo embutida. Em produção,
recomenda-se DrugBank (licença comercial) e/ou fontes públicas brasileiras
(Bulário Eletrônico/ANVISA, RENAME) — ver docs/CORRECOES.md.
"""
from __future__ import annotations

# Base MÍNIMA de demonstração (pares de interação e contraindicações).
INTERACOES = {
    frozenset({"losartana", "espironolactona"}): (
        "amarelo", "Risco de hipercalemia (IECA/BRA + poupador de potássio)."),
    frozenset({"sinvastatina", "claritromicina"}): (
        "vermelho", "Risco aumentado de rabdomiólise."),
    frozenset({"aas", "varfarina"}): (
        "vermelho", "Risco hemorrágico aumentado."),
}
CONTRAINDICACOES = {
    "metformina": [("insuficiência renal", "vermelho",
                    "Metformina contraindicada em IR avançada.")],
}


def _norm(s: str) -> str:
    return s.strip().lower()


def verificar(
    *, itens: list[dict], pcla: dict
) -> list[dict]:
    """Retorna lista de verificações {tipo, gravidade, descricao, fonte}."""
    achados: list[dict] = []
    nomes = [_norm(i["medicamento"]) for i in itens]

    alergias = {_norm(a["substancia"]) for a in pcla.get("alergias", [])}
    ativas = {_norm(m["medicamento"]) for m in pcla.get("medicacoes_ativas", [])}
    comorb = [_norm(c["descricao"]) for c in pcla.get("comorbidades", [])]

    # Alergias
    for nome in nomes:
        if nome in alergias:
            achados.append({
                "tipo": "alergia", "gravidade": "vermelho",
                "descricao": f"{nome} consta como alergia do paciente.",
                "fonte": "PCLA",
            })

    # Duplicidade com medicação contínua ativa
    for nome in nomes:
        if nome in ativas:
            achados.append({
                "tipo": "duplicidade", "gravidade": "amarelo",
                "descricao": f"{nome} já está em uso contínuo (PCLA).",
                "fonte": "PCLA",
            })

    # Interações entre os itens prescritos + itens x medicação ativa
    universo = list(dict.fromkeys(nomes + list(ativas)))
    for i in range(len(universo)):
        for j in range(i + 1, len(universo)):
            par = frozenset({universo[i], universo[j]})
            if par in INTERACOES:
                grav, desc = INTERACOES[par]
                achados.append({
                    "tipo": "interacao", "gravidade": grav,
                    "descricao": f"{universo[i]} + {universo[j]}: {desc}",
                    "fonte": "base-exemplo (substituir por DrugBank/ANVISA)",
                })

    # Contraindicações por comorbidade
    for nome in nomes:
        for cond, grav, desc in CONTRAINDICACOES.get(nome, []):
            if any(cond in c for c in comorb):
                achados.append({
                    "tipo": "contraindicacao", "gravidade": grav,
                    "descricao": desc, "fonte": "base-exemplo",
                })

    return achados
