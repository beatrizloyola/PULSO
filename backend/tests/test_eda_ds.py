"""Testes da EDA por Distrito Sanitário — US16."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import eda_ds


def test_carregar_casos_ds_tem_8_ds_e_522_semanas():
    df = eda_ds.carregar_casos_ds()

    assert df["ds"].nunique() == 8
    assert df["semana"].nunique() == 522
    assert set(df["ds"]) == {str(i) for i in range(1, 9)}
    assert (df["casos"] >= 0).all()


def test_adicionar_incidencia_nao_negativa():
    df = eda_ds.adicionar_incidencia(eda_ds.carregar_casos_ds())

    assert "incidencia_100k" in df.columns
    assert (df["incidencia_100k"] >= 0).all()
    assert (df["populacao"] > 0).all()


def test_decompor_reconstrucao_aditiva():
    pytest.importorskip("statsmodels")
    rng = np.random.default_rng(42)
    n = 52 * 3
    tendencia = np.linspace(0, 10, n)
    sazonal = 3 * np.sin(2 * np.pi * np.arange(n) / 52)
    observado = tendencia + sazonal + rng.normal(0, 0.1, n)
    serie = pd.Series(observado, index=np.arange(n))

    dec = eda_ds.decompor(serie, periodo=52)

    reconstruido = dec["tendencia"] + dec["sazonal"] + dec["residuo"]
    assert np.allclose(reconstruido, dec["observado"], atol=1e-8)
    assert set(dec.columns) == {"observado", "tendencia", "sazonal", "residuo"}


def test_decompor_rejeita_nan():
    pytest.importorskip("statsmodels")
    serie = pd.Series([1.0, 2.0, np.nan] + [0.0] * 200, index=np.arange(203))

    with pytest.raises(ValueError, match="NaN"):
        eda_ds.decompor(serie)


def test_anos_epidemicos_pelo_criterio_p75():
    df = eda_ds.adicionar_incidencia(eda_ds.carregar_casos_ds())

    epidemicos = eda_ds.anos_epidemicos(df)

    assert epidemicos == {2016, 2021, 2025}


def test_comparar_anos_estrutura():
    df = eda_ds.adicionar_incidencia(eda_ds.carregar_casos_ds())
    anos = eda_ds.comparar_anos(df)

    assert set(anos.columns) == {
        "ds", "ano", "casos", "incidencia_100k", "semana_pico",
        "casos_semana_pico", "epidemico",
    }
    assert len(anos) == 8 * 10  # 8 DS × 10 anos
    assert anos["epidemico"].dtype == bool
    # Soma por ano = total municipal canônico (94 bairros, pós-lookup).
    # Difere do CSV bruto em 36 casos fora do lookup (0,09%).
    por_ano = anos.groupby("ano")["casos"].sum()
    assert int(por_ano.loc[2016]) == 13368
    assert int(por_ano.loc[2020]) == 1650
    assert int(por_ano.sum()) == 40320
