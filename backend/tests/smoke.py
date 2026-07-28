"""Smoke test end-to-end contra um banco real (schema + seed aplicados).

Roda o fluxo completo do pitch:
  login -> abrir PCLA -> consulta (cenario Losartana) -> discrepancia
        -> prescricao com alergia -> assinatura -> triagem telemedicina.

Executar (a partir de backend/):  python -m tests.smoke
Nao roda no `pytest -q` (que fica sem dependencia de banco) porque depende
de DATABASE_URL apontando para um Postgres inicializado.
"""
import sys

from fastapi.testclient import TestClient

from app.main import app

PACIENTE_DEMO = "22222222-2222-2222-2222-222222222222"


def _assert(cond, msg):
    if not cond:
        print(f"FALHOU: {msg}")
        sys.exit(1)
    print(f"ok: {msg}")


def main() -> None:
    c = TestClient(app)

    # health
    r = c.get("/health")
    _assert(r.status_code == 200, "health responde 200")

    # login do medico demo
    r = c.post("/api/auth/login",
               data={"username": "ana@htf.example", "password": "demo1234"})
    _assert(r.status_code == 200, "login do medico demo")
    token = r.json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}

    # PCLA do paciente demo deve conter Losartana e alergia a Dipirona
    r = c.get(f"/api/pacientes/{PACIENTE_DEMO}/pcla", headers=h)
    _assert(r.status_code == 200, "carrega PCLA")
    pcla = r.json()
    meds = [m["medicamento"].lower() for m in pcla["medicacoes_ativas"]]
    _assert("losartana" in meds, "PCLA tem Losartana ativa")

    # consulta: paciente nega medicacao -> discrepancia de adesao
    r = c.post("/api/consultas", headers=h, json={
        "paciente_id": PACIENTE_DEMO,
        "texto": "Doutora, nao uso nenhuma medicacao. Estou com tosse mas nao tenho febre.",
    })
    _assert(r.status_code == 200, "processa consulta")
    body = r.json()
    tipos = {d["tipo"] for d in body["discrepancias"]}
    _assert("adesao_medicamentosa" in tipos, "detecta discrepancia da Losartana")
    sint = {s["termo"]: s["presente"] for s in body["sintomas"]}
    _assert(sint.get("tosse") is True and sint.get("febre") is False,
            "NegEx: tosse presente, febre negada")
    consulta_id = body["consulta_id"]

    # prescricao com Dipirona (alergia grave) -> verificacao vermelha
    r = c.post("/api/prescricoes", headers=h, json={
        "consulta_id": consulta_id, "paciente_id": PACIENTE_DEMO,
        "itens": [{"medicamento": "Dipirona", "dosagem": "500mg"}],
    })
    _assert(r.status_code == 200, "cria prescricao")
    verif = r.json()["verificacoes"]
    _assert(any(v["tipo"] == "alergia" and v["gravidade"] == "vermelho" for v in verif),
            "bloqueia Dipirona por alergia grave")
    prescricao_id = r.json()["prescricao_id"]

    # assinatura -> hash de integridade
    r = c.post(f"/api/prescricoes/{prescricao_id}/assinar", headers=h)
    _assert(r.status_code == 200 and len(r.json()["hash_integridade"]) == 64,
            "assina prescricao com hash SHA-256")

    # validacao da consulta pelo medico
    r = c.post(f"/api/consultas/{consulta_id}/validar", headers=h,
               json={"status": "validada"})
    _assert(r.status_code == 200, "medico valida a consulta")

    # triagem de telemedicina: dor toracica em hipertenso -> bloqueia
    r = c.post("/api/telemedicina/triagem", headers=h, json={
        "paciente_id": PACIENTE_DEMO, "consulta_id": consulta_id,
        "queixa": "estou com dor toracica ha uma hora",
    })
    _assert(r.status_code == 200 and r.json()["compativel_remoto"] is False,
            "telemedicina bloqueia dor toracica em hipertenso")

    # --- Fichario / app medico completo ---------------------------------
    r = c.get("/api/pacientes", headers=h)
    _assert(r.status_code == 200 and any(p["id"] == PACIENTE_DEMO for p in r.json()),
            "lista pacientes")

    r = c.get("/api/pacientes?q=joao", headers=h)
    _assert(r.status_code == 200 and len(r.json()) >= 1, "busca por nome (sem acento)")

    r = c.get(f"/api/pacientes/{PACIENTE_DEMO}", headers=h)
    _assert(r.status_code == 200 and "contagens" in r.json(),
            "ficha do paciente com contagens")

    r = c.post(f"/api/pacientes/{PACIENTE_DEMO}/medicacoes", headers=h,
               json={"medicamento": "Atorvastatina", "dosagem": "20mg 1x/dia"})
    _assert(r.status_code == 200, "adiciona medicacao continua")

    r = c.post(f"/api/pacientes/{PACIENTE_DEMO}/exames", headers=h,
               json={"descricao": "Hemograma completo", "realizado_em": "2026-07-01",
                     "laudo": "Sem alteracoes relevantes."})
    _assert(r.status_code == 200, "cadastra exame")

    r = c.get(f"/api/pacientes/{PACIENTE_DEMO}/exames", headers=h)
    _assert(r.status_code == 200 and len(r.json()) >= 1, "lista exames")

    # upload de documento (multipart)
    r = c.post(f"/api/pacientes/{PACIENTE_DEMO}/documentos", headers=h,
               files={"arquivo": ("laudo.txt", b"conteudo do laudo", "text/plain")},
               data={"categoria": "laudo"})
    _assert(r.status_code == 200 and r.json()["tamanho_bytes"] > 0, "upload de documento")
    doc_id = r.json()["id"]

    r = c.get(f"/api/pacientes/{PACIENTE_DEMO}/documentos", headers=h)
    _assert(r.status_code == 200 and any(d["id"] == doc_id for d in r.json()),
            "lista documentos")

    r = c.get(f"/api/documentos/{doc_id}/download", headers=h)
    _assert(r.status_code == 200 and r.content == b"conteudo do laudo",
            "download do documento")

    r = c.get(f"/api/pacientes/{PACIENTE_DEMO}/consultas", headers=h)
    _assert(r.status_code == 200 and len(r.json()) >= 1, "historico de consultas")

    r = c.get(f"/api/consultas/{consulta_id}", headers=h)
    _assert(r.status_code == 200 and "sintomas" in r.json(),
            "detalhe da consulta com sintomas e transcricao")

    print("\nSMOKE TEST OK — fluxo completo validado.")


if __name__ == "__main__":
    main()
