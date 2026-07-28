-- =====================================================================
-- Med-AI-HTF · Seed de demonstração
-- Reproduz o cenário do pitch: paciente diz não usar medicação,
-- mas o PCLA registra Losartana -> discrepância detectada.
-- Senha de todos os médicos demo: "demo1234" (hash bcrypt gerado no app).
-- =====================================================================

-- Médico demo (senha_hash é sobrescrito pelo script de bootstrap do backend)
INSERT INTO medicos (id, nome, crm, uf_crm, email, senha_hash, certificado_icp)
VALUES (
    '11111111-1111-1111-1111-111111111111',
    'Dra. Ana Ribeiro', '123456', 'DF', 'ana@htf.example',
    'PLACEHOLDER_BOOTSTRAP', 'ICP-DEMO-0001'
) ON CONFLICT (email) DO NOTHING;

-- Paciente demo
INSERT INTO pacientes (id, nome, cpf, data_nascimento, sexo)
VALUES (
    '22222222-2222-2222-2222-222222222222',
    'João da Silva', '000.000.000-00', '1968-03-12', 'M'
) ON CONFLICT (cpf) DO NOTHING;

INSERT INTO medico_paciente (medico_id, paciente_id)
VALUES ('11111111-1111-1111-1111-111111111111',
        '22222222-2222-2222-2222-222222222222')
ON CONFLICT DO NOTHING;

-- Consentimentos
INSERT INTO consentimentos (paciente_id, finalidade, concedido, versao_termo)
VALUES
 ('22222222-2222-2222-2222-222222222222', 'tratamento',   TRUE, 'v1'),
 ('22222222-2222-2222-2222-222222222222', 'gravacao_audio', TRUE, 'v1'),
 ('22222222-2222-2222-2222-222222222222', 'telemedicina', TRUE, 'v1');

-- Alergia grave -> alerta na abertura
INSERT INTO alergias (paciente_id, substancia, gravidade, observacao)
VALUES ('22222222-2222-2222-2222-222222222222', 'Dipirona', 'grave',
        'Reação urticariforme registrada em 2019');

-- Comorbidade
INSERT INTO comorbidades (paciente_id, descricao, cid)
VALUES ('22222222-2222-2222-2222-222222222222', 'Hipertensão arterial sistêmica', 'I10');

-- Alerta permanente
INSERT INTO alertas_permanentes (paciente_id, titulo, detalhe)
VALUES ('22222222-2222-2222-2222-222222222222',
        'Hipertenso — cautela com dor torácica em telemedicina',
        'Redirecionar para presencial se dor torácica.');

-- Medicação contínua ATIVA que o paciente "esquece" de mencionar
INSERT INTO medicacoes_continuas (paciente_id, medicamento, dosagem, data_inicio, ativo)
VALUES ('22222222-2222-2222-2222-222222222222', 'Losartana', '50mg 1x/dia',
        '2021-06-01', TRUE);
