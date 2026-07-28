"""Testes unitários do pipeline (não requerem banco nem GPU)."""
from app.pipeline.ner import MockNER
from app.pipeline.pcla import detectar_discrepancias
from app.pipeline.prescricao import verificar
from app.pipeline.reasoning import MockReasoning
from app.pipeline.telemed import avaliar_compatibilidade


def test_negex_detecta_negacao():
    ents = MockNER().extrair("Paciente com tosse, mas não tem febre.")
    termos = {e.termo: e.presente for e in ents}
    assert termos.get("tosse") is True
    assert termos.get("febre") is False


def test_ner_detecta_medicamento():
    ents = MockNER().extrair("Faço uso de Losartana todos os dias.")
    meds = [e.termo for e in ents if e.tipo == "medicamento"]
    assert "losartana" in meds


def test_discrepancia_losartana():
    ents = MockNER().extrair("Não uso nenhuma medicação, doutora.")
    pcla = {"medicacoes_ativas": [{"medicamento": "Losartana", "dosagem": "50mg"}],
            "alergias": []}
    disc = detectar_discrepancias(ents, pcla, "Não uso nenhuma medicação, doutora.")
    tipos = {d["tipo"] for d in disc}
    assert "adesao_medicamentosa" in tipos


def test_verificacao_alergia_bloqueia():
    pcla = {"alergias": [{"substancia": "Dipirona", "gravidade": "grave"}],
            "medicacoes_ativas": [], "comorbidades": []}
    achados = verificar(itens=[{"medicamento": "Dipirona"}], pcla=pcla)
    assert any(a["tipo"] == "alergia" and a["gravidade"] == "vermelho"
               for a in achados)


def test_interacao_grave():
    pcla = {"alergias": [], "medicacoes_ativas": [], "comorbidades": []}
    achados = verificar(
        itens=[{"medicamento": "AAS"}, {"medicamento": "Varfarina"}], pcla=pcla)
    assert any(a["tipo"] == "interacao" and a["gravidade"] == "vermelho"
               for a in achados)


def test_telemed_bloqueia_dor_toracica_hipertenso():
    pcla = {"comorbidades": [{"descricao": "Hipertensão arterial sistêmica"}]}
    r = avaliar_compatibilidade(texto="estou com dor torácica há 1 hora", pcla=pcla)
    assert r["compativel_remoto"] is False
    assert r["motivo_bloqueio"]


def test_reasoning_semaforo_vermelho_com_alerta():
    ents = MockNER().extrair("dor toracica")
    disc = [{"tipo": "alergia_conhecida", "gravidade": "vermelho", "descricao": "x"}]
    rac = MockReasoning().raciocinar(
        texto="dor toracica", entidades=ents, pcla={"medicacoes_ativas": [],
        "comorbidades": []}, discrepancias=disc)
    assert rac.semaforo == "vermelho"
    assert len(rac.etapas) == 7
