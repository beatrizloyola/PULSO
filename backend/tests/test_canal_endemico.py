"""Testes do canal endêmico — US22."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import canal_endemico as ce

ANOS = [2017, 2018, 2019]


def _serie_um_bairro():
    linhas = []
    for ano in ANOS:
        for se in (1, 2, 3):
            linhas.append({
                "nivel": "bairro", "chave": "b1", "ds": "1",
                "semana": ano * 100 + se, "ano": ano, "casos": 10 + se,
                "populacao": 10_000.0,
                "incidencia_100k": (10 + se) / 10_000 * 100_000,
            })
    linhas.append({
        "nivel": "bairro", "chave": "b1", "ds": "1",
        "semana": 202401, "ano": 2024, "casos": 100,
        "populacao": 10_000.0, "incidencia_100k": 1_000.0,
    })
    return pd.DataFrame(linhas)


def _serie_poucos_casos():
    linhas = [
        {"nivel": "bairro", "chave": "b2", "ds": "1",
         "semana": ano * 100 + 1, "ano": ano, "casos": 1,
         "populacao": 10_000.0, "incidencia_100k": 10.0}
        for ano in ANOS
    ]
    linhas.append({
        "nivel": "bairro", "chave": "b2", "ds": "1",
        "semana": 202401, "ano": 2024, "casos": 0,
        "populacao": 10_000.0, "incidencia_100k": 0.0,
    })
    return pd.DataFrame(linhas)


def test_limiares_p25_p75_p90_ordenados():
    serie = _serie_um_bairro()

    limiares = ce.limiares_referencia(serie, ANOS)

    assert (limiares["p25"] <= limiares["p75"]).all()
    assert (limiares["p75"] <= limiares["p90"]).all()


def test_rotulos_somente_validos():
    serie = _serie_um_bairro()
    limiares = ce.limiares_referencia(serie, ANOS)

    classificacao = ce.classificar(serie, limiares, ANOS)

    assert set(classificacao["nivel_risco"]) <= set(ce.ROTULOS)


def test_pico_acima_p90_vira_alto():
    serie = _serie_um_bairro()
    limiares = ce.limiares_referencia(serie, ANOS)

    classificacao = ce.classificar(serie, limiares, ANOS)
    rotulo_pico = classificacao.loc[classificacao["semana"] == 202401, "nivel_risco"].iloc[0]

    assert rotulo_pico == "alto"


def test_unidade_com_poucos_casos_vira_historico_insuficiente():
    serie = _serie_poucos_casos()
    limiares = ce.limiares_referencia(serie, ANOS)

    classificacao = ce.classificar(serie, limiares, ANOS)

    assert set(classificacao["nivel_risco"]) == {"historico_insuficiente"}


def test_serie_semanal_94_bairros_e_8_ds():
    serie = ce.serie_semanal()

    assert serie.loc[serie["nivel"] == "bairro", "chave"].nunique() == 94
    assert serie.loc[serie["nivel"] == "ds", "chave"].nunique() == 8
    assert (serie["incidencia_100k"] >= 0).all()


def test_rotular_handoff_rotula_bairros():
    serie = ce.serie_semanal()
    painel = serie[serie["nivel"] == "bairro"].copy()
    painel = painel.rename(columns={"chave": "key"})[
        ["key", "ds", "semana", "casos", "populacao", "incidencia_100k"]
    ]

    rotulado = ce.rotular(painel, ANOS)

    assert set(rotulado["nivel_risco"]) <= set(ce.ROTULOS)
    assert rotulado["key"].nunique() == 94
