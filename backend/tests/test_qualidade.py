"""Testes da lógica de qualidade de dados — US15.

Os testes que montam a tabela completa (que lê a geometria do território)
pulam quando ``geopandas`` não está instalado (CI de ML). Os demais usam as
funções por fonte e rodam só com pandas/numpy.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import analise_bairro
import qualidade


def test_outliers_iqr_em_serie_conhecida():
    serie = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 100.0])

    flags = qualidade.detectar_outliers_iqr(serie)

    assert flags.tolist() == [False, False, False, False, False, True]


def test_outliers_iqr_ignora_nan():
    serie = pd.Series([1.0, 2.0, 3.0, np.nan, 100.0])

    flags = qualidade.detectar_outliers_iqr(serie)

    assert flags.tolist() == [False, False, False, False, True]


def test_chuva_incompleta_bate_com_arquivo():
    chuva = analise_bairro.carregar_chuva_ds()
    semanas = sorted(chuva["semana"].astype(int).unique())
    linhas = qualidade._linhas_chuva(chuva, semanas)
    tabela = pd.DataFrame(linhas)

    assert int(tabela["n_esperado"].sum()) == 4176
    assert int(tabela["faltantes"].sum()) == 1111


def test_temperatura_nao_tem_faltante():
    temperatura = analise_bairro.carregar_temperatura()
    semanas = sorted(temperatura["semana"].astype(int).unique())
    linhas = qualidade._linhas_temperatura(temperatura, semanas)
    tabela = pd.DataFrame(linhas)

    assert int(tabela["faltantes"].sum()) == 0
    assert (tabela["ds"] == "municipio").all()


def test_sinan_nao_conta_zero_como_faltante():
    casos = analise_bairro.carregar_casos_semanais()
    bairros = analise_bairro.carregar_bairros()
    semanas = sorted(casos["semana"].astype(int).unique())
    linhas = qualidade._linhas_sinan(casos, bairros, semanas)
    tabela = pd.DataFrame(linhas)

    assert int(tabela["faltantes"].sum()) == 0
    # Semanas sem notificação são contadas em coluna própria, não como falta.
    assert int(tabela["semanas_sem_notificacao"].sum()) > 0


def test_populacao_vem_do_censo_e_nao_do_placeholder():
    pop = analise_bairro.carregar_populacao()

    assert len(pop) == 94
    assert pop["populacao"].sum() == 1_488_920  # Censo 2022, não 94 × 1
    assert (pop["populacao"] > 1).all()


def test_tabela_cobre_8_ds_e_10_anos():
    pytest.importorskip("geopandas")
    tabela = qualidade.tabela_qualidade()

    temporais = tabela[tabela["fonte"].isin(["sinan", "chuva"])]
    assert set(temporais["ds"]) == {str(i) for i in range(1, 9)}
    assert set(temporais["ano"]) == set(range(2016, 2026))

    # IDH e território usam 2010; a população, o ano do Censo.
    transversais = tabela[tabela["fonte"].isin(["idh", "territorio"])]
    assert set(transversais["ano"]) == {qualidade.ANO_REFERENCIA}
    populacao = tabela[tabela["fonte"] == "populacao"]
    assert set(populacao["ano"]) == {analise_bairro.ANO_POPULACAO}
    assert set(transversais["ds"]) == {str(i) for i in range(1, 9)}

    # pct_faltantes está entre 0 e 100 em toda a tabela.
    assert tabela["pct_faltantes"].between(0, 100).all()


def test_resumo_por_fonte_agrega_totais():
    pytest.importorskip("geopandas")
    tabela = qualidade.tabela_qualidade()
    resumo = qualidade.resumo_por_fonte(tabela)

    chuva = resumo[resumo["fonte"] == "chuva"]
    assert int(chuva["n_esperado"].sum()) == 4176
    assert int(chuva["faltantes"].sum()) == 1111
    assert resumo["pct_faltantes"].between(0, 100).all()
