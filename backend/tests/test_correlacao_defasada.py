"""Testes da correlação defasada (CCF) — US17."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("scipy")
pytest.importorskip("statsmodels")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "notebooks"))

import correlacao_defasada as cd


def test_ccf_spearman_pico_no_lag_correto():
    rng = np.random.default_rng(0)
    n = 200
    chuva = rng.normal(0, 1, n)
    casos = np.empty(n)
    casos[:3] = rng.normal(0, 1, 3)
    casos[3:] = chuva[: n - 3]  # casos[t] = chuva[t-3]

    ccf = cd.ccf_spearman(pd.Series(casos), pd.Series(chuva))

    assert int(ccf.loc[ccf["rho"].abs().idxmax(), "lag"]) == 3
    assert ccf.loc[3, "rho"] == pytest.approx(1.0)


def test_ccf_spearman_lag_nao_negativo_e_n_decresce():
    rng = np.random.default_rng(1)
    casos = pd.Series(rng.normal(0, 1, 100))
    var = pd.Series(rng.normal(0, 1, 100))

    ccf = cd.ccf_spearman(casos, var)

    assert (ccf["lag"] >= 0).all()
    assert ccf["lag"].tolist() == list(range(0, 9))
    assert ccf["n"].is_monotonic_decreasing


def test_bh_q_maior_ou_igual_a_p():
    tabela = pd.DataFrame({
        "variavel": ["a"] * 5 + ["b"] * 5,
        "ds": ["1"] * 10,
        "lag": list(range(5)) * 2,
        "n": [100] * 10,
        "rho": [0.1] * 10,
        "p": [0.001, 0.01, 0.05, 0.1, 0.2] * 2,
    })

    out = cd.corrigir_bh(tabela, grupo=("variavel",))

    assert (out["q"] >= out["p"] - 1e-12).all()
    assert out["significativo"].dtype == bool


def test_dessazonalizar_mantem_nan():
    idx = [201601, 201602, 201603, 201701, 201702, 201703]
    serie = pd.Series([10.0, 20.0, np.nan, 15.0, 25.0, 5.0], index=idx)

    out = cd.dessazonalizar(serie)

    # NaN vira NaN, nunca zero.
    assert np.isnan(out.loc[201603])


def test_montar_serie_ds_tem_8_ds_e_chuva_com_nan():
    painel = cd.montar_serie_ds()

    assert painel["ds"].nunique() == 8
    # Chuva ausente é NaN (falha de cobertura), não zero imputado.
    assert painel["chuva_mm"].isna().any()
    assert (painel["casos"] >= 0).all()


def test_matriz_ccf_cobre_8_ds_e_lags():
    painel = cd.montar_serie_ds()

    tabela = cd.matriz_ccf(painel)

    assert set(tabela["variavel"]) == {"chuva_mm", "temp_media"}
    assert tabela["ds"].nunique() == 8
    assert set(tabela["lag"]) == set(range(0, 9))
    assert tabela["rho"].between(-1, 1).all()


def test_meta_registra_ovitrampas_indisponivel():
    painel = cd.montar_serie_ds()
    tabela = cd.matriz_ccf(painel)

    meta = cd.montar_meta(correlacoes=tabela, saidas=[], ovitrampas_disponivel=False)

    assert "US12" in [p["id"] for p in meta["pendencias"]]
