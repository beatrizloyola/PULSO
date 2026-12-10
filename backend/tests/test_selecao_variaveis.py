"""Testes da seleção de variáveis — US19."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import selecao_variaveis as sv


def _evidencias_sinteticas():
    us17 = pd.DataFrame({
        "variavel": ["chuva_mm"] * 9 + ["temp_media"] * 9,
        "ds": ["1"] * 18,
        "lag": list(range(9)) * 2,
        "n": [100] * 18,
        "rho": [0.05, 0.15, 0.30, 0.10, 0.05, 0.02, 0.01, 0.03, 0.02]
               + [0.05] * 9,
        "p": [0.5, 0.1, 0.001, 0.2, 0.5, 0.8, 0.9, 0.7, 0.8] + [0.5] * 9,
        "q": [0.5, 0.1, 0.001, 0.2, 0.5, 0.8, 0.9, 0.7, 0.8] + [0.5] * 9,
        "significativo": [False] * 18,
    })
    us18 = pd.DataFrame({
        "var1": ["idh", "log1p_zeis", "log1p_area"],
        "var2": ["incidencia_media_100k"] * 3,
        "rho": [-0.30, 0.35, 0.25],
        "p": [0.001, 0.001, 0.01],
        "q": [0.001, 0.001, 0.01],
        "n": [94] * 3,
    })
    vif = pd.DataFrame({
        "variavel": ["idh", "log1p_densidade", "log1p_zeis", "log1p_area",
                     "vulnerabilidade_score"],
        "vif": [1.1, 1.8, 7.8, 2.2, 8.0],
        "status": ["ok", "ok", "atencao", "ok", "atencao"],
    })
    return {
        "us17_correlacoes": us17,
        "us17_resumo": us17,
        "us18_correlacoes": us18,
        "us18_vif": vif,
    }


def test_decidir_variaveis_unicas():
    tabela = sv.decidir(_evidencias_sinteticas())

    assert tabela["variavel"].is_unique


def test_decidir_pendentes_ovitrampas_lst_intermitencia():
    tabela = sv.decidir(_evidencias_sinteticas())

    pendentes = set(tabela.loc[tabela["decisao"] == "pendente", "variavel"])
    assert {"ovitrampas", "lst", "intermitencia"} <= pendentes
    assert tabela.loc[tabela["variavel"] == "ovitrampas", "disponivel"].iloc[0] == False


def test_decidir_chuva_entra_e_temperatura_sai():
    tabela = sv.decidir(_evidencias_sinteticas())

    chuva = tabela.loc[tabela["variavel"] == "chuva_mm"].iloc[0]
    temp = tabela.loc[tabela["variavel"] == "temp_media"].iloc[0]
    assert chuva["decisao"] == "entra"
    assert temp["decisao"] == "sai"


def test_decidir_sazonal_e_defasado():
    tabela = sv.decidir(_evidencias_sinteticas())

    for nome in ("sin_woy", "cos_woy"):
        assert tabela.loc[tabela["variavel"] == nome, "decisao"].iloc[0] == "entra"
    assert tabela.loc[tabela["variavel"] == "casos_lag1", "decisao"].iloc[0] == "sai"


def test_validar_decisoes_aceita_tabela_valida():
    tabela = sv.decidir(_evidencias_sinteticas())

    resultado = sv.validar_decisoes(tabela)

    assert resultado is tabela


def test_validar_decisoes_rejeita_entra_com_q_alto():
    tabela = pd.DataFrame([{
        "variavel": "x", "fonte": "f", "disponivel": True, "metrica": "rho",
        "valor": 0.3, "q_bh": 0.5, "vif": 1.0, "decisao": "entra",
        "justificativa": "teste", "condicao": "teste",
    }])

    with pytest.raises(ValueError, match="q_bh"):
        sv.validar_decisoes(tabela)


def test_decidir_com_evidencias_reais():
    """Roda contra as saídas versionadas (smoke leve, sem geopandas)."""
    saidas = Path(__file__).resolve().parents[1] / "notebooks" / "saidas"
    if not (saidas / "us17_correlacoes.csv").exists():
        pytest.skip("saídas da US17/US18 não geradas")

    evidencias = sv.carregar_evidencias(saidas)
    tabela = sv.decidir(evidencias)

    assert set(tabela["variavel"]) >= {"chuva_mm", "temp_media", "ovitrampas", "lst", "intermitencia"}
    sv.validar_decisoes(tabela)
