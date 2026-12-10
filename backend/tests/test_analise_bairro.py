"""Testes da base compartilhada das análises de bairro (US21/US24).

Só dependem de pandas/numpy: o CI de ML não instala o stack de análise.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import analise_bairro


def test_bairros_cobrem_94_unidades_e_8_ds():
    bairros = analise_bairro.carregar_bairros()

    assert len(bairros) == 94
    assert bairros["key"].is_unique
    assert bairros["bairro_id"].is_unique
    assert set(bairros["ds"]) == {str(i) for i in range(1, 9)}
    assert bairros["key"].notna().all()


def test_populacao_censo_cobre_94_bairros_e_soma_o_total_municipal():
    populacao = analise_bairro.carregar_populacao()

    assert len(populacao) == 94
    assert populacao["key"].is_unique
    assert (populacao["populacao"] > 0).all()
    assert populacao["populacao"].sum() == 1_488_920
    assert (populacao["fonte"] == analise_bairro.FONTE_POPULACAO).all()
    assert (populacao["ano_referencia"] == 2022).all()
    # O proxy 2010 dava 11.249 à Jaqueira; o Censo conta 1.342.
    assert populacao.set_index("key").loc["JAQUEIRA", "populacao"] == 1_342


def test_idh_cobre_os_mesmos_94_bairros():
    idh = analise_bairro.carregar_idh()

    assert len(idh) == 94
    assert idh["key"].is_unique
    assert idh["idh"].between(0, 1).all()
    assert idh["bairro_id"].notna().all()


def test_casos_semanais_somam_40320_e_preservam_relatorio():
    casos = analise_bairro.carregar_casos_semanais()

    assert casos["casos"].sum() == 40_320
    assert casos["semana"].nunique() == 522
    assert casos["casos"].ge(0).all()
    assert casos["fonte"].nunique() == 1
    assert casos["fonte"].iloc[0] == analise_bairro.FONTE_CASOS
    assert casos.attrs["casos_brutos"] - casos.attrs["casos_fora_lookup"] == casos["casos"].sum()
    assert casos.attrs["casos_fora_lookup"] == 36
    # Pau Ferro não tem nenhum caso na série; por isso 93 chaves observadas.
    assert casos["key"].nunique() == 93


def test_casos_semanais_somam_variantes_do_mesmo_bairro(tmp_path):
    caminho = tmp_path / "casos.csv"
    pd.DataFrame([
        {"bairro": "AFLITOS", "semana": 202401, "casos": 2, "ano": 2024},
        {"bairro": "Aflitos ", "semana": 202401, "casos": 3, "ano": 2024},
    ]).to_csv(caminho, index=False)

    casos = analise_bairro.carregar_casos_semanais(caminho)

    assert len(casos) == 1
    assert int(casos.loc[0, "casos"]) == 5


def test_casos_semanais_rejeitam_ano_incoerente(tmp_path):
    caminho = tmp_path / "casos.csv"
    pd.DataFrame([
        {"bairro": "AFLITOS", "semana": 202401, "casos": 1, "ano": 2025},
    ]).to_csv(caminho, index=False)

    with pytest.raises(ValueError, match="ano"):
        analise_bairro.carregar_casos_semanais(caminho)


def test_casos_semanais_rejeitam_semana_invalida(tmp_path):
    caminho = tmp_path / "casos.csv"
    pd.DataFrame([
        {"bairro": "AFLITOS", "semana": 202460, "casos": 1, "ano": 2024},
    ]).to_csv(caminho, index=False)

    with pytest.raises(ValueError, match="semana"):
        analise_bairro.carregar_casos_semanais(caminho)


def test_chuva_e_temperatura_cobrem_a_serie():
    chuva = analise_bairro.carregar_chuva_ds()
    temperatura = analise_bairro.carregar_temperatura()

    assert len(chuva) == 4_176
    assert chuva["ds"].nunique() == 8
    assert not chuva.duplicated(["ds", "semana"]).any()
    assert set(chuva["ds"]) == {str(i) for i in range(1, 9)}

    assert len(temperatura) == 522
    assert temperatura["semana"].is_unique
    assert temperatura["temp_media"].notna().all()


def test_painel_semanal_cobre_94_por_522_e_zero_fill():
    painel = analise_bairro.montar_painel_semanal()

    assert len(painel) == 94 * 522
    assert painel["key"].nunique() == 94
    assert painel["semana"].nunique() == 522
    assert not painel.duplicated(["key", "semana"]).any()
    assert painel["casos"].sum() == 40_320
    assert painel["casos"].ge(0).all()
    assert painel["populacao"].gt(0).all()
    assert painel["incidencia_100k"].notna().all()
    assert painel.attrs["fonte_casos"] == analise_bairro.FONTE_CASOS
    assert painel.attrs["fonte_populacao"] == analise_bairro.FONTE_POPULACAO
    assert painel.attrs["casos_fora_lookup"] == 36


def test_painel_semanal_chuva_incompleta_fica_nan():
    painel = analise_bairro.montar_painel_semanal()

    incompletas = painel[~painel["chuva_completa"]]
    completas = painel[painel["chuva_completa"]]

    assert len(incompletas) > 0
    assert len(completas) > 0
    assert incompletas["chuva_mm"].isna().all()
    assert completas["chuva_mm"].notna().all()


def test_painel_semanal_filtra_anos():
    painel = analise_bairro.montar_painel_semanal(anos=[2024])

    assert set(painel["semana"] // 100) == {2024}
    assert len(painel) == 94 * 52
    assert painel["casos"].sum() == 2_604


def test_incidencia_100k_usa_denominador():
    tabela = pd.DataFrame({"casos": [1, 0, 10], "populacao": [1_000, 1_000, 1_000]})

    resultado = analise_bairro.adicionar_incidencia(tabela)

    assert resultado["incidencia_100k"].tolist() == [100.0, 0.0, 1_000.0]
    assert np.allclose(
        resultado["incidencia_100k"],
        resultado["casos"] / resultado["populacao"] * 100_000,
    )
